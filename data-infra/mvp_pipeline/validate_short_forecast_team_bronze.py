"""여러 팀원의 단기예보 Bronze를 복사 없이 통합 검증한다."""

import argparse
import hashlib
from collections import Counter
from pathlib import Path

from mvp_pipeline.collect_short_forecast_grid_history import (
    iter_issue_times,
    parse_date_range,
)
from mvp_pipeline.common import configure_utf8_stdio, now_seoul_iso, write_json
from mvp_pipeline.contracts import SHORT_FORECAST_BRONZE_VERSION
from mvp_pipeline.validate_short_forecast_bronze_history import (
    EXPECTED_REQUESTS_PER_ISSUE,
    MAX_ERROR_SAMPLES,
    validate_issue,
)

DEFAULT_REPORT = Path("data/mvp/quality/short_forecast_team_bronze_validation.json")


def parse_args():
    parser = argparse.ArgumentParser(
        description="여러 팀원의 단기예보 Bronze를 날짜별로 선택하고 통합 검증"
    )
    parser.add_argument(
        "--input-root",
        action="append",
        type=Path,
        required=True,
        help="팀원 short_forecast_output 경로. 팀원 수만큼 반복 지정",
    )
    parser.add_argument("--start-date", required=True, help="발표 시작일 YYYYMMDD")
    parser.add_argument("--end-date", required=True, help="발표 종료일 YYYYMMDD")
    parser.add_argument(
        "--issue-hour", type=int, default=8, choices=(2, 5, 8, 11, 14, 17, 20, 23)
    )
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument(
        "--allow-incomplete",
        action="store_true",
        help="수집 중에는 누락 발표일을 실패로 처리하지 않음",
    )
    return parser.parse_args()


def add_error(errors, message):
    if len(errors) < MAX_ERROR_SAMPLES:
        errors.append(message)


def artifact_signature(results):
    digest = hashlib.sha256()
    for result in sorted(results, key=lambda row: row["relative_path"]):
        digest.update(result["relative_path"].encode("utf-8"))
        digest.update(result["sha256"].encode("ascii"))
    return digest.hexdigest()


def manifest_candidates(input_roots, issue_at):
    issue_directory = f"issue={issue_at.strftime('%Y%m%d%H')}"
    return [
        (index, root, root / issue_directory)
        for index, root in enumerate(input_roots)
        if (root / issue_directory / "manifest.json").is_file()
    ]


def partial_candidates(input_roots, issue_at):
    issue_directory = f"issue={issue_at.strftime('%Y%m%d%H')}"
    return [
        index
        for index, root in enumerate(input_roots)
        if (root / issue_directory).is_dir()
        and not (root / issue_directory / "manifest.json").is_file()
    ]


