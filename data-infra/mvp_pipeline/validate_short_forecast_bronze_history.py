"""단기예보 전국 격자 Bronze의 기간·파일·해시·메타데이터를 검증한다."""

import argparse
import hashlib
import json
from pathlib import Path

from mvp_pipeline.collect_short_forecast_grid_history import (
    EXPECTED_VALUE_COUNT,
    GRID_HEIGHT,
    GRID_WIDTH,
    artifact_paths,
    build_request_specs,
    iter_issue_times,
    parse_date_range,
    validate_horizons,
)
from mvp_pipeline.common import configure_utf8_stdio, now_seoul_iso, write_json
from mvp_pipeline.contracts import SHORT_FORECAST_BRONZE_VERSION

DEFAULT_INPUT_ROOT = Path("data/mvp/bronze/weather/short_forecast_grid")
DEFAULT_REPORT = Path("data/mvp/quality/short_forecast_bronze_validation.json")
EXPECTED_REQUESTS_PER_ISSUE = 150
DEFAULT_HORIZONS = (1, 2, 3)
EXPECTED_VARIABLES = {"TMP", "PCP", "TMN", "TMX"}
MAX_ERROR_SAMPLES = 100


def parse_args():
    parser = argparse.ArgumentParser(
        description="단기예보 전국 격자 Bronze 전체 기간 무결성 검증"
    )
    parser.add_argument("--start-date", required=True, help="발표 시작일 YYYYMMDD")
    parser.add_argument("--end-date", required=True, help="발표 종료일 YYYYMMDD")
    parser.add_argument(
        "--issue-hour", type=int, default=8, choices=(2, 5, 8, 11, 14, 17, 20, 23)
    )
    parser.add_argument(
        "--horizons",
        nargs="+",
        type=int,
        default=DEFAULT_HORIZONS,
        help="검증할 예보일 목록. 전체는 1 2 3, D+3 전용은 3",
    )
    parser.add_argument("--input-root", type=Path, default=DEFAULT_INPUT_ROOT)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument(
        "--allow-incomplete",
        action="store_true",
        help="수집 중에는 manifest가 완성된 발표본만 검증하고 누락일은 실패시키지 않음",
    )
    return parser.parse_args()


def add_error(errors, message):
    if len(errors) < MAX_ERROR_SAMPLES:
        errors.append(message)


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise RuntimeError(f"JSON을 읽을 수 없습니다: {path}: {error}") from error


def completed_issue_times(input_root, planned_issues):
    completed = []
    incomplete = []
    for issue_at in planned_issues:
        issue_text = issue_at.strftime("%Y%m%d%H")
        manifest_path = input_root / f"issue={issue_text}" / "manifest.json"
        if manifest_path.is_file():
            completed.append(issue_at)
        else:
            incomplete.append(issue_at)
    return completed, incomplete


def validate_manifest(
    manifest_path,
    issue_at,
    expected_request_count,
    errors,
    horizons=DEFAULT_HORIZONS,
):
    issue_text = issue_at.strftime("%Y%m%d%H")
    try:
        manifest = read_json(manifest_path)
    except RuntimeError as error:
        add_error(errors, str(error))
        return None
    checks = {
        "status": manifest.get("status") == "PASS",
        "bronze_version": manifest.get("bronze_version")
        == SHORT_FORECAST_BRONZE_VERSION,
        "tmfc": manifest.get("tmfc") == issue_text,
        "expected_request_count": manifest.get("expected_request_count")
        == expected_request_count,
        "completed_request_count": (
            manifest.get("saved_request_count", 0)
            + manifest.get("skipped_request_count", 0)
            == expected_request_count
        ),
        "horizons": manifest.get("horizons") == list(horizons),
        "variables": set(manifest.get("variables", [])) == EXPECTED_VARIABLES,
    }
    failed = [name for name, passed in checks.items() if not passed]
    if failed:
        add_error(errors, f"manifest 불일치: {issue_text}: {failed}")
    return manifest


def validate_artifact(input_root, spec, errors):
    raw_path, metadata_path = artifact_paths(input_root, spec)
    issue_text = spec["issue_at"].strftime("%Y%m%d%H")
    valid_text = spec["valid_at"].strftime("%Y%m%d%H")
    variable = spec["variable"]
    if not raw_path.is_file() or not metadata_path.is_file():
        add_error(
            errors,
            f"원문 또는 메타데이터 누락: {issue_text} {valid_text} {variable}",
        )
        return None
    try:
        metadata = read_json(metadata_path)
        raw_bytes = raw_path.read_bytes()
    except (OSError, RuntimeError) as error:
        add_error(errors, f"파일 읽기 실패: {raw_path}: {error}")
        return None

    sha256 = hashlib.sha256(raw_bytes).hexdigest()
    valid_count = metadata.get("valid_value_count")
    missing_count = metadata.get("missing_value_count")
    counts_consistent = (
        isinstance(valid_count, int)
        and isinstance(missing_count, int)
        and valid_count + missing_count == EXPECTED_VALUE_COUNT
    )
    checks = {
        "bronze_version": metadata.get("bronze_version")
        == SHORT_FORECAST_BRONZE_VERSION,
        "tmfc": metadata.get("tmfc") == issue_text,
        "tmef": metadata.get("tmef") == valid_text,
        "variable": metadata.get("variable") == variable,
        "horizon_day": metadata.get("horizon_day") == spec["horizon_day"],
        "grid_width": metadata.get("grid_width") == GRID_WIDTH,
        "grid_height": metadata.get("grid_height") == GRID_HEIGHT,
        "received_value_count": metadata.get("received_value_count")
        == EXPECTED_VALUE_COUNT,
        "valid_missing_counts": counts_consistent,
        "response_byte_size": metadata.get("response_byte_size") == len(raw_bytes),
        "response_sha256": metadata.get("response_sha256") == sha256,
        "timezone": metadata.get("timezone") == "Asia/Seoul",
    }
    failed = [name for name, passed in checks.items() if not passed]
    if failed:
        add_error(
            errors,
            f"원문/메타데이터 불일치: {issue_text} {valid_text} {variable}: {failed}",
        )
    return {
        "relative_path": raw_path.relative_to(input_root).as_posix(),
        "byte_size": len(raw_bytes),
        "sha256": sha256,
        "variable": variable,
        "horizon_day": spec["horizon_day"],
        "all_zero_temperature_grid": (
            variable == "TMP"
            and metadata.get("valid_minimum") == 0.0
            and metadata.get("valid_maximum") == 0.0
        ),
    }


