"""수집기가 남긴 raw 원본을 하루·월 단위 파일 하나로 묶는다.

- 중도매가·경매·ASOS: 응답 행을 값 그대로 한 줄씩 담은 JSONL.gz
- 단기·중기예보: 원본 txt·metadata 바이트를 그대로 담은 tar.xz

값을 바꾸거나 행을 거르지 않는다. 덧붙이는 필드는 '_'로 시작하는 출처 정보뿐이다.
가격 원본의 소매 행은 수집 범위에서 제외하며, 버린 행 수를 manifest에 남긴다.
"""

import argparse
import gzip
import hashlib
import io
import json
import lzma
import os
import tarfile
from datetime import date
from pathlib import Path

from mvp_pipeline.common import configure_utf8_stdio, now_seoul_iso

RAW_BUNDLE_VERSION = "nongdam_raw_bundle_v1"
JSONL_SOURCES = ("wholesale_price", "auction", "asos")
ARCHIVE_SOURCES = ("short_forecast", "mid_forecast")
SOURCES = JSONL_SOURCES + ARCHIVE_SOURCES
EXTENSIONS = {
    **{source: ".jsonl.gz" for source in JSONL_SOURCES},
    **{source: ".tar.xz" for source in ARCHIVE_SOURCES},
}
FORMATS = {".jsonl.gz": "jsonl.gz", ".tar.xz": "tar.xz"}
GZIP_LEVEL = 6
XZ_PRESET = 6
BUFFER_SIZE = 1024 * 1024


def _require_source(source):
    if source not in SOURCES:
        raise ValueError(f"지원하지 않는 raw 출처입니다: {source}")


def parse_day(value):
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value).strip())


def parse_month(value):
    text = str(value).strip()
    parsed = date.fromisoformat(f"{text}-01")
    if parsed.strftime("%Y-%m") != text:
        raise ValueError(f"월은 YYYY-MM 형식이어야 합니다: {value!r}")
    return parsed


def unit_label(day, part=None):
    day_text = parse_day(day).isoformat()
    return f"{day_text}_{part}" if part else day_text


def daily_paths(raw_root, source, day, part=None):
    _require_source(source)
    day = parse_day(day)
    directory = Path(raw_root) / "daily" / source / f"year={day:%Y}" / f"month={day:%m}"
    stem = f"{source}_{unit_label(day, part)}"
    return (
        directory / f"{stem}{EXTENSIONS[source]}",
        directory / f"{stem}.manifest.json",
    )


def monthly_paths(raw_root, source, month):
    _require_source(source)
    month = parse_month(month).strftime("%Y-%m")
    directory = Path(raw_root) / "monthly" / source
    stem = f"{source}_{month}"
    return (
        directory / f"{stem}{EXTENSIONS[source]}",
        directory / f"{stem}.manifest.json",
    )


def is_unit_complete(raw_root, source, day, part=None):
    """하루 파일이 있거나, 이미 월 파일에 합쳐졌으면 완료로 본다."""
    data_path, manifest_path = daily_paths(raw_root, source, day, part)
    if data_path.is_file() and manifest_path.is_file():
        return True
    _, monthly_manifest = monthly_paths(raw_root, source, f"{parse_day(day):%Y-%m}")
    if not monthly_manifest.is_file():
        return False
    manifest = json.loads(monthly_manifest.read_text(encoding="utf-8"))
    return unit_label(day, part) in manifest.get("unit_labels", [])


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as file:
        while chunk := file.read(BUFFER_SIZE):
            digest.update(chunk)
    return digest.hexdigest()


