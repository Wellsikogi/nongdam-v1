"""WebHDFS를 이용해 검증된 파이프라인 산출물을 HDFS에 적재한다."""

import hashlib
import json
import os
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from urllib.parse import quote

import requests

ALLOWED_LAYERS = {"bronze", "silver", "gold", "reference", "quality"}
ALLOWED_SUFFIXES = {".csv", ".json", ".jsonl", ".parquet", ".txt"}
ALLOWED_SPECIAL_FILES = {"_SUCCESS", "_common_metadata", "_metadata"}
LOCAL_ONLY_TOKENS = {
    ".pytest_cache",
    ".ruff_cache",
    "archive",
    "diagnostic",
    "sample",
    "sample_data",
    "smoke",
    "team_handoff",
    "tmp",
    "validation",
}


@dataclass(frozen=True)
class UploadRecord:
    local_path: str
    hdfs_path: str
    size_bytes: int
    sha256: str


def sha256_file(path, chunk_size=1024 * 1024):
    digest = hashlib.sha256()
    with Path(path).open("rb") as file:
        while chunk := file.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def _contains_local_only_token(path, *, source_path=False):
    parts = Path(path).parts
    if source_path:
        layer_indexes = [
            index for index, part in enumerate(parts) if part.lower() in ALLOWED_LAYERS
        ]
        parts = parts[layer_indexes[-1] :] if layer_indexes else parts[-3:]

    for part in parts:
        normalized = part.lower()
        if normalized.startswith("before_") or normalized.endswith("_smoke"):
            return True
        if normalized in LOCAL_ONLY_TOKENS:
            return True
    return False


def validate_source(source):
    source = Path(source)
    if not source.exists():
        raise RuntimeError(f"적재할 로컬 경로가 없습니다: {source.resolve()}")
    if _contains_local_only_token(source, source_path=True):
        raise RuntimeError(f"로컬 전용 경로는 HDFS에 적재할 수 없습니다: {source}")
    return source


def validate_hdfs_destination(destination, hdfs_root):
    destination = PurePosixPath(destination)
    root = PurePosixPath(hdfs_root)
    try:
        relative = destination.relative_to(root)
    except ValueError as error:
        raise RuntimeError(
            f"HDFS 목적지는 운영 루트 {root} 아래여야 합니다: {destination}"
        ) from error

    if not relative.parts or relative.parts[0] not in ALLOWED_LAYERS:
        raise RuntimeError(
            "HDFS 목적지의 첫 디렉터리는 bronze/silver/gold/reference/quality "
            f"중 하나여야 합니다: {destination}"
        )
    if _contains_local_only_token(relative):
        raise RuntimeError(
            f"로컬 전용 목적지는 HDFS에 적재할 수 없습니다: {destination}"
        )
    return destination


def matches_manifest_destination(recorded, expected):
    """운영 HDFS로 무손실 이관한 기존 dev manifest 경로만 호환한다."""
    if recorded == expected:
        return True
    if not isinstance(recorded, str) or not isinstance(expected, str):
        return False
    try:
        relative = PurePosixPath(expected).relative_to("/nongdam/prod")
    except ValueError:
        return False
    if not relative.parts or relative.parts[0] not in ALLOWED_LAYERS:
        return False
    return PurePosixPath(recorded) == PurePosixPath("/nongdam/dev") / relative


def iter_publishable_files(source, include_names=None):
    source = validate_source(source)
    include_names = set(include_names) if include_names is not None else None
    candidates = [source] if source.is_file() else sorted(source.rglob("*"))
    for path in candidates:
        if not path.is_file() or _contains_local_only_token(path.relative_to(source)):
            continue
        if include_names is not None and path.name not in include_names:
            continue
        if (
            path.name in ALLOWED_SPECIAL_FILES
            or path.suffix.lower() in ALLOWED_SUFFIXES
        ):
            yield path


