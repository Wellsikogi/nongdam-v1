from datetime import date

import pytest

from dags.catchup_coordinator import (
    catchup_coordinator,
    catchup_day_paths,
    iter_dates,
    month_daily_silver_manifests,
    plan_dates,
    plan_months,
    resolve_end_date,
    shipment_gold_manifest,
)


class FakeClient:
    def __init__(self, paths):
        self.paths = set(paths)

    def exists(self, path):
        return path in self.paths


def test_catchup_coordinator_dag_is_created():
    assert catchup_coordinator().dag_id == "nongdam_catchup_coordinator"


def test_resolve_end_date_defaults_to_previous_day():
    assert resolve_end_date("", today=date(2026, 9, 18)) == date(2026, 9, 17)


def test_iter_dates_rejects_reverse_range():
    with pytest.raises(ValueError, match="start_date"):
        list(iter_dates(date(2026, 8, 2), date(2026, 8, 1)))


def test_day_paths_align_issue_and_observation_dates():
    paths = catchup_day_paths(date(2026, 8, 2), "/nongdam/prod")

    assert paths["observation_date"] == "2026-08-01"
    assert paths["auction_trading_day"]
    assert not paths["price_survey_day"]
    assert paths["final_manifests"][0].endswith(
        "/silver/auction_trades/date=2026-08-01/_pipeline_manifest.json"
    )
    assert not any("price_daily" in path for path in paths["final_manifests"])
    assert paths["final_manifests"][2].endswith(
        "/gold/weather/forecast/issue=20260802/_pipeline_manifest.json"
    )


def test_day_paths_require_price_gold_for_weekday_observation():
    paths = catchup_day_paths(date(2026, 8, 1), "/nongdam/prod")

    assert paths["price_survey_day"]
    assert any(
        "price_daily/date=2026-07-31" in path for path in paths["final_manifests"]
    )


def test_day_paths_do_not_require_auction_silver_for_sunday():
    paths = catchup_day_paths(date(2026, 8, 3), "/nongdam/prod")

    assert not paths["auction_trading_day"]
    assert not any("auction_trades" in path for path in paths["final_manifests"])


def test_plan_dates_skips_complete_days_and_limits_selection():
    root = "/nongdam/prod"
    complete = catchup_day_paths(date(2026, 8, 1), root)
    selected, status = plan_dates(
        FakeClient(complete["final_manifests"]),
        date(2026, 8, 1),
        date(2026, 8, 3),
        root,
        max_dates=1,
    )

    assert selected == [{"run_date": "2026-08-02"}]
    assert status == {
        "completed": ["2026-08-01"],
        "selected": ["2026-08-02"],
        "remaining": ["2026-08-03"],
    }


def test_plan_dates_accepts_weekday_without_operational_price_gold():
    root = "/nongdam/prod"
    paths = catchup_day_paths(date(2026, 8, 18), root)
    assert paths["price_survey_day"]
    existing = [
        path
        for path in paths["final_manifests"]
        if path != paths["price_gold_manifest"]
    ] + [paths["no_operational_price_marker"]]

    selected, status = plan_dates(
        FakeClient(existing),
        date(2026, 8, 18),
        date(2026, 8, 18),
        root,
        max_dates=1,
    )

    assert selected == []
    assert status["completed"] == ["2026-08-18"]


def test_plan_months_requires_every_daily_silver_manifest():
    root = "/nongdam/prod"
    august = month_daily_silver_manifests("2026-08", root)
    selected, status = plan_months(
        FakeClient(august),
        date(2026, 8, 2),
        date(2026, 9, 1),
        root,
    )

    assert selected == [{"run_month": "2026-08"}]
    assert status["ready"] == ["2026-08"]


def test_month_daily_silver_manifests_exclude_sundays_but_keep_saturdays():
    manifests = month_daily_silver_manifests("2026-08", "/nongdam/prod")

    assert len(manifests) == 26
    assert any("date=2026-08-01" in path for path in manifests)
    assert not any("date=2026-08-02" in path for path in manifests)


def test_plan_months_skips_existing_gold():
    root = "/nongdam/prod"
    existing = [shipment_gold_manifest("2026-08", root)]
    selected, status = plan_months(
        FakeClient(existing),
        date(2026, 8, 2),
        date(2026, 9, 1),
        root,
    )

    assert selected == []
    assert status["completed"] == ["2026-08"]
