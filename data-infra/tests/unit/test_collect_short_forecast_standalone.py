import importlib.util
from pathlib import Path

SCRIPT_PATH = (
    Path(__file__).resolve().parents[2]
    / "scripts"
    / "collect_short_forecast_standalone.py"
)
SPEC = importlib.util.spec_from_file_location(
    "collect_short_forecast_standalone",
    SCRIPT_PATH,
)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_assignments_are_unique_and_have_expected_coverage():
    issue_times = [
        issue
        for ranges in MODULE.ASSIGNMENTS.values()
        for issue in MODULE.iter_issue_times(ranges)
    ]

    # 이미 완료된 100일을 제외한 996일이며, 이 중 3일은 부분 수집분을 이어받는다.
    assert len(issue_times) == 996
    assert len(set(issue_times)) == 996


def test_each_issue_builds_150_requests():
    issue_at = next(MODULE.iter_issue_times(MODULE.ASSIGNMENTS["A"]))
    specs = MODULE.build_request_specs(issue_at)

    assert len(specs) == 150
    assert {spec["horizon_day"] for spec in specs} == {1, 2, 3}
    assert {spec["variable"] for spec in specs} == {"TMP", "PCP", "TMN", "TMX"}


def test_status_only_writes_report_without_api_call(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "sys.argv",
        [
            str(SCRIPT_PATH),
            "F",
            "--output-root",
            str(tmp_path),
            "--status-only",
        ],
    )

    assert MODULE.main() == 0
    assert (tmp_path / "worker_F_status.json").exists()