def _write_manifest(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    os.replace(temporary, path)


def _list_files(base_dir, include):
    base_dir = Path(base_dir)
    files = set()
    for relative in include:
        target = base_dir / relative
        if target.is_file():
            files.add(target)
        elif target.is_dir():
            files.update(path for path in target.rglob("*") if path.is_file())
        else:
            raise RuntimeError(f"묶을 원본이 없습니다: {target}")
    interrupted = sorted(str(path) for path in files if path.name.endswith(".tmp"))
    if interrupted:
        raise RuntimeError(f"중단된 임시 파일이 남아 있습니다: {interrupted[:5]}")
    return sorted(files, key=lambda path: path.relative_to(base_dir).as_posix())


def _load_attachments(attachments):
    loaded = {}
    for name, path in (attachments or {}).items():
        path = Path(path)
        if not path.is_file():
            raise RuntimeError(f"첨부할 보고서가 없습니다: {path}")
        loaded[name] = json.loads(path.read_text(encoding="utf-8"))
    return loaded


def _base_manifest(source, level, data_path):
    return {
        "bundle_version": RAW_BUNDLE_VERSION,
        "source": source,
        "level": level,
        "format": FORMATS[EXTENSIONS[source]],
        "data_file": Path(data_path).name,
        "data_bytes": Path(data_path).stat().st_size,
        "data_sha256": sha256_file(data_path),
        "created_at": now_seoul_iso(),
    }


# ---------------------------------------------------------------- JSONL ----


def _rows_from_payload(source, payload, relative_path):
    metadata = payload.get("metadata") if isinstance(payload, dict) else None
    if not isinstance(metadata, dict):
        raise RuntimeError(f"metadata가 없는 원본입니다: {relative_path}")
    collected_at = metadata.get("collected_at")
    dropped_retail = 0
    if source == "wholesale_price":
        rows = payload.get("wholesale_rows")
        expected = metadata.get("wholesale_count")
        dropped_retail = len(payload.get("retail_rows") or [])
        extra = {"_price_source": "wholesale", "_collected_at": collected_at}
    elif source == "auction":
        rows = payload.get("rows")
        expected = metadata.get("total_count")
        extra = {
            "_settlement_date": metadata.get("settlement_date"),
            "_market_code": metadata.get("market_code"),
            "_collection_code": metadata.get("collection_code"),
            "_collected_at": collected_at,
        }
    elif source == "asos":
        rows = payload.get("rows")
        expected = metadata.get("total_count")
        extra = {
            "_station_id": metadata.get("station_id"),
            "_collected_at": collected_at,
        }
    else:
        raise ValueError(f"JSONL로 묶지 않는 출처입니다: {source}")
    if not isinstance(rows, list):
        raise RuntimeError(f"원본 행이 배열이 아닙니다: {relative_path}")
    if expected != len(rows):
        raise RuntimeError(
            f"원본 행 수가 metadata와 다릅니다: {relative_path} "
            f"expected={expected} actual={len(rows)}"
        )
    return metadata, rows, extra, dropped_retail


def _encode_row(row, extra, relative_path):
    if not isinstance(row, dict):
        raise RuntimeError(f"객체가 아닌 행이 있습니다: {relative_path}")
    clash = sorted(set(row) & set(extra))
    if clash:
        raise RuntimeError(f"원본 필드와 출처 필드 이름이 겹칩니다: {clash}")
    line = json.dumps({**row, **extra}, ensure_ascii=False, separators=(",", ":"))
    return (line + "\n").encode("utf-8")


def _open_gzip_writer(raw_file):
    return gzip.GzipFile(
        filename="", mode="wb", compresslevel=GZIP_LEVEL, fileobj=raw_file, mtime=0
    )


def _scan_gzip_lines(path):
    digest = hashlib.sha256()
    count = 0
    with gzip.open(path, "rb") as file:
        for line in file:
            digest.update(line)
            count += 1
    return count, digest.hexdigest()


def bundle_jsonl(
    source,
    base_dir,
    include,
    data_path,
    manifest_path,
    *,
    unit,
    expected_file_count=None,
    attachments=None,
):
    """원본 JSON 여러 개를 행 단위 JSONL.gz 하나로 묶고 manifest를 남긴다."""
    _require_source(source)
    base_dir = Path(base_dir)
    data_path = Path(data_path)
    files = _list_files(base_dir, include)
    attachment_paths = {Path(path).resolve() for path in (attachments or {}).values()}
    payload_files = [
        path
        for path in files
        if path.suffix == ".json" and not path.name.startswith("_")
    ]
    unexpected = [
        path.relative_to(base_dir).as_posix()
        for path in files
        if path not in payload_files and path.resolve() not in attachment_paths
    ]
    if unexpected:
        raise RuntimeError(
            f"묶는 방법이 정해지지 않은 파일이 있습니다: {unexpected[:5]}"
        )
    if not payload_files:
        raise RuntimeError(f"묶을 원본 JSON이 없습니다: {base_dir} {include}")
    if expected_file_count is not None and len(payload_files) != expected_file_count:
        raise RuntimeError(
            f"원본 파일 수가 예상과 다릅니다: expected={expected_file_count} "
            f"actual={len(payload_files)}"
        )

    data_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = data_path.with_name(data_path.name + ".tmp")
    content_digest = hashlib.sha256()
    entries = []
    row_total = 0
    dropped_total = 0
    with temporary.open("wb") as raw_file, _open_gzip_writer(raw_file) as output:
        for path in payload_files:
            relative = path.relative_to(base_dir).as_posix()
            content = path.read_bytes()
            payload = json.loads(content.decode("utf-8"))
            metadata, rows, extra, dropped = _rows_from_payload(
                source, payload, relative
            )
            for row in rows:
                line = _encode_row(row, extra, relative)
                output.write(line)
                content_digest.update(line)
            row_total += len(rows)
            dropped_total += dropped
            entries.append(
                {
                    "path": relative,
                    "bytes": len(content),
                    "sha256": hashlib.sha256(content).hexdigest(),
                    "row_count": len(rows),
                    "metadata": metadata,
                }
            )

    verified_rows, verified_digest = _scan_gzip_lines(temporary)
    if verified_rows != row_total or verified_digest != content_digest.hexdigest():
        temporary.unlink(missing_ok=True)
        raise RuntimeError(f"묶은 파일 검증에 실패했습니다: {data_path}")
    os.replace(temporary, data_path)

    manifest = {
        **_base_manifest(source, "daily", data_path),
        "unit": unit,
        "unit_label": unit_label(unit["date"], unit.get("part")),
        "row_count": row_total,
        "content_sha256": content_digest.hexdigest(),
        "source_file_count": len(entries),
        "source_bytes": sum(entry["bytes"] for entry in entries),
        "source_files": entries,
        "attachments": _load_attachments(attachments),
    }
    if source == "wholesale_price":
        manifest["dropped_retail_rows"] = dropped_total
    _write_manifest(manifest_path, manifest)
    return manifest


# -------------------------------------------------------------- tar.xz ----


def _add_tar_member(tar, name, content):
    info = tarfile.TarInfo(name)
    info.size = len(content)
    info.mtime = 0
    info.mode = 0o644
    tar.addfile(info, io.BytesIO(content))


def _iter_archive_members(path):
    with tarfile.open(path, "r:xz") as tar:
        for member in tar:
            if not member.isfile():
                raise RuntimeError(f"파일이 아닌 아카이브 항목입니다: {member.name}")
            yield member.name, tar.extractfile(member).read()


def _verify_archive(path, expected):
    actual = {}
    for name, content in _iter_archive_members(path):
        if name in actual:
            raise RuntimeError(f"아카이브에 같은 이름이 두 번 있습니다: {name}")
        actual[name] = hashlib.sha256(content).hexdigest()
    if actual != expected:
        raise RuntimeError(f"아카이브 검증에 실패했습니다: {path}")


def bundle_archive(
    source,
    base_dir,
    include,
    data_path,
    manifest_path,
    *,
    unit,
    required_files=(),
    attachments=None,
):
    """원본 txt·metadata를 바이트 그대로 tar.xz 하나로 묶고 manifest를 남긴다."""
    _require_source(source)
    base_dir = Path(base_dir)
    data_path = Path(data_path)
    files = _list_files(base_dir, include)
    if not files:
        raise RuntimeError(f"묶을 원본이 없습니다: {base_dir} {include}")
    relatives = {path.relative_to(base_dir).as_posix() for path in files}
    missing = sorted(set(required_files) - relatives)
    if missing:
        raise RuntimeError(f"필수 원본이 없습니다: {missing}")

    data_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = data_path.with_name(data_path.name + ".tmp")
    entries = []
    with lzma.open(temporary, "wb", preset=XZ_PRESET) as xz_file:
        with tarfile.open(fileobj=xz_file, mode="w", format=tarfile.PAX_FORMAT) as tar:
            for path in files:
                relative = path.relative_to(base_dir).as_posix()
                content = path.read_bytes()
                _add_tar_member(tar, relative, content)
                entries.append(
                    {
                        "path": relative,
                        "bytes": len(content),
                        "sha256": hashlib.sha256(content).hexdigest(),
                    }
                )
    try:
        _verify_archive(
            temporary, {entry["path"]: entry["sha256"] for entry in entries}
        )
    except Exception:
        temporary.unlink(missing_ok=True)
        raise
    os.replace(temporary, data_path)

    manifest = {
        **_base_manifest(source, "daily", data_path),
        "unit": unit,
        "unit_label": unit_label(unit["date"], unit.get("part")),
        "member_count": len(entries),
        "source_file_count": len(entries),
        "source_bytes": sum(entry["bytes"] for entry in entries),
        "source_files": entries,
        "attachments": _load_attachments(attachments),
    }
    _write_manifest(manifest_path, manifest)
    return manifest


# ------------------------------------------------------------- monthly ----


def compact_month(raw_root, source, month, *, delete_daily=False):
    """한 달치 하루 파일을 월 파일 하나로 합친다. 검증 후에만 하루 파일을 지운다."""
    _require_source(source)
    month_date = parse_month(month)
    month = month_date.strftime("%Y-%m")
    daily_dir = (
        Path(raw_root)
        / "daily"
        / source
        / f"year={month_date:%Y}"
        / f"month={month_date:%m}"
    )
    manifest_paths = sorted(daily_dir.glob("*.manifest.json"))
    if not manifest_paths:
        raise RuntimeError(f"합칠 하루 파일이 없습니다: {daily_dir}")
    data_path, manifest_path = monthly_paths(raw_root, source, month)
    if manifest_path.exists():
        raise RuntimeError(f"이미 월 파일이 있습니다: {manifest_path}")

    daily = []
    for path in manifest_paths:
        manifest = json.loads(path.read_text(encoding="utf-8"))
        daily_data = daily_dir / manifest["data_file"]
        if sha256_file(daily_data) != manifest["data_sha256"]:
            raise RuntimeError(f"하루 파일 해시가 manifest와 다릅니다: {daily_data}")
        daily.append((path, daily_data, manifest))

    data_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = data_path.with_name(data_path.name + ".tmp")
    if source in JSONL_SOURCES:
        digest = hashlib.sha256()
        count = 0
        with temporary.open("wb") as raw_file, _open_gzip_writer(raw_file) as output:
            for _, daily_data, _ in daily:
                with gzip.open(daily_data, "rb") as file:
                    for line in file:
                        output.write(line)
                        digest.update(line)
                        count += 1
        expected = sum(manifest["row_count"] for _, _, manifest in daily)
        verified = _scan_gzip_lines(temporary)
        if count != expected or verified != (count, digest.hexdigest()):
            temporary.unlink(missing_ok=True)
            raise RuntimeError(
                f"월 파일 행 수가 하루 파일 합계와 다릅니다: expected={expected} "
                f"actual={count}"
            )
        summary = {"row_count": count, "content_sha256": digest.hexdigest()}
    else:
        members = {}
        with lzma.open(temporary, "wb", preset=XZ_PRESET) as xz_file:
            with tarfile.open(
                fileobj=xz_file, mode="w", format=tarfile.PAX_FORMAT
            ) as tar:
                for _, daily_data, _ in daily:
                    for name, content in _iter_archive_members(daily_data):
                        if name in members:
                            raise RuntimeError(f"하루 파일끼리 이름이 겹칩니다: {name}")
                        _add_tar_member(tar, name, content)
                        members[name] = hashlib.sha256(content).hexdigest()
        try:
            _verify_archive(temporary, members)
        except Exception:
            temporary.unlink(missing_ok=True)
            raise
        summary = {"member_count": len(members)}
    os.replace(temporary, data_path)

    monthly_manifest = {
        **_base_manifest(source, "monthly", data_path),
        "month": month,
        **summary,
        "unit_labels": [manifest["unit_label"] for _, _, manifest in daily],
        "daily_manifests": [manifest for _, _, manifest in daily],
    }
    _write_manifest(manifest_path, monthly_manifest)
    if delete_daily:
        for path, daily_data, _ in daily:
            daily_data.unlink()
            path.unlink()
    return monthly_manifest


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="raw 하루 파일을 월 파일로 합친다")
    parser.add_argument("--raw-root", type=Path, required=True)
    parser.add_argument("--source", choices=SOURCES, nargs="+", required=True)
    parser.add_argument("--month", required=True, help="YYYY-MM")
    parser.add_argument(
        "--delete-daily",
        action="store_true",
        help="검증을 통과한 뒤 하루 파일을 지운다",
    )
    return parser.parse_args(argv)


def main(argv=None):
    configure_utf8_stdio()
    args = parse_args(argv)
    for source in args.source:
        manifest = compact_month(
            args.raw_root, source, args.month, delete_daily=args.delete_daily
        )
        print(
            "PASS:",
            source,
            args.month,
            f"units={len(manifest['unit_labels'])}",
            f"bytes={manifest['data_bytes']}",
        )


if __name__ == "__main__":
    main()