def validate_team_roots(
    input_roots,
    start_date,
    end_date,
    issue_hour,
    *,
    allow_incomplete=False,
):
    planned_issues = list(iter_issue_times(start_date, end_date, issue_hour))
    errors = []
    selected_issues = []
    selected_artifacts = []
    incomplete_issues = []
    identical_duplicate_issues = []
    conflicting_duplicate_issues = []
    partial_issue_locations = []

    for issue_at in planned_issues:
        issue_text = issue_at.strftime("%Y%m%d%H")
        candidates = manifest_candidates(input_roots, issue_at)
        partial_root_indices = partial_candidates(input_roots, issue_at)
        if partial_root_indices:
            partial_issue_locations.append(
                {
                    "tmfc": issue_text,
                    "input_root_indices": partial_root_indices,
                }
            )
        if not candidates:
            incomplete_issues.append(issue_text)
            if not allow_incomplete:
                add_error(errors, f"완료 manifest가 없는 발표시각: {issue_text}")
            continue

        validated = []
        for root_index, root, issue_path in candidates:
            candidate_errors = []
            results = validate_issue(root, issue_at, candidate_errors)
            if candidate_errors:
                for message in candidate_errors:
                    add_error(
                        errors,
                        f"입력 루트 {root_index} ({root}) 검증 실패: {message}",
                    )
                continue
            validated.append(
                {
                    "input_root_index": root_index,
                    "input_root": root,
                    "issue_path": issue_path,
                    "results": results,
                    "signature": artifact_signature(results),
                }
            )

        if not validated:
            continue

        signatures = {candidate["signature"] for candidate in validated}
        if len(signatures) > 1:
            conflicting_duplicate_issues.append(issue_text)
            add_error(
                errors,
                f"동일 발표시각의 원본 내용이 서로 다름: {issue_text}",
            )
            continue
        if len(validated) > 1:
            identical_duplicate_issues.append(issue_text)

        selected = min(validated, key=lambda candidate: candidate["input_root_index"])
        selected_issues.append(
            {
                "tmfc": issue_text,
                "input_root_index": selected["input_root_index"],
                "issue_path": str(selected["issue_path"]),
                "artifact_count": len(selected["results"]),
                "artifact_signature": selected["signature"],
            }
        )
        selected_artifacts.extend(selected["results"])

    expected_selected_artifacts = len(selected_issues) * EXPECTED_REQUESTS_PER_ISSUE
    if len(selected_artifacts) != expected_selected_artifacts:
        add_error(
            errors,
            "선택된 발표본의 원문 수 불일치: "
            f"actual={len(selected_artifacts)}, expected={expected_selected_artifacts}",
        )

    aggregate_hash = hashlib.sha256()
    for issue in selected_issues:
        aggregate_hash.update(issue["tmfc"].encode("ascii"))
        aggregate_hash.update(issue["artifact_signature"].encode("ascii"))

    variable_counts = Counter(artifact["variable"] for artifact in selected_artifacts)
    status = "FAIL" if errors else ("PASS_PARTIAL" if incomplete_issues else "PASS")
    return {
        "status": status,
        "generated_at": now_seoul_iso(),
        "bronze_version": SHORT_FORECAST_BRONZE_VERSION,
        "validation_mode": "partial" if allow_incomplete else "strict",
        "input_roots": [str(root) for root in input_roots],
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "issue_hour": issue_hour,
        "expected_issue_count": len(planned_issues),
        "selected_issue_count": len(selected_issues),
        "incomplete_issue_count": len(incomplete_issues),
        "completion_ratio": (
            len(selected_issues) / len(planned_issues) if planned_issues else 0.0
        ),
        "expected_artifact_count": len(planned_issues) * EXPECTED_REQUESTS_PER_ISSUE,
        "validated_artifact_count": len(selected_artifacts),
        "validated_variable_counts": dict(sorted(variable_counts.items())),
        "total_response_byte_size": sum(
            artifact["byte_size"] for artifact in selected_artifacts
        ),
        "unavailable_all_zero_tmp_artifact_count": sum(
            artifact["all_zero_temperature_grid"] for artifact in selected_artifacts
        ),
        "identical_duplicate_issue_count": len(identical_duplicate_issues),
        "identical_duplicate_issue_samples": identical_duplicate_issues[:30],
        "conflicting_duplicate_issue_count": len(conflicting_duplicate_issues),
        "conflicting_duplicate_issue_samples": conflicting_duplicate_issues[:30],
        "partial_issue_location_count": len(partial_issue_locations),
        "partial_issue_location_samples": partial_issue_locations[:30],
        "incomplete_issue_samples": incomplete_issues[:30],
        "aggregate_sha256": aggregate_hash.hexdigest(),
        "selected_issues": selected_issues,
        "error_count": len(errors),
        "error_samples": errors,
    }


def main():
    configure_utf8_stdio()
    args = parse_args()
    start_date, end_date = parse_date_range(args.start_date, args.end_date)
    report = validate_team_roots(
        args.input_root,
        start_date,
        end_date,
        args.issue_hour,
        allow_incomplete=args.allow_incomplete,
    )
    write_json(args.report, report)

    print("팀 분산 단기예보 Bronze 통합 검증")
    print("input roots:", len(args.input_root))
    print("mode:", report["validation_mode"])
    print("date range:", report["start_date"], "~", report["end_date"])
    print(
        "selected issues:",
        f"{report['selected_issue_count']}/{report['expected_issue_count']}",
        f"({report['completion_ratio']:.1%})",
    )
    print("validated artifacts:", report["validated_artifact_count"])
    print("identical duplicate issues:", report["identical_duplicate_issue_count"])
    print("conflicting duplicate issues:", report["conflicting_duplicate_issue_count"])
    print("aggregate SHA-256:", report["aggregate_sha256"])
    print("report:", args.report.resolve())
    if report["status"] == "FAIL":
        raise RuntimeError(f"팀 Bronze 통합 검증 실패: {report['error_samples']}")
    if report["status"] == "PASS_PARTIAL":
        print("PASS_PARTIAL: 완료된 발표본은 정상이며 수집할 날짜가 남았습니다.")
    else:
        print("PASS: 전체 발표일을 중복 없이 선택하고 원본 무결성을 확인했습니다.")


if __name__ == "__main__":
    main()