def validate_issue(input_root, issue_at, errors, horizons=DEFAULT_HORIZONS):
    horizons = validate_horizons(horizons)
    specs = build_request_specs(issue_at, horizons)
    issue_text = issue_at.strftime("%Y%m%d%H")
    manifest_path = input_root / f"issue={issue_text}" / "manifest.json"
    if (
        validate_manifest(
            manifest_path,
            issue_at,
            len(specs),
            errors,
            horizons=horizons,
        )
        is None
    ):
        return []
    return [
        result
        for spec in specs
        if (result := validate_artifact(input_root, spec, errors)) is not None
    ]


def validate_history(
    input_root,
    start_date,
    end_date,
    issue_hour,
    *,
    allow_incomplete=False,
    horizons=DEFAULT_HORIZONS,
):
    horizons = validate_horizons(horizons)
    planned_issues = list(iter_issue_times(start_date, end_date, issue_hour))
    expected_requests_per_issue = (
        len(build_request_specs(planned_issues[0], horizons)) if planned_issues else 0
    )
    completed_issues, incomplete_issues = completed_issue_times(
        input_root, planned_issues
    )
    errors = []
    if not allow_incomplete and incomplete_issues:
        for issue_at in incomplete_issues:
            add_error(
                errors, f"발표시각 manifest 누락: {issue_at.strftime('%Y%m%d%H')}"
            )

    artifact_results = []
    aggregate_hash = hashlib.sha256()
    for issue_at in completed_issues:
        for result in validate_issue(input_root, issue_at, errors, horizons=horizons):
            artifact_results.append(result)
            aggregate_hash.update(result["relative_path"].encode("utf-8"))
            aggregate_hash.update(result["sha256"].encode("ascii"))

    expected_completed_artifacts = len(completed_issues) * expected_requests_per_issue
    if len(artifact_results) != expected_completed_artifacts:
        add_error(
            errors,
            "완료 발표본의 검증 원문 수 불일치: "
            f"actual={len(artifact_results)}, expected={expected_completed_artifacts}",
        )

    status = "FAIL" if errors else ("PASS_PARTIAL" if incomplete_issues else "PASS")
    return {
        "status": status,
        "generated_at": now_seoul_iso(),
        "bronze_version": SHORT_FORECAST_BRONZE_VERSION,
        "validation_mode": "partial" if allow_incomplete else "strict",
        "input_root": str(input_root),
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "issue_hour": issue_hour,
        "horizons": horizons,
        "expected_requests_per_issue": expected_requests_per_issue,
        "expected_issue_count": len(planned_issues),
        "completed_issue_count": len(completed_issues),
        "incomplete_issue_count": len(incomplete_issues),
        "completion_ratio": (
            len(completed_issues) / len(planned_issues) if planned_issues else 0.0
        ),
        "expected_artifact_count": len(planned_issues) * expected_requests_per_issue,
        "validated_artifact_count": len(artifact_results),
        "total_response_byte_size": sum(row["byte_size"] for row in artifact_results),
        "validated_variable_counts": dict(
            sorted(
                (variable, sum(row["variable"] == variable for row in artifact_results))
                for variable in EXPECTED_VARIABLES
            )
        ),
        "unavailable_all_zero_tmp_artifact_count": sum(
            row["all_zero_temperature_grid"] for row in artifact_results
        ),
        "aggregate_sha256": aggregate_hash.hexdigest(),
        "incomplete_issue_samples": [
            issue_at.strftime("%Y%m%d%H") for issue_at in incomplete_issues[:30]
        ],
        "error_count": len(errors),
        "error_samples": errors,
    }


def main():
    configure_utf8_stdio()
    args = parse_args()
    start_date, end_date = parse_date_range(args.start_date, args.end_date)
    report = validate_history(
        args.input_root,
        start_date,
        end_date,
        args.issue_hour,
        allow_incomplete=args.allow_incomplete,
        horizons=args.horizons,
    )
    write_json(args.report, report)

    print("단기예보 Bronze 이력 검증")
    print("mode:", report["validation_mode"])
    print("date range:", report["start_date"], "~", report["end_date"])
    print(
        "completed issues:",
        f"{report['completed_issue_count']}/{report['expected_issue_count']}",
        f"({report['completion_ratio']:.1%})",
    )
    print("validated artifacts:", report["validated_artifact_count"])
    print("total bytes:", report["total_response_byte_size"])
    print("aggregate SHA-256:", report["aggregate_sha256"])
    print("report:", args.report.resolve())
    if report["status"] == "FAIL":
        raise RuntimeError(f"단기예보 Bronze 검증 실패: {report['error_samples']}")
    if report["status"] == "PASS_PARTIAL":
        print("PASS_PARTIAL: 수집 완료된 발표본은 정상이며 백필은 계속 진행 중입니다.")
    else:
        print("PASS: 선택한 기간·예보일의 단기예보 Bronze 무결성을 확인했습니다.")


if __name__ == "__main__":
    main()
