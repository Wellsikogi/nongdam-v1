import importlib.util
from pathlib import Path

import pytest
from pyspark.sql import SparkSession

MODULE_PATH = (
    Path(__file__).resolve().parents[2]
    / "spark-jobs"
    / "build_regional_shipment_monthly_gold.py"
)
SPEC = importlib.util.spec_from_file_location(
    "build_regional_shipment_monthly_gold", MODULE_PATH
)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


@pytest.fixture(scope="module")
def spark():
    session = (
        SparkSession.builder.master("local[1]")
        .appName("test-regional-shipment-monthly-gold")
        .getOrCreate()
    )
    yield session
    session.stop()


def make_enriched(spark, rows):
    columns = [
        "settlement_date",
        "item_code",
        "region_code",
        "shipment_eligible",
        "shipment_quantity_kg",
        "eligible_shipment_quantity_kg",
        "shipment_eligibility_status",
        "variety_is_eligible",
        "quantity_quality_flag",
        "origin_mapping_version",
        "variety_eligibility_version",
    ]
    dataframe = spark.createDataFrame(rows, columns).withColumn(
        "settlement_date", MODULE.F.to_date("settlement_date")
    )
    return (
        dataframe.withColumn("variety_eligibility_status", MODULE.F.lit("ELIGIBLE"))
        .withColumn(
            "origin_mapping_status",
            MODULE.F.when(
                MODULE.F.col("shipment_eligibility_status")
                == MODULE.F.lit("EXCLUDED_UNMAPPED_ORIGIN"),
                MODULE.F.lit("NO_CODE_MATCH"),
            ).otherwise(MODULE.F.lit("MAPPED")),
        )
        .withColumn("unit_quantity", MODULE.F.lit(1.0))
        .withColumn("trade_quantity", MODULE.F.col("shipment_quantity_kg"))
        .withColumn("unit_total_quantity", MODULE.F.col("shipment_quantity_kg"))
        .withColumn("unit_conversion_factor_to_kg", MODULE.F.lit(1.0))
        .withColumn(
            "quantity_is_usable",
            MODULE.F.col("quantity_quality_flag") == MODULE.F.lit("OK"),
        )
        .withColumn("quantity_recovered", MODULE.F.lit(False))
    )


def test_mapping_coverage_uses_absolute_correction_volume(spark):
    enriched = make_enriched(
        spark,
        [
            (
                "2023-10-01",
                "PEAR",
                1,
                True,
                100.0,
                100.0,
                "ELIGIBLE",
                True,
                "OK",
                "origin-v1",
                "variety-v1",
            ),
            (
                "2023-10-02",
                "PEAR",
                None,
                False,
                -10.0,
                None,
                "EXCLUDED_UNMAPPED_ORIGIN",
                True,
                "OK",
                "origin-v1",
                "variety-v1",
            ),
        ],
    )
    months = enriched.select(
        MODULE.F.trunc("settlement_date", "month").alias("shipment_month")
    ).distinct()
    items = spark.createDataFrame([("PEAR",)], ["item_code"])

    row = MODULE.build_item_month_quality(
        enriched, months, items, source_complete=True
    ).first()

    assert row.unmapped_origin_qty_kg == pytest.approx(10.0)
    assert row.shipment_mapping_coverage == pytest.approx(100.0 / 110.0)
    assert 0 <= row.shipment_mapping_coverage <= 1


def test_negative_regional_net_is_null_and_marks_item_month_incomplete(spark):
    enriched = make_enriched(
        spark,
        [
            (
                "2024-02-01",
                "CARROT",
                1,
                True,
                20.0,
                20.0,
                "ELIGIBLE",
                True,
                "OK",
                "origin-v1",
                "variety-v1",
            ),
            (
                "2024-02-02",
                "CARROT",
                2,
                True,
                -30.0,
                -30.0,
                "ELIGIBLE",
                True,
                "OK",
                "origin-v1",
                "variety-v1",
            ),
        ],
    )
    items = spark.createDataFrame([("CARROT", "carrot")], ["item_code", "item_name"])
    regions = spark.createDataFrame(
        [(1, "region-1"), (2, "region-2")], ["region_code", "region_name"]
    )

    rows = (
        MODULE.build_regional_shipment_gold(
            enriched,
            items,
            regions,
            source_complete=True,
            pipeline_processed_at="2026-09-16T12:00:00+09:00",
        )
        .orderBy("region_code")
        .collect()
    )

    assert {row.shipment_data_status for row in rows} == {"INCOMPLETE_QUANTITY"}
    assert rows[0].mapped_shipment_qty_kg == pytest.approx(20.0)
    assert rows[1].mapped_shipment_qty_kg is None
    assert all(row.shipment_qty_kg is None for row in rows)


