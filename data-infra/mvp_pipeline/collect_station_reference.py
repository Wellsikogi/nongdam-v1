"""ASOS 매핑 재현에 필요한 기상청 지상관측 지점정보 Raw를 수집한다."""

import argparse
import hashlib
import json
import os
import re
import time
from datetime import datetime
from pathlib import Path

import requests

from mvp_pipeline.common import (
    SEOUL_TZ,
    configure_utf8_stdio,
    now_seoul_iso,
    write_json,
)
from mvp_pipeline.contracts import STATION_REFERENCE_BRONZE_VERSION

API_URL = "https://apihub.kma.go.kr/api/typ01/url/stn_inf.php"
DEFAULT_OUTPUT_ROOT = Path("data/mvp/bronze/reference/stations")
SOURCE_ENCODING = "euc-kr"
REQUIRED_HEADERS = {"STN_ID", "STN_KO", "LON", "LAT", "FCT_ID", "LAW_ID"}


def parse_args():
    now = datetime.now(SEOUL_TZ)
    parser = argparse.ArgumentParser(
        description="기상청 지상관측 지점정보 전체 Raw Snapshot 수집"
    )
    parser.add_argument(
        "--reference-time",
        default=now.strftime("%Y%m%d%H%M"),
        help="지점 유효 기준시각 YYYYMMDDHHMM",
    )
    parser.add_argument(
        "--snapshot-id",
        default=now.strftime("%Y%m%d"),
        help="저장 Snapshot 식별자",
    )
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--timeout-seconds", type=float, default=60.0)
    parser.add_argument("--max-attempts", type=int, default=3)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


def validate_args(reference_time, snapshot_id):
    datetime.strptime(reference_time, "%Y%m%d%H%M")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", snapshot_id):
        raise ValueError("snapshot-id는 영문·숫자·밑줄·하이픈만 사용할 수 있습니다.")


def sha256_bytes(content):
    return hashlib.sha256(content).hexdigest()


def parse_station_bytes(content):
    try:
        text = content.decode(SOURCE_ENCODING, errors="strict")
    except UnicodeDecodeError as error:
        raise RuntimeError("지점정보 응답이 EUC-KR 원문이 아닙니다.") from error
    missing_headers = {field for field in REQUIRED_HEADERS if field not in text}
    rows = [
        line.strip()
        for line in text.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    if missing_headers or not rows:
        raise RuntimeError(
            "지점정보 원문이 불완전합니다: "
            f"missing_headers={sorted(missing_headers)}, rows={len(rows)}"
        )
    station_ids = [row.split()[0] for row in rows if row.split()]
    duplicate_count = len(station_ids) - len(set(station_ids))
    if duplicate_count:
        raise RuntimeError(f"지점정보에 중복 STN_ID가 있습니다: {duplicate_count}")
    if "108" not in station_ids:
        raise RuntimeError("서울 ASOS 지점 108이 없습니다.")
    return {
        "station_count": len(rows),
        "duplicate_station_id_count": duplicate_count,
        "seoul_station_108_found": True,
    }


def artifact_paths(output_root, snapshot_id):
    directory = Path(output_root) / f"snapshot={snapshot_id}"
    return directory / "surface_stations_raw.txt", directory / "metadata.json"


def completed_artifact(raw_path, metadata_path, reference_time):
    if not raw_path.exists() or not metadata_path.exists():
        return False
    try:
        content = raw_path.read_bytes()
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return all(
        (
            metadata.get("bronze_version") == STATION_REFERENCE_BRONZE_VERSION,
            metadata.get("reference_time") == reference_time,
            metadata.get("response_sha256") == sha256_bytes(content),
        )
    )


def write_bytes_atomic(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_suffix(path.suffix + ".tmp")
    temporary_path.write_bytes(content)
    temporary_path.replace(path)


def fetch(session, api_key, reference_time, timeout_seconds, max_attempts):
    last_error = None
    for attempt in range(1, max_attempts + 1):
        try:
            response = session.get(
                API_URL,
                params={
                    "inf": "SFC",
                    "stn": "",
                    "tm": reference_time,
                    "help": "1",
                    "authKey": api_key,
                },
                timeout=(10, timeout_seconds),
            )
            if response.status_code != 200:
                preview = response.content[:500].decode(
                    SOURCE_ENCODING, errors="replace"
                )
                raise RuntimeError(f"HTTP {response.status_code}: {preview!r}")
            summary = parse_station_bytes(response.content)
            return response.content, summary, attempt
        except (requests.RequestException, RuntimeError) as error:
            last_error = error
            if attempt < max_attempts:
                time.sleep(attempt * 2)
    raise RuntimeError(f"기상청 지점정보 요청이 반복 실패했습니다: {last_error}")


def main():
    configure_utf8_stdio()
    args = parse_args()
    validate_args(args.reference_time, args.snapshot_id)
    if args.timeout_seconds <= 0 or args.max_attempts <= 0:
        raise ValueError("timeout-seconds와 max-attempts는 0보다 커야 합니다.")
    print("기상청 지상관측 지점정보 Raw Snapshot 수집")
    print("reference time:", args.reference_time)
    print("snapshot id:", args.snapshot_id)
    print("output root:", args.output_root.resolve())
    if args.dry_run:
        print("DRY RUN: API 호출과 파일 저장을 수행하지 않았습니다.")
        return

    api_key = os.getenv("KMA_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "KMA_API_KEY가 없습니다. Docker 실행 시 data-infra/.env를 연결하세요."
        )
    raw_path, metadata_path = artifact_paths(args.output_root, args.snapshot_id)
    if not args.overwrite and completed_artifact(
        raw_path, metadata_path, args.reference_time
    ):
        print("SKIP: 해시가 일치하는 지점정보 Snapshot이 있습니다.")
        return
    if (raw_path.exists() or metadata_path.exists()) and not args.overwrite:
        raise RuntimeError(
            "지점정보 Raw와 메타데이터가 불일치합니다. 확인 후 --overwrite를 "
            "사용하세요."
        )
    content, summary, attempts = fetch(
        requests.Session(),
        api_key,
        args.reference_time,
        args.timeout_seconds,
        args.max_attempts,
    )
    write_bytes_atomic(raw_path, content)
    write_json(
        metadata_path,
        {
            "status": "PASS",
            "bronze_version": STATION_REFERENCE_BRONZE_VERSION,
            "source": "KMA_SURFACE_STATION_INFORMATION",
            "reference_time": args.reference_time,
            "snapshot_id": args.snapshot_id,
            "source_encoding": SOURCE_ENCODING,
            **summary,
            "response_byte_size": len(content),
            "response_sha256": sha256_bytes(content),
            "api_request_attempt_count": attempts,
            "collected_at": now_seoul_iso(),
        },
    )
    print("PASS: 지상관측 지점정보 Raw Snapshot을 수집했습니다.")
    print("raw:", raw_path.resolve())


if __name__ == "__main__":
    main()
