import pytest

from dags.auction_backfill_monthly_silver_processing import (
    month_paths,
    resolve_run_month,
    restore_month_paths,
    spark_submit_command,
    validate_bronze_manifest,
    validate_month,
)


def test_month_paths_keep_backfill_layers_separate():
    paths = month_paths("2023-08", root="/nongdam/dev")

    assert paths["bronze_path"] == (
        "/nongdam/dev/bronze/auction/year=2023/month=08/backfill/format=collection_v1"
    )
    assert paths["base_silver_path"] == (
        "/nongdam/dev/silver/auction_base/year=2023/month=08/backfill"
    )
    assert paths["final_silver_path"] == (
        "/nongdam/dev/silver/auction_trades/year=2023/month=08/backfill"
    )
    assert paths["item_master_path"] == (
        "/nongdam/dev/reference/config/operational_item_scope.csv"
    )
    assert paths["region_master_path"] == (
        "/nongdam/dev/reference/config/region_master.csv"
    )
    assert paths["gold_path"] == (
        "/nongdam/dev/gold/regional_shipment_monthly/year=2023/month=08/backfill"
    )


def test_resolve_run_month_prefers_coordinator_conf():
    assert (
        resolve_run_month({"run_month": "2023-08"}, {"run_month": "2024-09"})
        == "2024-09"
    )


def test_resolve_run_month_accepts_manual_param():
    assert resolve_run_month({"run_month": "2023-08"}) == "2023-08"


def test_restore_month_paths_keeps_completion_values_and_restores_gold_paths():
    restored = restore_month_paths(
        {
            "run_month": "2023-08",
            "bronze_file_count": 1188,
            "final_silver_path": "/custom/silver",
        },
        root="/nongdam/dev",
    )

    assert restored["gold_report_path"].endswith(
        "/gold/regional_shipment_monthly/year=2023/month=08/validation.json"
    )
    assert restored["item_master_path"] == (
        "/nongdam/dev/reference/config/operational_item_scope.csv"
    )
    assert restored["bronze_file_count"] == 1188
    assert restored["final_silver_path"] == "/custom/silver"


@pytest.mark.parametrize("value", ["", "2023-8", "2023-13", "202308"])
def test_validate_month_rejects_invalid_values(value):
    with pytest.raises(ValueError):
        validate_month(value)


def test_validate_bronze_manifest_accepts_distinct_market_bundles():
    root = "/nongdam/dev/bronze/auction/year=2023/month=08/backfill"
    manifest = {
        "destination": root,
        "file_count": 2,
        "total_bytes": 123,
        "files": [
            {"hdfs_path": f"{root}/market=110001/item=APPLE.json"},
            {"hdfs_path": f"{root}/market=210001/item=APPLE.json"},
        ],
    }

    assert validate_bronze_manifest(manifest, root, 2, 1) == {
        "bronze_file_count": 2,
        "bronze_total_bytes": 123,
    }


def test_validate_bronze_manifest_accepts_copied_dev_to_prod_path():
    legacy = "/nongdam/dev/bronze/auction/year=2025/month=11/backfill"
    current = "/nongdam/prod/bronze/auction/year=2025/month=11/backfill"
    manifest = {
        "destination": legacy,
        "file_count": 1,
        "total_bytes": 123,
        "files": [{"hdfs_path": f"{legacy}/market=110001/item=APPLE.json"}],
    }

    assert validate_bronze_manifest(manifest, current, 1, 1) == {
        "bronze_file_count": 1,
        "bronze_total_bytes": 123,
    }


def test_validate_bronze_manifest_allows_inactive_historical_collection():
    root = "/nongdam/dev/bronze/auction/year=2023/month=08/backfill"
    files = [
        {"hdfs_path": f"{root}/market={market}/item={item}.json"}
        for market in ("110001", "210001")
        for item in ("APPLE", "SESAME")
    ]
    manifest = {
        "destination": root,
        "file_count": len(files),
        "total_bytes": 456,
        "files": files,
    }

    assert validate_bronze_manifest(
        manifest,
        root,
        expected_market_count=2,
        expected_collection_codes={"APPLE"},
    ) == {
        "bronze_file_count": 4,
        "bronze_total_bytes": 456,
    }


def test_validate_bronze_manifest_rejects_missing_active_collection():
    root = "/nongdam/dev/bronze/auction/year=2023/month=08/backfill"
    manifest = {
        "destination": root,
        "file_count": 1,
        "files": [
            {"hdfs_path": f"{root}/market=110001/item=APPLE.json"},
        ],
    }

    with pytest.raises(RuntimeError, match="활성 수집분류가 누락"):
        validate_bronze_manifest(
            manifest,
            root,
            expected_market_count=1,
            expected_collection_codes={"APPLE", "PEAR"},
        )


def test_validate_bronze_manifest_rejects_duplicate_market_bundle():
    root = "/nongdam/dev/bronze/auction/year=2023/month=08/backfill"
    manifest = {
        "destination": root,
        "file_count": 2,
        "files": [
            {"hdfs_path": f"{root}/market=110001/item=APPLE.json"},
            {"hdfs_path": f"{root}/market=110001/item=APPLE.json"},
        ],
    }

    with pytest.raises(RuntimeError, match="중복되거나"):
        validate_bronze_manifest(manifest, root, 2, 1)


def test_spark_submit_command_uses_monthly_shuffle_setting(monkeypatch):
    monkeypatch.setenv(
        "AUCTION_BACKFILL_SHUFFLE_CONF", "spark.sql.shuffle.partitions=24"
    )

    command = spark_submit_command("example.py", ["--input", "hdfs:///bronze"])

    assert "spark.sql.shuffle.partitions=24" in command
    assert command[-3:] == [
        "/opt/airflow/spark-jobs/example.py",
        "--input",
        "hdfs:///bronze",
    ]