def test_high_coverage_unmapped_origin_keeps_mapped_values_with_warning(spark):
    enriched = make_enriched(
        spark,
        [
            (
                "2025-08-01",
                "APPLE",
                1,
                True,
                100.0,
                100.0,
                "ELIGIBLE",
                True,
                "OK",
                "origin-v1",
                "variety-v1",
            ),
            (
                "2025-08-02",
                "APPLE",
                None,
                False,
                0.5,
                None,
                "EXCLUDED_UNMAPPED_ORIGIN",
                True,
                "OK",
                "origin-v1",
                "variety-v1",
            ),
        ],
    )
    items = spark.createDataFrame([("APPLE", "apple")], ["item_code", "item_name"])
    regions = spark.createDataFrame(
        [(1, "region-1"), (2, "region-2")], ["region_code", "region_name"]
    )

    rows = (
        MODULE.build_regional_shipment_gold(
            enriched,
            items,
            regions,
            source_complete=True,
            pipeline_processed_at="2026-09-16T12:00:00+09:00",
        )
        .orderBy("region_code")
        .collect()
    )

    assert {row.shipment_data_status for row in rows} == {"USABLE_PARTIAL_MAPPING"}
    assert rows[0].shipment_qty_kg == pytest.approx(100.0)
    assert rows[0].shipment_share == pytest.approx(1.0)
    assert rows[1].shipment_qty_kg == pytest.approx(0.0)
    assert rows[1].shipment_share == pytest.approx(0.0)
    assert rows[0].shipment_mapping_coverage == pytest.approx(100.0 / 100.5)


def test_low_coverage_unmapped_origin_remains_incomplete(spark):
    enriched = make_enriched(
        spark,
        [
            (
                "2025-08-01",
                "APPLE",
                1,
                True,
                100.0,
                100.0,
                "ELIGIBLE",
                True,
                "OK",
                "origin-v1",
                "variety-v1",
            ),
            (
                "2025-08-02",
                "APPLE",
                None,
                False,
                2.0,
                None,
                "EXCLUDED_UNMAPPED_ORIGIN",
                True,
                "OK",
                "origin-v1",
                "variety-v1",
            ),
        ],
    )
    months = enriched.select(
        MODULE.F.trunc("settlement_date", "month").alias("shipment_month")
    ).distinct()
    items = spark.createDataFrame([("APPLE",)], ["item_code"])

    row = MODULE.build_item_month_quality(
        enriched, months, items, source_complete=True
    ).first()

    assert row.shipment_mapping_coverage == pytest.approx(100.0 / 102.0)
    assert row.shipment_data_status == "INCOMPLETE_UNMAPPED_ORIGIN"


def test_legacy_formula_mismatch_uses_reported_total_with_warning(spark):
    enriched = (
        make_enriched(
            spark,
            [
                (
                    "2023-08-01",
                    "SPINACH",
                    1,
                    False,
                    76.0,
                    76.0,
                    "EXCLUDED_QUANTITY_QUALITY",
                    True,
                    "QUANTITY_FORMULA_MISMATCH",
                    "origin-v1",
                    "variety-v1",
                ),
            ],
        )
        .withColumn("unit_quantity", MODULE.F.lit(0.5))
        .withColumn("trade_quantity", MODULE.F.lit(190.0))
    )
    items = spark.createDataFrame([("SPINACH", "spinach")], ["item_code", "item_name"])
    regions = spark.createDataFrame(
        [(1, "region-1"), (2, "region-2")], ["region_code", "region_name"]
    )

    rows = (
        MODULE.build_regional_shipment_gold(
            enriched,
            items,
            regions,
            source_complete=True,
            pipeline_processed_at="2026-09-16T12:00:00+09:00",
        )
        .orderBy("region_code")
        .collect()
    )

    assert {row.shipment_data_status for row in rows} == {"USABLE_REPORTED_TOTAL"}
    assert rows[0].shipment_qty_kg == pytest.approx(76.0)
    assert rows[0].recovered_quantity_row_count == 1
    assert rows[0].quantity_usable_coverage == pytest.approx(1.0)


def test_small_known_quantity_loss_is_usable_partial_quantity(spark):
    enriched = make_enriched(
        spark,
        [
            (
                "2025-08-01",
                "APPLE",
                1,
                True,
                100.0,
                100.0,
                "ELIGIBLE",
                True,
                "OK",
                "origin-v1",
                "variety-v1",
            ),
            (
                "2025-08-02",
                "APPLE",
                1,
                False,
                0.5,
                None,
                "EXCLUDED_QUANTITY_QUALITY",
                True,
                "INVALID_NUMERIC_VALUE",
                "origin-v1",
                "variety-v1",
            ),
        ],
    )
    items = spark.createDataFrame([("APPLE", "apple")], ["item_code", "item_name"])
    regions = spark.createDataFrame(
        [(1, "region-1"), (2, "region-2")], ["region_code", "region_name"]
    )

    rows = (
        MODULE.build_regional_shipment_gold(
            enriched,
            items,
            regions,
            source_complete=True,
            pipeline_processed_at="2026-09-16T12:00:00+09:00",
        )
        .orderBy("region_code")
        .collect()
    )

    assert {row.shipment_data_status for row in rows} == {"USABLE_PARTIAL_QUANTITY"}
    assert rows[0].quantity_usable_coverage == pytest.approx(100.0 / 100.5)
    assert rows[0].invalid_quantity_row_count == 1


def test_load_item_master_uses_only_active_operational_items(spark, tmp_path):
    item_master = tmp_path / "operational_item_scope.csv"
    item_master.write_text(
        "item_code,item_name,is_active\nCABBAGE,배추,true\nLEGACY,구품목,false\n",
        encoding="utf-8",
    )

    rows = MODULE.load_item_master(spark, str(item_master)).collect()

    assert [(row.item_code, row.item_name) for row in rows] == [("CABBAGE", "배추")]
