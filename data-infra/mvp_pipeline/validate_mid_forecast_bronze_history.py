"""수집 완료된 중기예보 Bronze의 날짜·원문·메타데이터 무결성을 검증한다."""

import argparse
import hashlib
import json
from pathlib import Path

from mvp_pipeline.collect_mid_forecast_history import (
    SOURCES,
    iter_issue_times,
    parse_date_range,
    validate_forecast_bytes,
)
from mvp_pipeline.common import configure_utf8_stdio, now_seoul_iso, write_json
from mvp_pipeline.contracts import MID_FORECAST_BRONZE_VERSION

DEFAULT_INPUT_ROOT = Path("data/mvp/bronze/weather/mid_forecast")
DEFAULT_REPORT = Path("data/mvp/quality/mid_forecast_bronze_validation.json")
MAX_ERROR_SAMPLES = 100


def parse_args():
    parser = argparse.ArgumentParser(
        description="중기기온·중기육상 Bronze 전체 기간 무결성 검증"
    )
    parser.add_argument("--start-date", required=True, help="발표 시작일 YYYYMMDD")
    parser.add_argument("--end-date", required=True, help="발표 종료일 YYYYMMDD")
    parser.add_argument("--issue-hour", type=int, choices=(6, 18), required=True)
    parser.add_argument("--input-root", type=Path, default=DEFAULT_INPUT_ROOT)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    return parser.parse_args()


def add_error(errors, message):
    if len(errors) < MAX_ERROR_SAMPLES:
        errors.append(message)


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise RuntimeError(f"JSON을 읽을 수 없습니다: {path}: {error}") from error


def validate_source(issue_dir, source, issue_at, errors):
    issue_text = issue_at.strftime("%Y%m%d%H")
    raw_path = issue_dir / f"{source}_raw.txt"
    metadata_path = issue_dir / f"{source}.metadata.json"
    relative_raw = raw_path.as_posix()
    if not raw_path.is_file() or not metadata_path.is_file():
        add_error(errors, f"원문 또는 메타데이터 파일 누락: {issue_text} {source}")
        return None

    raw_bytes = raw_path.read_bytes()
    try:
        metadata = read_json(metadata_path)
    except RuntimeError as error:
        add_error(errors, str(error))
        return None

    checks = {
        "bronze_version": metadata.get("bronze_version") == MID_FORECAST_BRONZE_VERSION,
        "source": metadata.get("source") == source,
        "tmfc": metadata.get("tmfc") == issue_text,
        "source_encoding": metadata.get("source_encoding") == "euc-kr",
        "response_byte_size": metadata.get("response_byte_size") == len(raw_bytes),
        "response_sha256": metadata.get("response_sha256")
        == hashlib.sha256(raw_bytes).hexdigest(),
    }
    failed = [name for name, passed in checks.items() if not passed]
    if failed:
        add_error(errors, f"메타데이터 불일치: {issue_text} {source}: {failed}")

    try:
        recalculated = validate_forecast_bytes(raw_bytes, source, issue_at)
    except (RuntimeError, UnicodeDecodeError) as error:
        add_error(errors, f"원문 내용 검증 실패: {relative_raw}: {error}")
        return None

    for field, value in recalculated.items():
        if metadata.get(field) != value:
            add_error(
                errors,
                f"원문 집계/메타데이터 불일치: {issue_text} {source} "
                f"{field}={metadata.get(field)!r}, expected={value!r}",
            )

    return {
        "source": source,
        "byte_size": len(raw_bytes),
        "sha256": hashlib.sha256(raw_bytes).hexdigest(),
        **recalculated,
    }


def validate_issue(input_root, issue_at, errors):
    issue_text = issue_at.strftime("%Y%m%d%H")
    issue_dir = input_root / f"issue={issue_text}"
    manifest_path = issue_dir / "manifest.json"
    if not manifest_path.is_file():
        add_error(errors, f"발표시각 manifest 누락: {issue_text}")
        return []

    try:
        manifest = read_json(manifest_path)
    except RuntimeError as error:
        add_error(errors, str(error))
        return []

    manifest_checks = {
        "status": manifest.get("status") == "PASS",
        "bronze_version": manifest.get("bronze_version") == MID_FORECAST_BRONZE_VERSION,
        "tmfc": manifest.get("tmfc") == issue_text,
        "expected_source_count": manifest.get("expected_source_count") == len(SOURCES),
        "completed_source_count": (
            manifest.get("saved_source_count", 0)
            + manifest.get("skipped_source_count", 0)
            == len(SOURCES)
        ),
    }
    failed = [name for name, passed in manifest_checks.items() if not passed]
    if failed:
        add_error(errors, f"manifest 불일치: {issue_text}: {failed}")

    return [
        result
        for source in SOURCES
        if (result := validate_source(issue_dir, source, issue_at, errors)) is not None
    ]


def validate_history(input_root, start_date, end_date, issue_hour):
    errors = []
    issue_count = 0
    source_results = []
    aggregate_hash = hashlib.sha256()
    for issue_at in iter_issue_times(start_date, end_date, issue_hour):
        issue_count += 1
        for result in validate_issue(input_root, issue_at, errors):
            source_results.append(result)
            aggregate_hash.update(issue_at.strftime("%Y%m%d%H").encode("ascii"))
            aggregate_hash.update(result["source"].encode("ascii"))
            aggregate_hash.update(result["sha256"].encode("ascii"))

    expected_source_count = issue_count * len(SOURCES)
    if len(source_results) != expected_source_count:
        add_error(
            errors,
            "검증된 원문 수 불일치: "
            f"actual={len(source_results)}, expected={expected_source_count}",
        )

    return {
        "status": "PASS" if not errors else "FAIL",
        "generated_at": now_seoul_iso(),
        "bronze_version": MID_FORECAST_BRONZE_VERSION,
        "input_root": str(input_root),
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "issue_hour": issue_hour,
        "expected_issue_count": issue_count,
        "validated_issue_count": issue_count
        - sum("manifest 누락" in error for error in errors),
        "expected_source_count": expected_source_count,
        "validated_source_count": len(source_results),
        "total_response_byte_size": sum(row["byte_size"] for row in source_results),
        "aggregate_sha256": aggregate_hash.hexdigest(),
        "error_count": len(errors),
        "error_samples": errors,
    }


def main():
    configure_utf8_stdio()
    args = parse_args()
    start_date, end_date = parse_date_range(args.start_date, args.end_date)
    report = validate_history(args.input_root, start_date, end_date, args.issue_hour)
    write_json(args.report, report)

    print("중기예보 Bronze 전체 검증")
    print("date range:", report["start_date"], "~", report["end_date"])
    print("issue count:", report["validated_issue_count"])
    print("source count:", report["validated_source_count"])
    print("total bytes:", report["total_response_byte_size"])
    print("aggregate SHA-256:", report["aggregate_sha256"])
    print("report:", args.report)
    if report["status"] != "PASS":
        raise RuntimeError(
            f"중기예보 Bronze 무결성 검증 실패: {report['error_samples']}"
        )
    print("PASS: 중기기온·중기육상 3년 Bronze 무결성을 확인했습니다.")


if __name__ == "__main__":
    main()
