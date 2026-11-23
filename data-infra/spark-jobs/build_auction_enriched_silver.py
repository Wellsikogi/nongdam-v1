"""
경매 Silver에 지역 매핑과 품종 적격성 기준을 결합한다.

모든 원본 거래는 보존하고 Gold 출하량 계산에 사용할 수 있는 거래만
shipment_eligible 컬럼으로 표시한다.
"""

import argparse
import sys
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from mvp_pipeline.auction_quantity import (  # noqa: E402
    normalize_enriched_quantity,
)


def parse_args():
    parser = argparse.ArgumentParser(
        description="경매 Silver에 지역·품종 적격성 기준 결합"
    )

    parser.add_argument(
        "--input",
        required=True,
        help="경매 Silver Parquet 경로",
    )

    parser.add_argument(
        "--origin-mapping",
        required=True,
        help="산지코드·지역 매핑 CSV 경로",
    )

    parser.add_argument(
        "--variety-eligibility",
        required=True,
        help="품종 적격성 기준표 CSV 경로",
    )

    parser.add_argument(
        "--output",
        required=True,
        help="Enriched Silver Parquet 저장 경로",
    )

    parser.add_argument(
        "--mode",
        choices=("overwrite", "append"),
        default="overwrite",
        help="Parquet 저장 방식",
    )

    return parser.parse_args()


def count_duplicate_keys(
    dataframe: DataFrame,
    key_columns: list[str],
) -> int:
    """기준표에서 중복 키 개수를 계산한다."""

    return dataframe.groupBy(*key_columns).count().filter(F.col("count") > 1).count()


def load_origin_mapping(
    spark: SparkSession,
    path: str,
) -> DataFrame:
    """산지코드·16개 지역 매핑 기준표를 읽는다."""

    return (
        spark.read.option("header", "true")
        .option("encoding", "UTF-8")
        .csv(path)
        .select(
            F.trim(F.col("origin_code")).alias("reference_origin_code"),
            F.col("region_code").cast("int").alias("mapped_region_code"),
            F.trim(F.col("region_name")).alias("mapped_region_name"),
            F.trim(F.col("mapping_status")).alias("origin_mapping_status"),
            F.trim(F.col("mapping_rule")).alias("origin_mapping_rule"),
            F.trim(F.col("mapping_version")).alias("origin_mapping_version"),
        )
    )


def load_variety_eligibility(
    spark: SparkSession,
    path: str,
) -> DataFrame:
    """품종별 사용·제외 기준표를 읽는다."""

    return (
        spark.read.option("header", "true")
        .option("encoding", "UTF-8")
        .csv(path)
        .select(
            F.trim(F.col("collection_code")).alias("reference_collection_code"),
            F.trim(F.col("item_code")).alias("mapped_item_code"),
            F.trim(F.col("item_name")).alias("mapped_item_name"),
            F.trim(F.col("large_class_code")).alias("reference_large_class_code"),
            F.trim(F.col("middle_class_code")).alias("reference_middle_class_code"),
            F.trim(F.col("small_class_code")).alias("reference_small_class_code"),
            F.trim(F.col("eligibility_status")).alias("variety_eligibility_status"),
            F.lower(F.trim(F.col("is_eligible")))
            .cast("boolean")
            .alias("variety_is_eligible"),
            F.trim(F.col("exclusion_reason")).alias("variety_exclusion_reason"),
            F.trim(F.col("eligibility_rule")).alias("variety_eligibility_rule"),
            F.trim(F.col("eligibility_version")).alias("variety_eligibility_version"),
        )
    )


def build_enriched_dataframe(
    trades: DataFrame,
    origin_mapping: DataFrame,
    variety_eligibility: DataFrame,
) -> DataFrame:
    """경매 거래와 두 기준표를 결합하고 최종 적격 상태를 만든다."""

    origin_joined = trades.alias("trade").join(
        F.broadcast(origin_mapping).alias("origin_reference"),
        F.col("trade.origin_code") == F.col("origin_reference.reference_origin_code"),
        "left",
    )

    joined = origin_joined.join(
        F.broadcast(variety_eligibility).alias("variety_reference"),
        (
            F.col("trade.collection_code")
            == F.col("variety_reference.reference_collection_code")
        )
        & (
            F.col("trade.large_class_code")
            == F.col("variety_reference.reference_large_class_code")
        )
        & (
            F.col("trade.middle_class_code")
            == F.col("variety_reference.reference_middle_class_code")
        )
        & (
            F.col("trade.small_class_code")
            == F.col("variety_reference.reference_small_class_code")
        ),
        "left",
    )

    # base Silver의 item_code/item_name은 하위 호환을 위해 수집분류를 담고
    # 있다. Enriched Silver부터는 정책이 결정한 최종 36종 코드를 사용한다.
    passthrough_columns = [
        F.col(f"trade.{column}")
        for column in trades.columns
        if column not in {"item_code", "item_name"}
    ]
    enriched = joined.select(
        *passthrough_columns,
        F.col("variety_reference.mapped_item_code").alias("item_code"),
        F.col("variety_reference.mapped_item_name").alias("item_name"),
        F.col("variety_reference.mapped_item_code").alias("target_item_code"),
        F.col("variety_reference.mapped_item_name").alias("target_item_name"),
        F.col("origin_reference.mapped_region_code").alias("region_code"),
        F.col("origin_reference.mapped_region_name").alias("region_name"),
        F.coalesce(
            F.col("origin_reference.origin_mapping_status"),
            F.lit("NO_CODE_MATCH"),
        ).alias("origin_mapping_status"),
        F.col("origin_reference.origin_mapping_rule").alias("origin_mapping_rule"),
        F.col("origin_reference.origin_mapping_version").alias(
            "origin_mapping_version"
        ),
        F.coalesce(
            F.col("variety_reference.variety_eligibility_status"),
            F.lit("UNKNOWN_VARIETY"),
        ).alias("variety_eligibility_status"),
        F.coalesce(
            F.col("variety_reference.variety_is_eligible"),
            F.lit(False),
        ).alias("variety_is_eligible"),
        F.col("variety_reference.variety_exclusion_reason").alias(
            "variety_exclusion_reason"
        ),
        F.col("variety_reference.variety_eligibility_rule").alias(
            "variety_eligibility_rule"
        ),
        F.col("variety_reference.variety_eligibility_version").alias(
            "variety_eligibility_version"
        ),
    )

    return normalize_enriched_quantity(enriched)


