from datetime import date

import pytest

from dags.weather_backfill_coordinator import day_paths, iter_dates, plan_dates


class FakeClient:
    def __init__(self, paths):
        self.paths = set(paths)

    def exists(self, path):
        return path in self.paths


def test_iter_dates_includes_both_ends():
    assert list(iter_dates(date(2025, 4, 20), date(2025, 4, 22))) == [
        date(2025, 4, 20),
        date(2025, 4, 21),
        date(2025, 4, 22),
    ]


def test_iter_dates_rejects_reverse_range():
    with pytest.raises(ValueError, match="start_date"):
        list(iter_dates(date(2025, 4, 22), date(2025, 4, 20)))


def test_day_paths_use_previous_day_for_asos_and_observed_gold():
    paths = day_paths(date(2025, 4, 20), "/nongdam/dev")

    assert paths["bronze_manifests"][0].endswith(
        "/asos/date=2025-04-19/_upload_manifest.json"
    )
    assert paths["bronze_manifests"][1].endswith(
        "/short_forecast/issue=2025042008/_upload_manifest.json"
    )
    assert paths["bronze_manifests"][2].endswith(
        "/short_forecast/issue=2025042023/_upload_manifest.json"
    )
    assert paths["bronze_manifests"][3].endswith(
        "/mid_forecast/issue=2025042006/_upload_manifest.json"
    )


def test_plan_dates_selects_only_complete_bronze_and_skips_gold():
    root = "/nongdam/dev"
    completed = day_paths(date(2025, 4, 20), root)
    ready = day_paths(date(2025, 4, 21), root)
    existing = completed["gold_manifests"] + ready["bronze_manifests"]

    selected, status = plan_dates(
        FakeClient(existing),
        date(2025, 4, 20),
        date(2025, 4, 22),
        root,
        max_dates=7,
    )

    assert selected == [{"run_date": "2025-04-21"}]
    assert status == {
        "completed": ["2025-04-20"],
        "ready": ["2025-04-21"],
        "pending_bronze": ["2025-04-22"],
    }


def test_plan_dates_limits_selected_batch_without_losing_status():
    root = "/nongdam/dev"
    days = [date(2025, 4, 20), date(2025, 4, 21)]
    existing = [
        path for day in days for path in day_paths(day, root)["bronze_manifests"]
    ]

    selected, status = plan_dates(
        FakeClient(existing), days[0], days[-1], root, max_dates=1
    )

    assert selected == [{"run_date": "2025-04-20"}]
    assert status["ready"] == ["2025-04-20", "2025-04-21"]
