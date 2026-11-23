import pytest
from pyspark.sql import SparkSession

from mvp_pipeline.auction_quantity import normalize_enriched_quantity


@pytest.fixture(scope="module")
def spark():
    session = (
        SparkSession.builder.master("local[1]")
        .appName("test-auction-quantity")
        .getOrCreate()
    )
    yield session
    session.stop()


def make_row(
    spark,
    *,
    trade_quantity,
    unit_total_quantity,
    quantity_quality_flag="QUANTITY_FORMULA_MISMATCH",
):
    columns = [
        "unit_quantity",
        "trade_quantity",
        "unit_total_quantity",
        "unit_conversion_factor_to_kg",
        "quantity_quality_flag",
        "variety_eligibility_status",
        "variety_is_eligible",
        "origin_mapping_status",
    ]
    return spark.createDataFrame(
        [
            (
                0.5,
                trade_quantity,
                unit_total_quantity,
                1.0,
                quantity_quality_flag,
                "ELIGIBLE",
                True,
                "MAPPED",
            )
        ],
        columns,
    )


def test_legacy_formula_mismatch_recovers_reported_total(spark):
    row = normalize_enriched_quantity(
        make_row(spark, trade_quantity=190.0, unit_total_quantity=76.0)
    ).first()

    assert row.quantity_is_usable is True
    assert row.quantity_recovered is True
    assert row.quantity_value_source == "REPORTED_UNIT_TOTAL"
    assert float(row.shipment_quantity_kg) == pytest.approx(76.0)
    assert row.shipment_eligibility_status == "ELIGIBLE"
    assert row.shipment_eligible is True


def test_negative_correction_with_same_sign_is_recovered(spark):
    row = normalize_enriched_quantity(
        make_row(spark, trade_quantity=-190.0, unit_total_quantity=-76.0)
    ).first()

    assert row.quantity_is_usable is True
    assert float(row.shipment_quantity_kg) == pytest.approx(-76.0)


def test_sign_mismatch_remains_unusable(spark):
    row = normalize_enriched_quantity(
        make_row(spark, trade_quantity=190.0, unit_total_quantity=-76.0)
    ).first()

    assert row.quantity_is_usable is False
    assert row.quantity_recovered is False
    assert row.shipment_quantity_kg is None
    assert row.shipment_eligibility_status == "EXCLUDED_QUANTITY_QUALITY"
