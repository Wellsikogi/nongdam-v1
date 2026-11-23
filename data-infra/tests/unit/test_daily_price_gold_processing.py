import json

import pytest

from dags.daily_price_gold_processing import (
    daily_price_gold_paths,
    daily_price_gold_processing,
    spark_submit_command,
    validate_price_silver_manifest,
)


def test_daily_paths_use_target_year_weights_and_date_partitions():
    paths = daily_price_gold_paths("2026-09-09", root="/nongdam/dev")

    assert paths["target_year"] == 2026
    assert paths["silver_path"].endswith("/price_observations/date=2026-09-09")
    assert paths["retail_weight_hdfs"].endswith(
        "/retail/price_weights_target_year=2026.csv"
    )
    assert paths["wholesale_weight_hdfs"].endswith(
        "/wholesale/price_weights_target_year=2026.csv"
    )
    assert paths["gold_path"].endswith("/gold/price_daily/date=2026-09-09")


def test_daily_silver_manifest_must_be_gold_ready_and_same_date():
    content = json.dumps(
        {
            "status": "PASS_WITH_WARNINGS",
            "processing_date": "2026-09-09",
            "gold_ready": True,
            "output_row_count": 10,
        }
    ).encode()

    assert validate_price_silver_manifest(content, "2026-09-09")["gold_ready"]

    with pytest.raises(RuntimeError, match="날짜"):
        validate_price_silver_manifest(content, "2026-09-08")


def test_daily_price_gold_spark_command_uses_three_core_default(monkeypatch):
    monkeypatch.delenv("SPARK_CORES_MAX", raising=False)

    command = spark_submit_command(
        "build_price_daily_gold.py", ["--input-format", "parquet"]
    )

    assert "spark.cores.max=3" in command
    assert command[-3:] == [
        "/opt/airflow/spark-jobs/build_price_daily_gold.py",
        "--input-format",
        "parquet",
    ]


def test_price_gold_is_triggered_after_silver_instead_of_by_clock():
    assert daily_price_gold_processing().schedule is None
