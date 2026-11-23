import json
from datetime import datetime, timezone

import pytest

from mvp_pipeline.collect_mid_forecast_history import (
    MID_FORECAST_BRONZE_VERSION,
    artifact_paths,
    build_request_specs,
    completed_artifact,
    validate_execution_plan,
    validate_forecast_bytes,
)


def issue_at():
    return datetime(2025, 8, 27, 6, tzinfo=timezone.utc)


def temperature_raw():
    header = "# REG_ID TM_FC TM_EF MIN MAX\n"
    rows = [
        f"11B10101,202508270600,202508{day:02d}0000,A01,109,2,25,31,1,1,1,1,="
        for day in range(31, 32)
    ]
    rows += [
        "11B10101,202508270600,202509010000,A01,109,2,24,30,1,1,1,1,=",
        "11B10101,202508270600,202509020000,A01,109,2,23,29,1,1,1,1,=",
        "11B10101,202508270600,202509030000,A01,109,2,22,28,1,1,1,1,=",
    ]
    return (header + "\n".join(rows)).encode("euc-kr")


def land_raw():
    header = "# REG_ID TM_FC TM_EF WF RN_ST\n"
    valid_times = [
        "202508310000",
        "202508311200",
        "202509010000",
        "202509011200",
        "202509020000",
        "202509021200",
        "202509030000",
        "202509031200",
    ]
    rows = [
        f"11B00000,202508270600,{valid},A02,109,2,WB04,WB00,없음,흐림,40,="
        for valid in valid_times
    ]
    return (header + "\n".join(rows)).encode("euc-kr")


def test_builds_two_all_region_requests_per_issue():
    specs = build_request_specs(issue_at())

    assert len(specs) == 2
    assert {spec["source"] for spec in specs} == {
        "mid_temperature",
        "mid_land",
    }


def test_validates_d4_to_d7_temperature_rows():
    summary = validate_forecast_bytes(temperature_raw(), "mid_temperature", issue_at())

    assert summary["forecast_region_count"] == 1
    assert summary["target_d4_d7_row_count"] == 4


def test_validates_d4_to_d7_land_am_pm_rows():
    summary = validate_forecast_bytes(land_raw(), "mid_land", issue_at())

    assert summary["forecast_region_count"] == 1
    assert summary["target_d4_d7_row_count"] == 8


def test_rejects_incomplete_temperature_horizons():
    content = temperature_raw().replace(b"202509030000", b"202509040000")

    with pytest.raises(RuntimeError, match="불완전"):
        validate_forecast_bytes(content, "mid_temperature", issue_at())


def test_large_plan_requires_explicit_confirmation_except_dry_run():
    with pytest.raises(RuntimeError, match="confirm-large-run"):
        validate_execution_plan(301, confirm_large_run=False, dry_run=False)

    validate_execution_plan(301, confirm_large_run=False, dry_run=True)
    validate_execution_plan(301, confirm_large_run=True, dry_run=False)


def test_completed_artifact_checks_identity_and_hash(tmp_path):
    spec = build_request_specs(issue_at())[0]
    raw_path, metadata_path = artifact_paths(tmp_path, spec)
    raw_path.parent.mkdir(parents=True)
    content = b"sample-mid-forecast"
    raw_path.write_bytes(content)
    metadata_path.write_text(
        json.dumps(
            {
                "bronze_version": MID_FORECAST_BRONZE_VERSION,
                "tmfc": spec["issue_at"].strftime("%Y%m%d%H"),
                "source": spec["source"],
                "response_sha256": __import__("hashlib").sha256(content).hexdigest(),
            }
        ),
        encoding="utf-8",
    )

    assert completed_artifact(raw_path, metadata_path, spec) is True

    raw_path.write_bytes(b"changed")
    assert completed_artifact(raw_path, metadata_path, spec) is False