class WebHdfsClient:
    def __init__(self, base_url, user="airflow", timeout_seconds=60):
        self.base_url = base_url.rstrip("/")
        self.user = user
        self.timeout_seconds = timeout_seconds
        self.session = requests.Session()

    def _url(self, hdfs_path):
        encoded = quote(str(PurePosixPath(hdfs_path)), safe="/")
        return f"{self.base_url}/webhdfs/v1{encoded}"

    def mkdirs(self, hdfs_path):
        response = self.session.put(
            self._url(hdfs_path),
            params={"op": "MKDIRS", "user.name": self.user},
            timeout=self.timeout_seconds,
        )
        response.raise_for_status()
        if not response.json().get("boolean"):
            raise RuntimeError(f"HDFS 디렉터리를 만들지 못했습니다: {hdfs_path}")

    def create_bytes(self, hdfs_path, content, overwrite=True):
        response = self.session.put(
            self._url(hdfs_path),
            params={
                "op": "CREATE",
                "overwrite": str(overwrite).lower(),
                "user.name": self.user,
            },
            allow_redirects=False,
            timeout=self.timeout_seconds,
        )
        response.raise_for_status()
        location = response.headers.get("Location")
        if not location:
            raise RuntimeError(f"DataNode 업로드 주소가 없습니다: {hdfs_path}")
        upload = self.session.put(
            location,
            data=content,
            timeout=self.timeout_seconds,
        )
        upload.raise_for_status()

    def create_file(self, local_path, hdfs_path, overwrite=True):
        with Path(local_path).open("rb") as file:
            self.create_bytes(hdfs_path, file, overwrite=overwrite)

    def open_bytes(self, hdfs_path):
        """HDFS 파일을 다시 읽어 업로드 결과 검증에 사용한다."""
        response = self.session.get(
            self._url(hdfs_path),
            params={"op": "OPEN", "user.name": self.user},
            allow_redirects=True,
            timeout=self.timeout_seconds,
        )
        response.raise_for_status()
        return response.content

    def list_status(self, hdfs_path):
        """디렉터리 목록을 돌려준다. 경로가 없으면 빈 목록이다."""
        response = self.session.get(
            self._url(hdfs_path),
            params={"op": "LISTSTATUS", "user.name": self.user},
            timeout=self.timeout_seconds,
        )
        if response.status_code == 404:
            return []
        response.raise_for_status()
        listing = response.json().get("FileStatuses") or {}
        return listing.get("FileStatus") or []

    def exists(self, hdfs_path):
        """WebHDFS GETFILESTATUS로 파일이나 디렉터리의 존재 여부를 확인한다."""
        response = self.session.get(
            self._url(hdfs_path),
            params={"op": "GETFILESTATUS", "user.name": self.user},
            timeout=self.timeout_seconds,
        )
        if response.status_code == 404:
            return False
        response.raise_for_status()
        return "FileStatus" in response.json()

    def delete(self, hdfs_path, recursive=False):
        """Delete one exact HDFS path, returning False when it does not exist."""
        response = self.session.delete(
            self._url(hdfs_path),
            params={
                "op": "DELETE",
                "recursive": str(recursive).lower(),
                "user.name": self.user,
            },
            timeout=self.timeout_seconds,
        )
        if response.status_code == 404:
            return False
        response.raise_for_status()
        return bool(response.json().get("boolean"))


def publish_path(
    source,
    destination,
    *,
    client,
    hdfs_root,
    overwrite=True,
    dry_run=False,
    include_names=None,
    verify_upload=False,
):
    source = validate_source(source)
    destination = validate_hdfs_destination(destination, hdfs_root)
    files = list(iter_publishable_files(source, include_names=include_names))
    if not files:
        raise RuntimeError(f"HDFS에 적재할 지원 파일이 없습니다: {source}")

    records = []
    for local_path in files:
        relative = (
            Path(local_path.name)
            if source.is_file()
            else local_path.relative_to(source)
        )
        hdfs_path = destination.joinpath(*relative.parts)
        record = UploadRecord(
            local_path=str(local_path),
            hdfs_path=str(hdfs_path),
            size_bytes=local_path.stat().st_size,
            sha256=sha256_file(local_path),
        )
        records.append(record)
        if not dry_run:
            client.mkdirs(str(hdfs_path.parent))
            client.create_file(local_path, str(hdfs_path), overwrite=overwrite)
            if verify_upload:
                uploaded_content = client.open_bytes(str(hdfs_path))
                uploaded_sha256 = hashlib.sha256(uploaded_content).hexdigest()
                if uploaded_sha256 != record.sha256:
                    raise RuntimeError(
                        f"HDFS 재조회 SHA-256이 로컬 파일과 다릅니다: {hdfs_path}"
                    )

    manifest = {
        "schema_version": "hdfs_upload_manifest_v1",
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": str(source),
        "destination": str(destination),
        "file_count": len(records),
        "total_bytes": sum(row.size_bytes for row in records),
        "verification_enabled": bool(verify_upload and not dry_run),
        "verified_file_count": len(records) if verify_upload and not dry_run else 0,
        "files": [asdict(row) for row in records],
    }
    if not dry_run:
        client.create_bytes(
            str(destination / "_upload_manifest.json"),
            json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"),
            overwrite=True,
        )
    return manifest


def hdfs_settings_from_env():
    return {
        "base_url": os.getenv("HDFS_WEB_URL", "http://namenode:9870"),
        "hdfs_root": os.getenv("HDFS_ROOT", "/nongdam/dev"),
        "user": os.getenv("HDFS_USER", "airflow"),
    }
