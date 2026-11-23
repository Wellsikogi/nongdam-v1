import importlib.util
import sys
from datetime import date
from pathlib import Path

import pytest
from pyspark.sql import SparkSession

MODULE_PATH = (
    Path(__file__).resolve().parents[2] / "spark-jobs" / "build_price_daily_gold.py"
)
SPEC = importlib.util.spec_from_file_location("price_daily_gold", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_validate_date_range():
    assert MODULE.validate_date_range("2025-04-01", "2025-04-30") == (
        date(2025, 4, 1),
        date(2025, 4, 30),
    )


@pytest.mark.parametrize(
    ("start", "end"),
    [("2025-05-01", "2025-04-30"), ("20250401", "2025-04-30")],
)
def test_validate_date_range_rejects_invalid_values(start, end):
    with pytest.raises(ValueError):
        MODULE.validate_date_range(start, end)


def test_resolve_weight_paths_excludes_backup_csv(tmp_path):
    production = tmp_path / "weights"
    production.mkdir()
    expected = production / "price_weights_target_year=2025.csv"
    expected.touch()
    (production / "price_weights_target_year=2025_before_fix.csv").touch()
    (production / "notes.csv").touch()

    assert MODULE.resolve_weight_paths(production) == [str(expected)]


def test_gold_output_contract_has_ai_prices_and_quality_fields():
    assert "retail_price_mean" in MODULE.OUTPUT_FIELDS
    assert "wholesale_price_mean" in MODULE.OUTPUT_FIELDS
    assert "retail_price_status" in MODULE.OUTPUT_FIELDS
    assert "price_weight_mode" in MODULE.OUTPUT_FIELDS
    assert "retail_mapped_variety_coverage" in MODULE.OUTPUT_FIELDS
    assert "wholesale_national_mapping_coverage" in MODULE.OUTPUT_FIELDS
    assert "weight_history_status" in MODULE.OUTPUT_FIELDS
    assert MODULE.PRICE_GOLD_VERSION == "mvp_price_daily_v5"
    assert MODULE.PRICE_WEIGHT_VERSION == "mvp_price_weight_v2"


def test_report_contract_versions_are_explicit():
    assert MODULE.CONTRACT_VERSION == "v0.2"
    assert MODULE.ITEM_MAPPING_VERSION == "mvp_item_v1"
    assert MODULE.PRICE_VARIETY_MAPPING_VERSION == "mvp_price_variety_v4"
    assert MODULE.WHOLESALE_MARKET_MAPPING_VERSION == "mvp_wholesale_market_v1"


def test_load_active_items_excludes_inactive_rows(tmp_path):
    item_master = tmp_path / "items.csv"
    item_master.write_text(
        "item_code,is_active\nACTIVE,true\nINACTIVE,false\n",
        encoding="utf-8",
    )
    spark = (
        SparkSession.builder.master("local[1]")
        .appName("test-price-gold-active-items")
        .getOrCreate()
    )
    try:
        assert [
            row.item_code
            for row in MODULE.load_active_items(spark, item_master).collect()
        ] == ["ACTIVE"]
    finally:
        spark.stop()


def test_load_local_csvs_on_driver_combines_files(tmp_path):
    first = tmp_path / "first.csv"
    second = tmp_path / "second.csv"
    first.write_text("item_code,value\nA,1\n", encoding="utf-8")
    second.write_text("item_code,value\nB,2\n", encoding="utf-8")
    spark = (
        SparkSession.builder.master("local[1]")
        .appName("test-price-gold-driver-csv")
        .getOrCreate()
    )
    try:
        rows = MODULE.load_local_csvs_on_driver(
            spark, [str(first), str(second)]
        ).orderBy("item_code")

        assert [(row.item_code, row.value) for row in rows.collect()] == [
            ("A", "1"),
            ("B", "2"),
        ]
    finally:
        spark.stop()


def test_load_silver_restores_price_type_from_partition_path(tmp_path):
    spark = (
        SparkSession.builder.master("local[1]")
        .appName("test-price-gold-partition-column")
        .getOrCreate()
    )
    try:
        source = spark.createDataFrame(
            [(date(2025, 4, 1), "CABBAGE", 100.0)],
            "date date, item_code string, price_won_per_kg double",
        )
        source.write.mode("overwrite").parquet(
            str(tmp_path / "price_type=retail" / "backfill")
        )

        rows = MODULE.load_silver(
            spark,
            str(tmp_path),
            date(2025, 4, 1),
            date(2025, 4, 1),
            input_format="parquet",
        ).collect()

        assert len(rows) == 1
        assert rows[0].price_type == "retail"
    finally:
        spark.stop()


def test_retail_average_uses_four_valid_cities_and_excludes_low_weight_city():
    spark = (
        SparkSession.builder.master("local[1]")
        .appName("test-price-gold-retail-contract")
        .getOrCreate()
    )
    try:
        silver_rows = []
        for city_code in ("1101", "2100", "2200", "2401"):
            for variety_code in ("V1", "V2"):
                silver_rows.append(
                    {
                        "date": date(2025, 4, 1),
                        "price_type": "retail",
                        "item_code": "CABBAGE",
                        "city_code": city_code,
                        "canonical_variety_code": variety_code,
                        "silver_eligibility_status": "ELIGIBLE",
                        "quality_flag": "OK",
                        "price_won_per_kg": 100.0,
                    }
                )
        silver_rows.append(
            {
                "date": date(2025, 4, 1),
                "price_type": "retail",
                "item_code": "CABBAGE",
                "city_code": "2501",
                "canonical_variety_code": "V2",
                "silver_eligibility_status": "ELIGIBLE",
                "quality_flag": "OK",
                "price_won_per_kg": 1000.0,
            }
        )
        weights = spark.createDataFrame(
            [
                (2025, 4, "CABBAGE", "V1", 0.8),
                (2025, 4, "CABBAGE", "V2", 0.2),
            ],
            (
                "weight_year int, weight_month int, item_code string, "
                "canonical_variety_code string, "
                "retail_basket_variety_weight double"
            ),
        )

        result = MODULE.build_retail_daily(
            spark.createDataFrame(silver_rows), weights, 0.7
        ).first()

        assert result.retail_observed_city_count == 5
        assert result.retail_valid_city_count == 4
        assert result.retail_low_weight_city_count == 1
        assert result.retail_candidate_price == pytest.approx(100.0)
        assert result.retail_available_weight_min == pytest.approx(1.0)
    finally:
        spark.stop()


def test_validate_weights_required_from():
    assert MODULE.validate_weights_required_from("2024-08-01") == date(2024, 8, 1)


def test_retail_equal_weight_fallback_averages_varieties_then_cities():
    spark = (
        SparkSession.builder.master("local[1]")
        .appName("test-price-gold-retail-fallback")
        .getOrCreate()
    )
    try:
        rows = []
        city_prices = {
            "1101": (100.0, 300.0),
            "2100": (200.0, 400.0),
            "2200": (300.0, 500.0),
            "2401": (400.0, 600.0),
        }
        for city_code, prices in city_prices.items():
            for variety_code, price in zip(("V1", "V2"), prices, strict=True):
                rows.append(
                    {
                        "date": date(2023, 8, 1),
                        "price_type": "retail",
                        "item_code": "CABBAGE",
                        "city_code": city_code,
                        "canonical_variety_code": variety_code,
                        "silver_eligibility_status": "ELIGIBLE",
                        "quality_flag": "OK",
                        "price_won_per_kg": price,
                    }
                )

        result = MODULE.build_retail_equal_weight_fallback(
            spark.createDataFrame(rows)
        ).first()

        assert result.retail_fallback_valid_city_count == 4
        assert result.retail_fallback_candidate_price == pytest.approx(350.0)
    finally:
        spark.stop()


def test_wholesale_equal_weight_fallback_averages_varieties_then_markets():
    spark = (
        SparkSession.builder.master("local[1]")
        .appName("test-price-gold-wholesale-fallback")
        .getOrCreate()
    )
    try:
        rows = []
        market_prices = {
            "1101": (100.0, 300.0),
            "2100": (200.0, 400.0),
            "2200": (300.0, 500.0),
            "2401": (400.0, 600.0),
        }
        for market_code, prices in market_prices.items():
            for variety_code, price in zip(("V1", "V2"), prices, strict=True):
                rows.append(
                    {
                        "date": date(2023, 8, 1),
                        "price_type": "wholesale",
                        "item_code": "CABBAGE",
                        "market_code": market_code,
                        "canonical_variety_code": variety_code,
                        "silver_eligibility_status": "ELIGIBLE",
                        "quality_flag": "OK",
                        "price_won_per_kg": price,
                    }
                )

        result = MODULE.build_wholesale_equal_weight_fallback(
            spark.createDataFrame(rows)
        ).first()

        assert result.wholesale_fallback_valid_market_count == 4
        assert result.wholesale_fallback_candidate_price == pytest.approx(350.0)
    finally:
        spark.stop()


def test_validate_weights_required_from_rejects_invalid_value():
    with pytest.raises(ValueError):
        MODULE.validate_weights_required_from("20240801")


def test_weight_paths_are_required(monkeypatch):
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "build_price_daily_gold.py",
            "--start-date",
            "2025-04-01",
            "--end-date",
            "2025-04-30",
            "--weight-mode",
            "PRIOR_YEARS_PRODUCTION",
            "--weights-required-from",
            "2024-08-01",
        ],
    )
    with pytest.raises(SystemExit):
        MODULE.parse_args()


