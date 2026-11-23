import importlib.util
import sys
from datetime import date
from pathlib import Path

import pytest
from pyspark.sql import SparkSession

MODULE_PATH = (
    Path(__file__).resolve().parents[2]
    / "spark-jobs"
    / "build_price_monthly_weights.py"
)
SPEC = importlib.util.spec_from_file_location("price_monthly_weights", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_validate_reference_window():
    assert MODULE.validate_reference_window("2023-08-01", "2026-07-31") == (
        date(2023, 8, 1),
        date(2026, 7, 31),
    )


def test_validate_production_reference_window():
    start, end = MODULE.validate_reference_window("2023-08-01", "2024-12-31")
    MODULE.validate_production_reference_window(start, end, 2025)


def test_expected_reference_months_spans_year_boundary():
    start, end = MODULE.validate_reference_window("2024-11-01", "2025-02-28")

    assert MODULE.expected_reference_months(start, end) == [
        "2024-11",
        "2024-12",
        "2025-01",
        "2025-02",
    ]


@pytest.mark.parametrize(
    ("start", "end", "target_year"),
    [
        ("2023-08-01", "2025-01-01", 2025),
        ("2021-01-01", "2024-12-31", 2025),
    ],
)
def test_validate_production_reference_window_rejects_leakage_or_long_window(
    start, end, target_year
):
    parsed_start, parsed_end = MODULE.validate_reference_window(start, end)
    with pytest.raises(ValueError):
        MODULE.validate_production_reference_window(
            parsed_start,
            parsed_end,
            target_year,
        )


@pytest.mark.parametrize(
    ("start", "end"),
    [("2026-08-01", "2026-07-31"), ("20260801", "2026-08-31")],
)
def test_validate_reference_window_rejects_invalid_range(start, end):
    with pytest.raises(ValueError):
        MODULE.validate_reference_window(start, end)


def test_weight_output_contract_keeps_reference_and_coverage_fields():
    assert "target_year" in MODULE.RETAIL_FIELDS
    assert "target_year" in MODULE.WHOLESALE_FIELDS
    assert "basket_variety_weight" in MODULE.RETAIL_FIELDS
    assert "national_variety_weight" in MODULE.RETAIL_FIELDS
    assert "mapped_variety_coverage" in MODULE.RETAIL_FIELDS
    assert "basket_market_variety_weight" in MODULE.WHOLESALE_FIELDS
    assert "national_market_variety_weight" in MODULE.WHOLESALE_FIELDS
    assert "mapped_market_variety_coverage" in MODULE.WHOLESALE_FIELDS
    assert "reference_start" in MODULE.RETAIL_FIELDS
    assert "weight_version" in MODULE.WHOLESALE_FIELDS
    assert MODULE.WEIGHT_VERSION == "mvp_price_weight_v2"


def test_grouped_exact_variety_expands_each_auction_small_code():
    rows = [
        {
            "source": "wholesale",
            "item_code": "GARLIC",
            "canonical_variety_code": "GARLIC_DAESEO",
            "mapping_mode": "grouped_exact_variety",
            "auction_lclsf_cd": "12",
            "auction_mclsf_cd": "10",
            "auction_sclsf_cd": "22;32;42",
        },
        {
            "source": "wholesale",
            "item_code": "POTATO",
            "canonical_variety_code": "POTATO_SUMI_FIELD",
            "mapping_mode": "price_only_pending_weight",
            "auction_lclsf_cd": "05",
            "auction_mclsf_cd": "01",
            "auction_sclsf_cd": "01",
        },
    ]

    expanded = MODULE.expand_mapping_rows(
        rows,
        "wholesale",
        {"exact_variety", "grouped_exact_variety"},
    )

    assert [row["auction_sclsf_cd"] for row in expanded] == ["22", "32", "42"]
    assert {row["canonical_variety_code"] for row in expanded} == {"GARLIC_DAESEO"}


def test_pending_weight_crosswalk_is_not_used_as_exact_weight_mapping():
    rows = [
        {
            "source": "retail",
            "mapping_mode": "price_only_pending_weight",
            "auction_sclsf_cd": "01",
        }
    ]

    assert (
        MODULE.expand_mapping_rows(
            rows,
            "retail",
            {"exact_variety", "grouped_exact_variety"},
        )
        == []
    )


def test_representative_variety_is_weightable_without_exact_crosswalk():
    references = {
        "items": [{"item_code": "POTATO"}],
        "varieties": [
            {
                "item_code": "POTATO",
                "source": "retail",
                "mapping_mode": "representative_variety",
            },
            {
                "item_code": "POTATO",
                "source": "wholesale",
                "mapping_mode": "representative_variety",
            },
        ],
    }

    result = MODULE.summarize_weightability(references)

    assert result["unweightable_item_sources"] == []
    assert result["pending_weight_item_sources"] == []


def test_parse_args_preserves_hdfs_input_uri(monkeypatch):
    uri = "hdfs://namenode:9000/nongdam/dev/silver/auction_trades/date=2026-09-04"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "build_price_monthly_weights.py",
            "--input",
            uri,
            "--reference-start",
            "2026-01-01",
            "--reference-end",
            "2026-12-31",
            "--target-year",
            "2027",
        ],
    )

    assert MODULE.parse_args().input == uri


def test_parse_args_supports_strict_reference_window(monkeypatch):
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "build_price_monthly_weights.py",
            "--reference-start",
            "2026-01-01",
            "--reference-end",
            "2026-12-31",
            "--target-year",
            "2027",
            "--require-complete-reference-window",
        ],
    )

    assert MODULE.parse_args().require_complete_reference_window is True


def test_load_enriched_silver_restores_nested_partition_columns(tmp_path):
    spark = (
        SparkSession.builder.master("local[1]")
        .appName("test-load-enriched-silver-partitions")
        .getOrCreate()
    )
    try:
        source = tmp_path / "auction_silver" / "year=2022" / "month=01" / "backfill"
        spark.createDataFrame(
            [(date(2022, 1, 3), "CABBAGE", 10.0)],
            "settlement_date date, item_code string, quantity double",
        ).write.partitionBy("settlement_date", "item_code").parquet(str(source))

        row = MODULE.load_enriched_silver(spark, source).first()

        assert row.settlement_date == date(2022, 1, 3)
        assert row.item_code == "CABBAGE"
    finally:
        spark.stop()


def test_weightability_reports_pending_source_without_fabricating_weight():
    references = {
        "items": [{"item_code": "CABBAGE"}, {"item_code": "POTATO"}],
        "varieties": [
            {
                "item_code": "CABBAGE",
                "source": "retail",
                "mapping_mode": "exact_variety",
            },
            {
                "item_code": "CABBAGE",
                "source": "wholesale",
                "mapping_mode": "exact_variety",
            },
            {
                "item_code": "POTATO",
                "source": "retail",
                "mapping_mode": "price_only_pending_weight",
            },
            {
                "item_code": "POTATO",
                "source": "wholesale",
                "mapping_mode": "price_only_pending_weight",
            },
        ],
    }

    result = MODULE.summarize_weightability(references)

    assert result["unweightable_item_sources"] == [
        ("POTATO", "retail"),
        ("POTATO", "wholesale"),
    ]
    assert result["pending_weight_item_sources"] == [
        ("POTATO", "retail"),
        ("POTATO", "wholesale"),
    ]
