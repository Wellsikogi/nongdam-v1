from datetime import date
from types import SimpleNamespace

import pendulum
import pytest

from dags.monthly_regional_shipment_gold_processing import (
    auction_month_dates,
    month_dates,
    month_paths,
    previous_month,
    resolve_run_month,
    resolve_run_month_from_context,
    shipment_available_at,
    shipment_spark_arguments,
    spark_submit_command,
    validate_daily_silver_manifest,
    validate_month,
)


def test_auction_month_dates_keeps_saturday_and_excludes_sunday():
    days = auction_month_dates("2026-08")

    assert "2026-08-01" in days
    assert "2026-08-02" not in days
    assert len(days) == 26


def test_month_dates_supports_leap_year():
    dates = month_dates("2024-02")

    assert len(dates) == 29
    assert dates[0] == "2024-02-01"
    assert dates[-1] == "2024-02-29"


@pytest.mark.parametrize("value", ["", "2026-9", "2026-13", "202609"])
def test_validate_month_rejects_invalid_values(value):
    with pytest.raises(ValueError):
        validate_month(value)


def test_previous_month_crosses_year_boundary():
    assert previous_month(date(2027, 1, 4)) == "2026-12"


def test_shipment_available_at_uses_fourth_day_of_next_month():
    assert shipment_available_at("2026-08") == "2026-09-04T06:00:00+09:00"
    assert shipment_available_at("2026-12") == "2027-01-04T06:00:00+09:00"


def test_resolve_run_month_prefers_dag_run_conf():
    assert (
        resolve_run_month(
            {"run_month": "2026-07"},
            {"run_month": "2026-08"},
        )
        == "2026-08"
    )


def test_manual_run_uses_configured_month_without_data_interval():
    context = {
        "params": {"run_month": ""},
        "dag_run": SimpleNamespace(conf={"run_month": "2026-08"}),
    }

    assert resolve_run_month_from_context(context) == "2026-08"


def test_scheduled_run_uses_previous_month_in_seoul_timezone():
    context = {
        "params": {"run_month": ""},
        "dag_run": SimpleNamespace(conf={}),
        "data_interval_end": pendulum.datetime(2026, 10, 3, 22, 0, tz="UTC"),
    }

    assert resolve_run_month_from_context(context) == "2026-09"


def test_manual_run_without_month_or_interval_fails_clearly():
    context = {
        "params": {"run_month": ""},
        "dag_run": SimpleNamespace(conf={}),
    }

    with pytest.raises(ValueError, match="run_month"):
        resolve_run_month_from_context(context)


def test_month_paths_use_operational_gold_path_without_backfill():
    paths = month_paths("2026-08", root="/nongdam/prod")

    assert paths["source_silver_glob"] == (
        "/nongdam/prod/silver/auction_trades/date=2026-08-*"
    )
    assert paths["gold_path"] == (
        "/nongdam/prod/gold/regional_shipment_monthly/year=2026/month=08"
    )
    assert "backfill" not in paths["gold_path"]


def test_monthly_spark_input_uses_silver_root_as_base_path():
    paths = {
        **month_paths("2026-08", root="/nongdam/prod"),
        "source_partition_count": 26,
        "expected_source_partitions": 26,
    }

    arguments = shipment_spark_arguments(paths)

    assert arguments[arguments.index("--input") + 1] == (
        "hdfs://namenode:9000/nongdam/prod/silver/auction_trades/date=2026-08-*"
    )
    assert arguments[arguments.index("--input-base-path") + 1] == (
        "hdfs://namenode:9000/nongdam/prod/silver/auction_trades"
    )


def test_validate_daily_silver_manifest_accepts_completed_partition():
    path = "/nongdam/prod/silver/auction_trades/date=2026-08-01"
    manifest = {
        "status": "PASS",
        "processing_date": "2026-08-01",
        "final_silver_path": path,
        "bronze_file_count": 33,
        "row_count": 123,
        "eligible_row_count": 100,
    }

    assert validate_daily_silver_manifest(manifest, "2026-08-01", path) == {
        "processing_date": "2026-08-01",
        "row_count": 123,
        "eligible_row_count": 100,
    }


def test_validate_daily_silver_manifest_rejects_wrong_partition():
    path = "/nongdam/prod/silver/auction_trades/date=2026-08-01"
    manifest = {
        "status": "PASS",
        "processing_date": "2026-08-02",
        "final_silver_path": path,
        "bronze_file_count": 32,
        "row_count": 123,
    }

    with pytest.raises(RuntimeError, match="manifest"):
        validate_daily_silver_manifest(manifest, "2026-08-01", path)


def test_spark_submit_command_uses_monthly_shipment_shuffle_setting(monkeypatch):
    monkeypatch.setenv(
        "MONTHLY_SHIPMENT_SHUFFLE_CONF",
        "spark.sql.shuffle.partitions=24",
    )

    command = spark_submit_command("example.py", ["--input", "hdfs:///silver"])

    assert "spark.sql.shuffle.partitions=24" in command
    assert command[-3].replace("\\", "/") == "/opt/airflow/spark-jobs/example.py"
    assert command[-2:] == ["--input", "hdfs:///silver"]