def test_hdfs_input_uri_is_preserved(monkeypatch):
    input_uri = "hdfs://namenode:9000/nongdam/dev/silver/prices"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "build_price_daily_gold.py",
            "--input",
            input_uri,
            "--retail-weights",
            "retail.csv",
            "--wholesale-weights",
            "wholesale.csv",
            "--start-date",
            "2025-04-01",
            "--end-date",
            "2025-04-30",
            "--weight-mode",
            "PRIOR_YEARS_PRODUCTION",
            "--weights-required-from",
            "2024-08-01",
        ],
    )

    assert MODULE.parse_args().input == input_uri


def test_load_silver_supports_operational_parquet(tmp_path):
    spark = (
        SparkSession.builder.master("local[1]")
        .appName("test-price-gold-parquet-input")
        .getOrCreate()
    )
    try:
        source = tmp_path / "price_silver"
        spark.createDataFrame(
            [(date(2025, 8, 1), "retail", "CABBAGE", 1000.0)],
            "date date, price_type string, item_code string, price_won_per_kg double",
        ).write.parquet(str(source))

        rows = MODULE.load_silver(
            spark,
            source,
            date(2025, 8, 1),
            date(2025, 8, 1),
            input_format="parquet",
        ).collect()

        assert len(rows) == 1
        assert rows[0].date == date(2025, 8, 1)
    finally:
        spark.stop()


def test_seasonal_item_codes_are_explicit_cli_policy(monkeypatch):
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "build_price_daily_gold.py",
            "--retail-weights",
            "retail.csv",
            "--wholesale-weights",
            "wholesale.csv",
            "--start-date",
            "2023-08-01",
            "--end-date",
            "2026-07-31",
            "--weight-mode",
            "PRIOR_YEARS_PRODUCTION",
            "--weights-required-from",
            "2023-08-01",
            "--seasonal-item-codes",
            "STRAWBERRY",
        ],
    )

    assert MODULE.parse_args().seasonal_item_codes == ["STRAWBERRY"]
