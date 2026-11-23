"""검증된 단기예보 Bronze 입력 경로를 해석하는 공통 로직."""

import json
from pathlib import Path

from mvp_pipeline.contracts import SHORT_FORECAST_BRONZE_VERSION


def load_bronze_inputs(
    direct_inputs,
    input_report,
    start_date,
    end_date,
    *,
    issue_hour=8,
):
    if direct_inputs:
        return list(direct_inputs), None

    report_path = Path(input_report)
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise RuntimeError(
            f"팀 Bronze 통합 검증 보고서를 읽을 수 없습니다: {report_path}: {error}"
        ) from error

    checks = {
        "status": report.get("status") == "PASS",
        "bronze_version": report.get("bronze_version") == SHORT_FORECAST_BRONZE_VERSION,
        "start_date": report.get("start_date") == start_date,
        "end_date": report.get("end_date") == end_date,
        "issue_hour": report.get("issue_hour") == issue_hour,
        "complete_coverage": report.get("selected_issue_count")
        == report.get("expected_issue_count"),
        "no_errors": report.get("error_count") == 0,
    }
    failed = [name for name, passed in checks.items() if not passed]
    if failed:
        raise RuntimeError(
            f"Silver 입력으로 사용할 수 없는 Bronze 검증 보고서입니다: {failed}"
        )

    selected_issues = report.get("selected_issues")
    if not isinstance(selected_issues, list) or not selected_issues:
        raise RuntimeError("Bronze 검증 보고서에 선택된 발표본이 없습니다.")
    input_paths = [str(row.get("issue_path", "")) for row in selected_issues]
    if any(not path for path in input_paths):
        raise RuntimeError("Bronze 검증 보고서에 빈 발표본 경로가 있습니다.")
    if len(input_paths) != len(set(input_paths)):
        raise RuntimeError("Bronze 검증 보고서에 중복 발표본 경로가 있습니다.")
    missing_paths = [path for path in input_paths if not Path(path).is_dir()]
    if missing_paths:
        raise RuntimeError(
            "Bronze 검증 후 이동되거나 삭제된 발표본 경로가 있습니다: "
            f"{missing_paths[:10]}"
        )
    return input_paths, report
