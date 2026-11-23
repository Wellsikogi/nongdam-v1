import importlib.util
from decimal import Decimal
from pathlib import Path

from pyspark.sql import SparkSession

MODULE_PATH = Path(__file__).resolve().parents[2] / "spark-jobs/build_price_silver.py"
SPEC = importlib.util.spec_from_file_location(
    "spark_build_price_silver_piece", MODULE_PATH
)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_kg_price_uses_mass_or_piece_weight_only_for_target_items():
    spark = (
        SparkSession.builder.master("local[1]")
        .appName("piece-price-test")
        .getOrCreate()
    )
    try:
        rows = [
            ("APPLE", "개", "10", "25000", "25000", Decimal("357.143")),
            ("BROCCOLI", "개", "1", "3000", "3000", Decimal("300")),
            ("CABBAGE", "kg(그물망 3포기)", "10", "20000", "20000", None),
            ("CABBAGE", "포기", "1", "5000", "5000", None),
            ("SOYBEAN", "kg", "1", "1000", "1234", None),
        ]
        schema = (
            "resolved_item_code string, unit string, unit_sz string, "
            "exmn_dd_prc string, exmn_dd_cnvs_prc string, grams_per_unit decimal(20,3)"
        )
        frame = spark.createDataFrame(rows, schema)
        results = {
            row["resolved_item_code"] + "/" + row["unit"]: row["_price_won_per_kg"]
            for row in MODULE.with_kg_price(frame).collect()
        }

        assert 6999 < float(results["APPLE/개"]) < 7001
        assert float(results["BROCCOLI/개"]) == 10000
        assert float(results["CABBAGE/kg(그물망 3포기)"]) == 2000
        assert results["CABBAGE/포기"] is None
        assert float(results["SOYBEAN/kg"]) == 1234
    finally:
        spark.stop()
