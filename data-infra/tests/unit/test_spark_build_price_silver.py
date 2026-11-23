import importlib.util
import json
from pathlib import Path

from pyspark.sql import SparkSession
from pyspark.sql.types import ArrayType, StringType, StructField, StructType

MODULE_PATH = (
    Path(__file__).resolve().parents[2] / "spark-jobs" / "build_price_silver.py"
)
SPEC = importlib.util.spec_from_file_location("spark_build_price_silver", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class SchemaDocument:
    def __init__(self, field):
        self.schema = StructType([field])


def test_struct_array_detection_accepts_rows_and_rejects_empty_array_inference():
    row_schema = StructType([StructField("item_cd", StringType(), True)])
    populated = SchemaDocument(StructField("retail_rows", ArrayType(row_schema), True))
    empty_inferred = SchemaDocument(
        StructField("wholesale_rows", ArrayType(StringType()), True)
    )

    assert MODULE.is_struct_array(populated, "retail_rows") is True
    assert MODULE.is_struct_array(empty_inferred, "wholesale_rows") is False
    assert MODULE.is_struct_array(populated, "missing_rows") is False


def test_load_raw_prices_keeps_populated_source_when_other_source_is_empty(tmp_path):
    source = tmp_path / "prices.json"
    source.write_text(
        json.dumps(
            {
                "retail_rows": [
                    {
                        "exmn_ymd": "20260919",
                        "item_cd": "211",
                        "vrty_cd": "02",
                    }
                ],
                "wholesale_rows": [],
            }
        ),
        encoding="utf-8",
    )
    spark = (
        SparkSession.builder.master("local[1]")
        .appName("test-price-empty-source")
        .getOrCreate()
    )
    try:
        rows = MODULE.load_raw_prices(spark, str(source)).collect()
    finally:
        spark.stop()

    assert len(rows) == 1
    assert rows[0]["price_type"] == "retail"
    assert rows[0]["item_cd"] == "211"


def test_known_pending_crosswalk_does_not_block_other_gold_rows():
    result = MODULE.resolve_gold_readiness(
        {
            "duplicate_source_hash_count": 0,
            "missing_required_key_count": 0,
            "empty_output": 0,
        },
        unreviewed_variety_row_count=0,
        ambiguous_item_row_count=0,
        unmapped_wholesale_market_row_count=0,
        pending_weight_crosswalk_row_count=53,
    )

    assert result["gold_ready"] is True
    assert result["fully_gold_ready"] is False
    assert result["known_pending_exclusion_row_count"] == 53
    assert result["gold_inclusion_status"] == "ELIGIBLE"


def test_unreviewed_reference_blocks_gold():
    result = MODULE.resolve_gold_readiness(
        {
            "duplicate_source_hash_count": 0,
            "missing_required_key_count": 0,
            "empty_output": 0,
        },
        unreviewed_variety_row_count=1,
        ambiguous_item_row_count=0,
        unmapped_wholesale_market_row_count=0,
        pending_weight_crosswalk_row_count=0,
    )

    assert result["gold_ready"] is False
    assert result["fully_gold_ready"] is False
    assert result["unresolved_reference_row_count"] == 1
