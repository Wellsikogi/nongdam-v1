import json

import pytest

from mvp_pipeline.publish_weather_history_layers import (
    artifact_plan,
    quality_plan,
    validate_inputs,
)


def test_artifact_plan_separates_history_from_daily_paths(tmp_path):
    plan = artifact_plan(tmp_path, "/nongdam/dev")

    assert len(plan) == 6
    assert all("/weather/history/" in row["destination"] for row in plan)
    assert {row["name"] for row in plan} == {
        "asos_station_daily_silver",
        "short_forecast_d12_silver",
        "short_forecast_d3_silver",
        "mid_forecast_d47_silver",
        "regional_weather_observed_gold",
        "regional_weather_forecast_gold",
    }


def test_validate_inputs_requires_every_quality_report_to_pass(tmp_path):
    artifacts = artifact_plan(tmp_path, "/nongdam/dev")
    for row in artifacts:
        row["source"].mkdir(parents=True)
    reports = quality_plan(tmp_path)
    for path in reports:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"status": "PASS"}), encoding="utf-8")

    assert len(validate_inputs(artifacts, reports)) == 5

    reports[-1].write_text(json.dumps({"status": "FAIL"}), encoding="utf-8")
    with pytest.raises(RuntimeError, match="PASS가 아닌"):
        validate_inputs(artifacts, reports)


def test_validate_inputs_rejects_missing_artifact(tmp_path):
    with pytest.raises(RuntimeError, match="입력이 없습니다"):
        validate_inputs(artifact_plan(tmp_path, "/nongdam/dev"), [])
