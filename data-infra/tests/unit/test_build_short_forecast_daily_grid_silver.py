import json

import pytest

from mvp_pipeline.short_forecast_bronze_inputs import load_bronze_inputs


def load_inputs(direct_inputs, report_path, start_date="2023-08-01"):
    return load_bronze_inputs(
        direct_inputs,
        report_path,
        start_date,
        "2023-08-01",
    )


def test_direct_input_roots_remain_available_for_smoke_runs(tmp_path):
    first = tmp_path / "first"
    second = tmp_path / "second"

    inputs, report = load_inputs([str(first), str(second)], None)

    assert inputs == [str(first), str(second)]
    assert report is None


def write_report(report_path, issue_path, *, status="PASS"):
    report = {
        "status": status,
        "bronze_version": "mvp_short_forecast_grid_bronze_v1",
        "start_date": "2023-08-01",
        "end_date": "2023-08-01",
        "issue_hour": 8,
        "selected_issue_count": 1 if status == "PASS" else 0,
        "expected_issue_count": 1,
        "error_count": 0,
        "aggregate_sha256": "a" * 64,
        "selected_issues": (
            [{"issue_path": str(issue_path)}] if status == "PASS" else []
        ),
    }
    report_path.write_text(json.dumps(report), encoding="utf-8")


def test_loads_only_selected_issue_paths_from_pass_report(tmp_path):
    issue_path = tmp_path / "worker-a" / "issue=2023080108"
    issue_path.mkdir(parents=True)
    report_path = tmp_path / "validation.json"
    write_report(report_path, issue_path)

    inputs, loaded_report = load_inputs(None, report_path)

    assert inputs == [str(issue_path)]
    assert loaded_report["aggregate_sha256"] == "a" * 64


def test_rejects_partial_team_validation_report(tmp_path):
    issue_path = tmp_path / "worker-a" / "issue=2023080108"
    report_path = tmp_path / "validation.json"
    write_report(report_path, issue_path, status="PASS_PARTIAL")

    with pytest.raises(RuntimeError, match="사용할 수 없는 Bronze 검증 보고서"):
        load_inputs(None, report_path)
