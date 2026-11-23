import pytest

from dags.price_backfill_monthly_silver_processing import (
    month_paths,
    resolve_run_month,
    spark_submit_command,
    validate_bronze_manifest,
    validate_month,
)


def test_month_paths_keep_price_backfill_layers_separate():
    paths = month_paths("2023-08", root="/nongdam/dev")

    assert paths["bronze_path"] == (
        "/nongdam/dev/bronze/prices/year=2023/month=08/backfill"
    )
    assert paths["silver_path"] == (
        "/nongdam/dev/silver/price_observations/year=2023/month=08/backfill"
    )


def test_resolve_run_month_prefers_coordinator_conf():
    assert (
        resolve_run_month({"run_month": "2023-08"}, {"run_month": "2024-09"})
        == "2024-09"
    )


@pytest.mark.parametrize("value", ["", "2023-8", "2023-13", "202308"])
def test_validate_month_rejects_invalid_values(value):
    with pytest.raises(ValueError):
        validate_month(value)


def test_validate_bronze_manifest_accepts_one_prices_file():
    root = "/nongdam/dev/bronze/prices/year=2023/month=08/backfill"
    manifest = {
        "destination": root,
        "file_count": 1,
        "total_bytes": 100,
        "files": [{"hdfs_path": f"{root}/prices.json"}],
    }

    assert validate_bronze_manifest(manifest, root) == {
        "bronze_file_count": 1,
        "bronze_total_bytes": 100,
    }


def test_validate_bronze_manifest_accepts_copied_dev_to_prod_path():
    legacy = "/nongdam/dev/bronze/prices/year=2025/month=11/backfill"
    current = "/nongdam/prod/bronze/prices/year=2025/month=11/backfill"
    manifest = {
        "destination": legacy,
        "file_count": 1,
        "total_bytes": 100,
        "files": [{"hdfs_path": f"{legacy}/prices.json"}],
    }

    assert validate_bronze_manifest(manifest, current) == {
        "bronze_file_count": 1,
        "bronze_total_bytes": 100,
    }


def test_validate_bronze_manifest_rejects_other_month_after_migration():
    legacy = "/nongdam/dev/bronze/prices/year=2025/month=10/backfill"
    current = "/nongdam/prod/bronze/prices/year=2025/month=11/backfill"
    manifest = {
        "destination": legacy,
        "file_count": 1,
        "total_bytes": 100,
        "files": [{"hdfs_path": f"{legacy}/prices.json"}],
    }

    with pytest.raises(RuntimeError, match="목적지"):
        validate_bronze_manifest(manifest, current)


def test_validate_bronze_manifest_rejects_unexpected_file():
    root = "/nongdam/dev/bronze/prices/year=2023/month=08/backfill"
    manifest = {
        "destination": root,
        "file_count": 1,
        "total_bytes": 100,
        "files": [{"hdfs_path": f"{root}/wrong.json"}],
    }

    with pytest.raises(RuntimeError, match="prices.json 한 개"):
        validate_bronze_manifest(manifest, root)


def test_spark_submit_command_uses_three_core_default(monkeypatch):
    monkeypatch.delenv("SPARK_CORES_MAX", raising=False)

    command = spark_submit_command("example.py", ["--input", "hdfs:///bronze"])

    assert "spark.cores.max=3" in command
    assert command[-3:] == [
        "/opt/airflow/spark-jobs/example.py",
        "--input",
        "hdfs:///bronze",
    ]