def main():
    args = parse_args()

    spark = (
        SparkSession.builder.appName("build-auction-enriched-silver")
        .config(
            "spark.sql.session.timeZone",
            "Asia/Seoul",
        )
        .getOrCreate()
    )

    spark.sparkContext.setLogLevel("WARN")

    try:
        trades = spark.read.parquet(args.input).cache()
        input_row_count = trades.count()

        if input_row_count == 0:
            raise RuntimeError("경매 Silver 데이터가 없습니다.")

        origin_mapping = load_origin_mapping(
            spark=spark,
            path=args.origin_mapping,
        ).cache()

        variety_eligibility = load_variety_eligibility(
            spark=spark,
            path=args.variety_eligibility,
        ).cache()

        origin_duplicate_count = count_duplicate_keys(
            origin_mapping,
            ["reference_origin_code"],
        )

        variety_duplicate_count = count_duplicate_keys(
            variety_eligibility,
            [
                "reference_collection_code",
                "reference_large_class_code",
                "reference_middle_class_code",
                "reference_small_class_code",
            ],
        )

        if origin_duplicate_count:
            raise RuntimeError("산지 매핑 기준표에 중복 산지코드가 있습니다.")

        if variety_duplicate_count:
            raise RuntimeError("품종 적격성 기준표에 중복 품종코드가 있습니다.")

        enriched = build_enriched_dataframe(
            trades=trades,
            origin_mapping=origin_mapping,
            variety_eligibility=variety_eligibility,
        ).cache()

        output_row_count = enriched.count()

        if output_row_count != input_row_count:
            raise RuntimeError(
                "기준표 결합 전후의 행 개수가 다릅니다: "
                f"input={input_row_count}, "
                f"output={output_row_count}"
            )

        duplicate_source_key_count = (
            enriched.groupBy("source_row_key")
            .count()
            .filter(F.col("count") > 1)
            .count()
        )

        if duplicate_source_key_count:
            raise RuntimeError("기준표 결합 후 중복 거래가 발생했습니다.")

        print("=" * 60)
        print("경매 Enriched Silver 생성 결과")
        print("input rows:", input_row_count)
        print("output rows:", output_row_count)
        print(
            "duplicate source keys:",
            duplicate_source_key_count,
        )

        print()
        print("Origin mapping status")
        (
            enriched.groupBy("origin_mapping_status")
            .count()
            .orderBy("origin_mapping_status")
            .show(truncate=False)
        )

        print("Variety eligibility status")
        (
            enriched.groupBy("variety_eligibility_status")
            .count()
            .orderBy("variety_eligibility_status")
            .show(truncate=False)
        )

        print("Final shipment eligibility status")
        (
            enriched.groupBy("shipment_eligibility_status")
            .count()
            .orderBy("shipment_eligibility_status")
            .show(truncate=False)
        )

        print("Eligible shipment quantity by item")
        (
            enriched.filter(F.col("shipment_eligible"))
            .groupBy(
                "item_code",
                "item_name",
            )
            .agg(
                F.sum("eligible_shipment_quantity_kg").alias(
                    "eligible_shipment_quantity_kg"
                ),
            )
            .orderBy("item_code")
            .show(truncate=False)
        )

        (
            enriched.repartition(
                "settlement_date",
                "item_code",
            )
            .write.mode(args.mode)
            .partitionBy(
                "settlement_date",
                "item_code",
            )
            .parquet(args.output)
        )

        print("Enriched Silver output:", args.output)
        print("PASS: 경매 Silver에 지역·품종 적격성 기준을 결합했습니다.")

    finally:
        spark.stop()


if __name__ == "__main__":
    main()
