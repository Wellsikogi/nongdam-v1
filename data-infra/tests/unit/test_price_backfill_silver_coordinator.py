import pytest

from dags.price_backfill_silver_coordinator import (
    iter_month_labels,
    month_manifest_paths,
    plan_months,
)


class FakeHdfsClient:
    def __init__(self, existing_paths):
        self.existing_paths = set(existing_paths)

    def exists(self, path):
        return path in self.existing_paths


def test_iter_month_labels_crosses_year_boundary():
    assert list(iter_month_labels("2023-11", "2024-02")) == [
        "2023-11",
        "2023-12",
        "2024-01",
        "2024-02",
    ]


def test_iter_month_labels_rejects_reverse_range():
    with pytest.raises(ValueError, match="start_month"):
        list(iter_month_labels("2024-02", "2023-11"))


def test_plan_months_skips_completed_and_pending_months():
    root = "/nongdam/dev"
    august_bronze, august_silver = month_manifest_paths("2023-08", root)
    september_bronze, _ = month_manifest_paths("2023-09", root)
    client = FakeHdfsClient({august_bronze, august_silver, september_bronze})

    ready, status = plan_months(client, "2023-08", "2023-10", root)

    assert ready == [{"run_month": "2023-09"}]
    assert status == {
        "ready": ["2023-09"],
        "completed": ["2023-08"],
        "pending_bronze": ["2023-10"],
    }
