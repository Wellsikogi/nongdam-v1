import json
from datetime import date

import pytest

from dags.price_backfill_gold_processing import (
    active_item_count,
    auction_silver_manifest_path,
    load_reusable_weight_report,
    missing_same_month_reference_slots,
    price_silver_manifest_path,
    reference_window,
    required_reference_months,
    resolve_paths,
    spark_submit_command,
    validate_completion_manifest,
)


@pytest.mark.parametrize(
    ("target_year", "expected"),
    [
        (2023, (date(2022, 1, 1), date(2022, 12, 31))),
        (2024, (date(2022, 1, 1), date(2023, 12, 31))),
        (2025, (date(2022, 1, 1), date(2024, 12, 31))),
        (2026, (date(2023, 1, 1), date(2025, 12, 31))),
    ],
)
def test_reference_window_uses_only_prior_three_completed_years(target_year, expected):
    assert reference_window(target_year, earliest_reference_year=2022) == expected


def test_required_reference_months_cover_2022_through_2025_once():
    months = required_reference_months(
        date(2023, 8, 1), date(2026, 7, 31), earliest_reference_year=2022
    )

    assert len(months) == 48
    assert months[0] == "2022-01"
    assert months[-1] == "2025-12"


def test_same_month_reference_coverage_accepts_complete_2022_baseline():
    available = [f"2022-{month:02d}" for month in range(1, 13)]
    available.extend(f"2023-{month:02d}" for month in range(8, 13))
    available.extend(f"2024-{month:02d}" for month in range(1, 13))
    available.extend(f"2025-{month:02d}" for month in range(1, 13))

    assert not missing_same_month_reference_slots(
        [2023, 2024, 2025, 2026], available, earliest_reference_year=2022
    )


def test_same_month_reference_coverage_reports_uncovered_slot():
    available = [f"2022-{month:02d}" for month in range(2, 13)]

    missing = missing_same_month_reference_slots(
        [2023], available, earliest_reference_year=2022
    )

    assert missing == [
        {
            "target_year": 2023,
            "calendar_month": 1,
            "candidate_months": ["2022-01"],
        }
    ]


def test_manifest_paths_keep_price_and_auction_silver_separate():
    root = "/nongdam/dev"

    assert price_silver_manifest_path("2023-08", root) == (
        "/nongdam/dev/silver/price_observations/year=2023/month=08/backfill/"
        "_pipeline_manifest.json"
    )
    assert auction_silver_manifest_path("2022-01", root) == (
        "/nongdam/dev/silver/auction_trades/year=2022/month=01/backfill/"
        "_pipeline_manifest.json"
    )


def test_validate_completion_manifest_checks_month_and_pass_status():
    content = json.dumps({"status": "PASS", "run_month": "2023-08"}).encode()
    assert (
        validate_completion_manifest(content, "2023-08", "가격 Silver")["status"]
        == "PASS"
    )

    with pytest.raises(RuntimeError, match="월이 다릅니다"):
        validate_completion_manifest(content, "2023-09", "가격 Silver")


def test_active_item_count_ignores_inactive_rows(tmp_path):
    path = tmp_path / "items.csv"
    path.write_text(
        "item_code,is_active\nA,true\nB,false\nC,1\n",
        encoding="utf-8",
    )

    assert active_item_count(path) == 2


def test_resolve_paths_separates_runtime_and_hdfs_layers():
    paths = resolve_paths(
        date(2023, 8, 1),
        date(2026, 7, 31),
        earliest_reference_year=2022,
        root="/nongdam/dev",
    )

    assert len(paths["price_months"]) == 36
    assert len(paths["reference_months"]) == 48
    assert paths["hdfs_gold_path"] == (
        "/nongdam/dev/gold/price_daily/backfill/20230801_20260731"
    )
    assert paths["price_silver_uri"].endswith(
        "/silver/price_observations/year=*/month=*/backfill"
    )


def test_spark_submit_command_uses_three_core_default(monkeypatch):
    monkeypatch.delenv("SPARK_CORES_MAX", raising=False)

    command = spark_submit_command("example.py", ["--input", "hdfs:///silver"])

    assert "spark.cores.max=3" in command
    assert command[-3:] == [
        "/opt/airflow/spark-jobs/example.py",
        "--input",
        "hdfs:///silver",
    ]


def test_reusable_weight_report_requires_matching_contract(tmp_path):
    retail = tmp_path / "retail.csv"
    wholesale = tmp_path / "wholesale.csv"
    report_path = tmp_path / "report.json"
    retail.touch()
    wholesale.touch()
    report_path.write_text(
        json.dumps(
            {
                "status": "PASS_WITH_WARNINGS",
                "target_year": 2025,
                "reference_start": "2022-01-01",
                "reference_end": "2024-12-31",
                "validation_errors": {"duplicate": 0},
            }
        ),
        encoding="utf-8",
    )

    report = load_reusable_weight_report(
        retail,
        wholesale,
        report_path,
        2025,
        date(2022, 1, 1),
        date(2024, 12, 31),
    )

    assert report["target_year"] == 2025
    assert (
        load_reusable_weight_report(
            retail,
            wholesale,
            report_path,
            2026,
            date(2023, 1, 1),
            date(2025, 12, 31),
        )
        is None
    )
