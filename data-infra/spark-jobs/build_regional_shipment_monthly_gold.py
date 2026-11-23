"""계약에 따라 월·품목·생산지역 출하량 Gold와 품질정보를 생성한다."""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from mvp_pipeline.auction_quantity import (  # noqa: E402
    normalize_enriched_quantity,
)
from mvp_pipeline.contracts import (  # noqa: E402
    CONTRACT_VERSION,
    SHIPMENT_GOLD_VERSION,
)

SHARE_TOLERANCE = 0.000001
QUANTITY_TOLERANCE = 0.001
DEFAULT_MINIMUM_ORIGIN_MAPPING_COVERAGE = 0.99
DEFAULT_MINIMUM_QUANTITY_USABLE_COVERAGE = 0.99
COMPLETE_STATUS = "COMPLETE"
PARTIAL_MAPPING_STATUS = "USABLE_PARTIAL_MAPPING"
PARTIAL_QUANTITY_STATUS = "USABLE_PARTIAL_QUANTITY"
REPORTED_TOTAL_STATUS = "USABLE_REPORTED_TOTAL"
USABLE_STATUSES = (
    COMPLETE_STATUS,
    PARTIAL_MAPPING_STATUS,
    PARTIAL_QUANTITY_STATUS,
    REPORTED_TOTAL_STATUS,
)


def parse_args():
    parser = argparse.ArgumentParser(description="월별 지역 출하량 Gold 생성")
    parser.add_argument("--input", required=True, help="경매 Enriched Silver 경로")
    parser.add_argument(
        "--input-base-path",
        help="여러 year/month 파티션을 한 번에 읽을 때 사용할 Silver 기준 루트",
    )
    parser.add_argument(
        "--input-list",
        help=(
            "중간 backfill 디렉터리처럼 하나의 basePath로 읽을 수 없는 여러 "
            "Silver 경로의 쉼표 구분 목록"
        ),
    )
    parser.add_argument("--item-master", required=True, help="MVP 품목 기준 CSV")
    parser.add_argument("--region-master", required=True, help="16개 지역 기준 CSV")
    parser.add_argument("--output", required=True, help="출하량 Gold Parquet 경로")
    parser.add_argument("--report", required=True, help="Gold 품질보고서 JSON 경로")
    parser.add_argument("--mode", choices=("overwrite", "append"), default="overwrite")
    parser.add_argument(
        "--source-partitions-complete",
        action="store_true",
        help="월별 시장×품목 Bronze 파티션 완성을 확인했음을 표시",
    )
    parser.add_argument(
        "--source-partition-count",
        type=int,
        help="실제로 확인한 월별 시장×품목 Bronze 파일 수",
    )
    parser.add_argument(
        "--expected-source-partitions",
        type=int,
        default=None,
        help="상위 수집기가 품목·시장 기준으로 계산한 월별 예상 파티션 수",
    )
    parser.add_argument(
        "--allow-partial-period",
        action="store_true",
        help="Smoke에서 불완전 수집을 NaN으로 표시하고 저장",
    )
    parser.add_argument(
        "--period-coverage-verified",
        action="store_true",
        help=(
            "일별 완료 manifest 등 외부 검증으로 달력상 월 전체가 수집됐음을 "
            "확인했음을 표시"
        ),
    )
    parser.add_argument(
        "--minimum-origin-mapping-coverage",
        type=float,
        default=DEFAULT_MINIMUM_ORIGIN_MAPPING_COVERAGE,
        help=("미매핑 산지가 있어도 출하량을 사용할 최소 산지 매핑률. 기본값 0.99"),
    )
    parser.add_argument(
        "--minimum-quantity-usable-coverage",
        type=float,
        default=DEFAULT_MINIMUM_QUANTITY_USABLE_COVERAGE,
        help=(
            "일부 수량 오류가 있어도 출하량을 사용할 최소 물량 커버리지. 기본값 0.99"
        ),
    )
    return parser.parse_args()


def write_report(path: str, report: dict):
    report_path = Path(path)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def count_duplicate_keys(dataframe: DataFrame, key_columns: list[str]) -> int:
    return dataframe.groupBy(*key_columns).count().filter(F.col("count") > 1).count()


def load_item_master(spark: SparkSession, path: str) -> DataFrame:
    source = spark.read.option("header", "true").option("encoding", "UTF-8").csv(path)
    if "is_active" in source.columns:
        source = source.filter(
            F.lower(F.trim(F.col("is_active"))).isin("1", "true", "yes", "y")
        )
    return source.select(
        F.trim(F.col("item_code")).alias("item_code"),
        F.trim(F.col("item_name")).alias("item_name"),
    )


def load_region_master(spark: SparkSession, path: str) -> DataFrame:
    return (
        spark.read.option("header", "true")
        .option("encoding", "UTF-8")
        .csv(path)
        .select(
            F.col("region_code").cast("int").alias("region_code"),
            F.trim(F.col("region_name")).alias("region_name"),
        )
    )


def find_incomplete_months(enriched: DataFrame) -> DataFrame:
    coverage = (
        enriched.select(
            F.trunc(F.col("settlement_date"), "month").alias("shipment_month"),
            F.to_date(F.col("source_request_start_date")).alias("request_start_date"),
            F.to_date(F.col("source_request_end_date")).alias("request_end_date"),
        )
        .groupBy("shipment_month")
        .agg(
            F.min("request_start_date").alias("minimum_request_start_date"),
            F.max("request_end_date").alias("maximum_request_end_date"),
        )
        .withColumn("expected_month_end", F.last_day("shipment_month"))
    )
    return coverage.filter(
        F.col("minimum_request_start_date").isNull()
        | F.col("maximum_request_end_date").isNull()
        | (F.col("minimum_request_start_date") > F.col("shipment_month"))
        | (F.col("maximum_request_end_date") < F.col("expected_month_end"))
    )


def build_item_month_quality(
    enriched: DataFrame,
    months: DataFrame,
    item_master: DataFrame,
    source_complete: bool,
    minimum_origin_mapping_coverage: float = DEFAULT_MINIMUM_ORIGIN_MAPPING_COVERAGE,
    minimum_quantity_usable_coverage: float = (
        DEFAULT_MINIMUM_QUANTITY_USABLE_COVERAGE
    ),
) -> DataFrame:
    """계약값을 NaN으로 만들 수집·매핑·계산 불확실성을 집계한다."""
    month_items = months.crossJoin(F.broadcast(item_master.select("item_code")))
    variety_is_eligible = F.coalesce(F.col("variety_is_eligible"), F.lit(False))
    quantity_is_usable = F.coalesce(F.col("quantity_is_usable"), F.lit(False))
    quantity_recovered = F.coalesce(F.col("quantity_recovered"), F.lit(False))

    quality = enriched.groupBy(
        F.trunc(F.col("settlement_date"), "month").alias("shipment_month"),
        "item_code",
    ).agg(
        F.sum(F.when(F.col("shipment_eligible"), F.lit(1)).otherwise(F.lit(0))).alias(
            "eligible_row_count"
        ),
        F.sum(
            F.when(F.col("shipment_eligible"), F.col("shipment_quantity_kg")).otherwise(
                F.lit(0)
            )
        ).alias("mapped_eligible_qty_kg"),
        F.sum(
            F.when(
                F.col("shipment_eligible"), F.abs(F.col("shipment_quantity_kg"))
            ).otherwise(F.lit(0))
        ).alias("mapped_eligible_abs_qty_kg"),
        F.sum(
            F.when(
                F.col("shipment_eligibility_status")
                == F.lit("EXCLUDED_UNMAPPED_ORIGIN"),
                F.abs(F.col("shipment_quantity_kg")),
            ).otherwise(F.lit(0))
        ).alias("unmapped_origin_qty_kg"),
        F.sum(
            F.when(
                F.col("shipment_eligibility_status")
                == F.lit("EXCLUDED_UNMAPPED_ORIGIN"),
                F.lit(1),
            ).otherwise(F.lit(0))
        ).alias("unmapped_origin_row_count"),
        F.sum(
            F.when(
                F.col("shipment_eligibility_status")
                == F.lit("EXCLUDED_UNKNOWN_VARIETY"),
                F.abs(F.col("shipment_quantity_kg")),
            ).otherwise(F.lit(0))
        ).alias("unknown_variety_qty_kg"),
        F.sum(
            F.when(
                F.col("shipment_eligibility_status")
                == F.lit("EXCLUDED_UNKNOWN_VARIETY"),
                F.lit(1),
            ).otherwise(F.lit(0))
        ).alias("unknown_variety_row_count"),
        F.sum(
            F.when((~quantity_is_usable) & variety_is_eligible, F.lit(1)).otherwise(
                F.lit(0)
            )
        ).alias("invalid_quantity_row_count"),
        F.sum(
            F.when(quantity_recovered & variety_is_eligible, F.lit(1)).otherwise(
                F.lit(0)
            )
        ).alias("recovered_quantity_row_count"),
        F.sum(
            F.when(
                quantity_recovered & variety_is_eligible,
                F.abs(F.col("shipment_quantity_kg")),
            ).otherwise(F.lit(0))
        ).alias("recovered_quantity_abs_qty_kg"),
        F.sum(
            F.when(
                quantity_is_usable & variety_is_eligible,
                F.abs(F.col("shipment_quantity_kg")),
            ).otherwise(F.lit(0))
        ).alias("usable_quantity_abs_qty_kg"),
        F.sum(
            F.when(
                (~quantity_is_usable)
                & variety_is_eligible
                & F.col("unit_total_quantity").isNotNull(),
                F.abs(F.col("unit_total_quantity")),
            ).otherwise(F.lit(0))
        ).alias("unusable_known_quantity_abs_qty_kg"),
        F.sum(
            F.when(
                (~quantity_is_usable)
                & variety_is_eligible
                & F.col("unit_total_quantity").isNull(),
                F.lit(1),
            ).otherwise(F.lit(0))
        ).alias("unquantifiable_invalid_quantity_row_count"),
        F.first("origin_mapping_version", ignorenulls=True).alias(
            "origin_mapping_version"
        ),
        F.first("variety_eligibility_version", ignorenulls=True).alias(
            "variety_eligibility_version"
        ),
    )

    numeric_columns = (
        "eligible_row_count",
        "mapped_eligible_qty_kg",
        "mapped_eligible_abs_qty_kg",
        "unmapped_origin_qty_kg",
        "unmapped_origin_row_count",
        "unknown_variety_qty_kg",
        "unknown_variety_row_count",
        "invalid_quantity_row_count",
        "recovered_quantity_row_count",
        "recovered_quantity_abs_qty_kg",
        "usable_quantity_abs_qty_kg",
        "unusable_known_quantity_abs_qty_kg",
        "unquantifiable_invalid_quantity_row_count",
    )
    result = month_items.join(quality, on=["shipment_month", "item_code"], how="left")
    for column in numeric_columns:
        result = result.withColumn(column, F.coalesce(F.col(column), F.lit(0)))

    regional_net = (
        enriched.filter(F.col("shipment_eligible"))
        .groupBy(
            F.trunc(F.col("settlement_date"), "month").alias("shipment_month"),
            "item_code",
            "region_code",
        )
        .agg(F.sum("eligible_shipment_quantity_kg").alias("regional_net_qty_kg"))
    )
    negative_regional_net = regional_net.groupBy("shipment_month", "item_code").agg(
        F.sum(
            F.when(F.col("regional_net_qty_kg") < F.lit(0), F.lit(1)).otherwise(
                F.lit(0)
            )
        ).alias("negative_mapped_region_count")
    )
    result = result.join(
        negative_regional_net,
        on=["shipment_month", "item_code"],
        how="left",
    ).withColumn(
        "negative_mapped_region_count",
        F.coalesce(F.col("negative_mapped_region_count"), F.lit(0)),
    )

    # Coverage is a diagnostic ratio, so cancellation/correction rows must add
    # magnitude to the denominator instead of reducing it with a negative sign.
    mapping_denominator = F.col("mapped_eligible_abs_qty_kg") + F.col(
        "unmapped_origin_qty_kg"
    )
    result = result.withColumn(
        "shipment_mapping_coverage",
        F.when(
            mapping_denominator > F.lit(0),
            F.col("mapped_eligible_abs_qty_kg") / mapping_denominator,
        ).otherwise(F.lit(None).cast("double")),
    )
    quantity_denominator = F.col("usable_quantity_abs_qty_kg") + F.col(
        "unusable_known_quantity_abs_qty_kg"
    )
    result = result.withColumn(
        "quantity_usable_coverage",
        F.when(
            quantity_denominator > F.lit(0),
            F.col("usable_quantity_abs_qty_kg") / quantity_denominator,
        ).otherwise(F.lit(None).cast("double")),
    ).withColumn("source_collection_complete", F.lit(source_complete))

    return result.withColumn(
        "shipment_data_status",
        F.when(~F.col("source_collection_complete"), F.lit("INCOMPLETE_COLLECTION"))
        .when(
            (F.col("eligible_row_count") > F.lit(0))
            & (F.col("mapped_eligible_qty_kg") <= F.lit(0)),
            F.lit("INCOMPLETE_QUANTITY"),
        )
        .when(
            F.col("unquantifiable_invalid_quantity_row_count") > F.lit(0),
            F.lit("INCOMPLETE_QUANTITY"),
        )
        .when(
            (F.col("invalid_quantity_row_count") > F.lit(0))
            & (
                F.col("quantity_usable_coverage").isNull()
                | (
                    F.col("quantity_usable_coverage")
                    < F.lit(minimum_quantity_usable_coverage)
                )
            ),
            F.lit("INCOMPLETE_QUANTITY"),
        )
        .when(
            F.col("negative_mapped_region_count") > F.lit(0),
            F.lit("INCOMPLETE_QUANTITY"),
        )
        .when(
            F.col("unknown_variety_row_count") > F.lit(0),
            F.lit("INCOMPLETE_UNKNOWN_VARIETY"),
        )
        .when(
            (F.col("unmapped_origin_row_count") > F.lit(0))
            & (
                F.col("shipment_mapping_coverage")
                >= F.lit(minimum_origin_mapping_coverage)
            ),
            F.lit(PARTIAL_MAPPING_STATUS),
        )
        .when(
            F.col("unmapped_origin_row_count") > F.lit(0),
            F.lit("INCOMPLETE_UNMAPPED_ORIGIN"),
        )
        .when(
            F.col("invalid_quantity_row_count") > F.lit(0),
            F.lit(PARTIAL_QUANTITY_STATUS),
        )
        .when(
            F.col("recovered_quantity_row_count") > F.lit(0),
            F.lit(REPORTED_TOTAL_STATUS),
        )
        .otherwise(F.lit(COMPLETE_STATUS)),
    )


def build_regional_shipment_gold(
    enriched: DataFrame,
    item_master: DataFrame,
    region_master: DataFrame,
    source_complete: bool,
    pipeline_processed_at: str,
    minimum_origin_mapping_coverage: float = DEFAULT_MINIMUM_ORIGIN_MAPPING_COVERAGE,
    minimum_quantity_usable_coverage: float = (
        DEFAULT_MINIMUM_QUANTITY_USABLE_COVERAGE
    ),
) -> DataFrame:
    """완전한 값·관측된 매핑값·알 수 없는 물량을 구분해 Gold를 만든다."""
    enriched = normalize_enriched_quantity(enriched)
    months = enriched.select(
        F.trunc(F.col("settlement_date"), "month").alias("shipment_month")
    ).distinct()
    mapped_regional = (
        enriched.filter(F.col("shipment_eligible"))
        .groupBy(
            F.trunc(F.col("settlement_date"), "month").alias("shipment_month"),
            "item_code",
            "region_code",
        )
        .agg(
            F.sum("eligible_shipment_quantity_kg").alias("_mapped_net_shipment_qty_kg")
        )
    )
    quality = build_item_month_quality(
        enriched,
        months,
        item_master,
        source_complete,
        minimum_origin_mapping_coverage,
        minimum_quantity_usable_coverage,
    )
    complete_grid = quality.crossJoin(F.broadcast(region_master.select("region_code")))
    gold = complete_grid.join(
        mapped_regional,
        on=["shipment_month", "item_code", "region_code"],
        how="left",
    ).withColumn(
        "mapped_shipment_qty_kg",
        F.when(
            F.col("_mapped_net_shipment_qty_kg") < F.lit(0),
            F.lit(None).cast("double"),
        )
        .otherwise(F.coalesce(F.col("_mapped_net_shipment_qty_kg"), F.lit(0)))
        .cast("double"),
    )
    gold = gold.withColumn(
        "shipment_qty_kg",
        F.when(
            F.col("shipment_data_status").isin(*USABLE_STATUSES),
            F.col("mapped_shipment_qty_kg"),
        ).otherwise(F.lit(None).cast("double")),
    )
    item_month_window = Window.partitionBy("shipment_month", "item_code")
    gold = gold.withColumn(
        "national_shipment_qty_kg",
        F.sum("shipment_qty_kg").over(item_month_window),
    ).withColumn(
        "shipment_share",
        F.when(
            F.col("shipment_data_status").isin(*USABLE_STATUSES)
            & (F.col("national_shipment_qty_kg") > F.lit(0)),
            F.col("shipment_qty_kg") / F.col("national_shipment_qty_kg"),
        ).otherwise(F.lit(None).cast("double")),
    )

    availability_date = F.date_add(F.add_months(F.col("shipment_month"), 1), 3)
    month_window = Window.partitionBy("shipment_month")
    gold = gold.withColumn(
        "origin_mapping_version",
        F.coalesce(
            F.col("origin_mapping_version"),
            F.first("origin_mapping_version", ignorenulls=True).over(month_window),
        ),
    ).withColumn(
        "variety_eligibility_version",
        F.coalesce(
            F.col("variety_eligibility_version"),
            F.first("variety_eligibility_version", ignorenulls=True).over(month_window),
        ),
    )
    gold = gold.withColumn(
        "shipment_available_at",
        F.concat(
            F.date_format(availability_date, "yyyy-MM-dd"),
            F.lit("T06:00:00+09:00"),
        ),
    )
    return (
        gold.withColumn("data_contract_version", F.lit(CONTRACT_VERSION))
        .withColumn("shipment_gold_version", F.lit(SHIPMENT_GOLD_VERSION))
        .withColumn("pipeline_processed_at", F.lit(pipeline_processed_at))
        .select(
            "shipment_month",
            "item_code",
            "region_code",
            "shipment_qty_kg",
            "shipment_share",
            "mapped_shipment_qty_kg",
            F.col("unmapped_origin_qty_kg").cast("double"),
            F.col("unknown_variety_qty_kg").cast("double"),
            "invalid_quantity_row_count",
            "recovered_quantity_row_count",
            F.col("recovered_quantity_abs_qty_kg").cast("double"),
            "quantity_usable_coverage",
            "unquantifiable_invalid_quantity_row_count",
            "shipment_mapping_coverage",
            "shipment_data_status",
            "source_collection_complete",
            "shipment_available_at",
            "data_contract_version",
            "shipment_gold_version",
            "origin_mapping_version",
            "variety_eligibility_version",
            "pipeline_processed_at",
        )
        .orderBy("shipment_month", "item_code", "region_code")
    )


def validate_gold(
    enriched: DataFrame,
    gold: DataFrame,
    expected_row_count: int,
) -> tuple[dict, float]:
    duplicate_key_count = count_duplicate_keys(
        gold, ["shipment_month", "item_code", "region_code"]
    )
    usable = F.col("shipment_data_status").isin(*USABLE_STATUSES)
    contract_null_complete_count = gold.filter(
        usable & F.col("shipment_qty_kg").isNull()
    ).count()
    contract_nonnull_incomplete_count = gold.filter(
        (~usable) & F.col("shipment_qty_kg").isNotNull()
    ).count()
    unknown_as_zero_count = gold.filter(
        (~usable) & (F.col("shipment_qty_kg") == F.lit(0))
    ).count()

    invalid_mapping_coverage_count = gold.filter(
        F.col("shipment_mapping_coverage").isNotNull()
        & (
            (F.col("shipment_mapping_coverage") < F.lit(0))
            | (F.col("shipment_mapping_coverage") > F.lit(1))
        )
    ).count()
    invalid_quantity_coverage_count = gold.filter(
        F.col("quantity_usable_coverage").isNotNull()
        & (
            (F.col("quantity_usable_coverage") < F.lit(0))
            | (F.col("quantity_usable_coverage") > F.lit(1))
        )
    ).count()
    negative_mapped_quantity_count = gold.filter(
        F.col("mapped_shipment_qty_kg") < F.lit(0)
    ).count()
    null_mapped_complete_count = gold.filter(
        usable & F.col("mapped_shipment_qty_kg").isNull()
    ).count()

    source_mapped_quantity = (
        enriched.filter(F.col("shipment_eligible"))
        .groupBy(
            F.trunc(F.col("settlement_date"), "month").alias("shipment_month"),
            "item_code",
            "region_code",
        )
        .agg(F.sum("eligible_shipment_quantity_kg").alias("regional_quantity"))
        .filter(F.col("regional_quantity") >= F.lit(0))
        .agg(F.sum("regional_quantity").alias("quantity"))
        .first()["quantity"]
    )
    gold_mapped_quantity = gold.agg(
        F.sum("mapped_shipment_qty_kg").alias("quantity")
    ).first()["quantity"]
    quantity_difference = abs(
        float(source_mapped_quantity or 0) - float(gold_mapped_quantity or 0)
    )
    invalid_share_group_count = (
        gold.groupBy("shipment_month", "item_code", "shipment_data_status")
        .agg(
            F.sum("shipment_qty_kg").alias("total_quantity"),
            F.sum("shipment_share").alias("share_sum"),
        )
        .filter(
            F.col("shipment_data_status").isin(*USABLE_STATUSES)
            & (F.col("total_quantity") > F.lit(0))
            & (F.abs(F.col("share_sum") - F.lit(1)) > F.lit(SHARE_TOLERANCE))
        )
        .count()
    )
    invalid_incomplete_share_count = gold.filter(
        (~usable) & F.col("shipment_share").isNotNull()
    ).count()
    errors = {
        "row_count_mismatch": gold.count() != expected_row_count,
        "duplicate_key_count": duplicate_key_count,
        "contract_null_in_complete_count": contract_null_complete_count,
        "contract_nonnull_in_incomplete_count": contract_nonnull_incomplete_count,
        "unknown_as_zero_count": unknown_as_zero_count,
        "invalid_mapping_coverage_count": invalid_mapping_coverage_count,
        "invalid_quantity_coverage_count": invalid_quantity_coverage_count,
        "negative_mapped_quantity_count": negative_mapped_quantity_count,
        "null_mapped_complete_count": null_mapped_complete_count,
        "mapped_quantity_mismatch": quantity_difference > QUANTITY_TOLERANCE,
        "invalid_complete_share_group_count": invalid_share_group_count,
        "invalid_incomplete_share_count": invalid_incomplete_share_count,
    }
    return errors, quantity_difference


def collect_item_month_results(gold: DataFrame) -> list[dict]:
    rows = (
        gold.groupBy(
            "shipment_month",
            "item_code",
            "shipment_data_status",
            "source_collection_complete",
            "shipment_available_at",
        )
        .agg(
            F.sum("mapped_shipment_qty_kg").alias("mapped_shipment_qty_kg"),
            F.first("unmapped_origin_qty_kg").alias("unmapped_origin_qty_kg"),
            F.first("unknown_variety_qty_kg").alias("unknown_variety_qty_kg"),
            F.first("invalid_quantity_row_count").alias("invalid_quantity_row_count"),
            F.first("recovered_quantity_row_count").alias(
                "recovered_quantity_row_count"
            ),
            F.first("recovered_quantity_abs_qty_kg").alias(
                "recovered_quantity_abs_qty_kg"
            ),
            F.first("quantity_usable_coverage").alias("quantity_usable_coverage"),
            F.first("unquantifiable_invalid_quantity_row_count").alias(
                "unquantifiable_invalid_quantity_row_count"
            ),
            F.first("shipment_mapping_coverage").alias("shipment_mapping_coverage"),
            F.sum(
                F.when(F.col("mapped_shipment_qty_kg").isNull(), F.lit(1)).otherwise(
                    F.lit(0)
                )
            ).alias("invalid_mapped_region_count"),
            F.sum(
                F.when(F.col("shipment_qty_kg").isNull(), F.lit(1)).otherwise(F.lit(0))
            ).alias("contract_null_region_count"),
            F.sum(
                F.when(F.col("shipment_qty_kg") == F.lit(0), F.lit(1)).otherwise(
                    F.lit(0)
                )
            ).alias("actual_zero_region_count"),
        )
        .orderBy("shipment_month", "item_code")
        .collect()
    )
    return [
        {
            "shipment_month": row["shipment_month"].isoformat(),
            "item_code": row["item_code"],
            "shipment_data_status": row["shipment_data_status"],
            "source_collection_complete": row["source_collection_complete"],
            "mapped_shipment_qty_kg": float(row["mapped_shipment_qty_kg"] or 0),
            "nonpositive_net_quantity": row["invalid_mapped_region_count"] > 0,
            "unmapped_origin_qty_kg": float(row["unmapped_origin_qty_kg"] or 0),
            "unknown_variety_qty_kg": float(row["unknown_variety_qty_kg"] or 0),
            "invalid_quantity_row_count": row["invalid_quantity_row_count"],
            "recovered_quantity_row_count": row["recovered_quantity_row_count"],
            "recovered_quantity_abs_qty_kg": float(
                row["recovered_quantity_abs_qty_kg"] or 0
            ),
            "quantity_usable_coverage": row["quantity_usable_coverage"],
            "unquantifiable_invalid_quantity_row_count": row[
                "unquantifiable_invalid_quantity_row_count"
            ],
            "shipment_mapping_coverage": row["shipment_mapping_coverage"],
            "invalid_mapped_region_count": row["invalid_mapped_region_count"],
            "contract_null_region_count": row["contract_null_region_count"],
            "actual_zero_region_count": row["actual_zero_region_count"],
            "shipment_available_at": row["shipment_available_at"],
        }
        for row in rows
    ]


def main():
    args = parse_args()
    if not 0 < args.minimum_origin_mapping_coverage <= 1:
        raise ValueError("minimum-origin-mapping-coverage는 0 초과 1 이하여야 합니다.")
    if not 0 < args.minimum_quantity_usable_coverage <= 1:
        raise ValueError("minimum-quantity-usable-coverage는 0 초과 1 이하여야 합니다.")
    if args.period_coverage_verified and not args.source_partitions_complete:
        raise RuntimeError(
            "기간 완결성 검증은 원천 파티션 완결성 검증과 함께 사용해야 합니다."
        )
    if (
        args.expected_source_partitions is not None
        and args.expected_source_partitions <= 0
    ):
        raise ValueError("expected-source-partitions는 0보다 커야 합니다.")
    if args.source_partitions_complete:
        if args.expected_source_partitions is None:
            raise RuntimeError(
                "Bronze 완성을 증명하려면 expected-source-partitions가 필요합니다."
            )
        if args.source_partition_count != args.expected_source_partitions:
            raise RuntimeError(
                "Bronze 파티션 완성 표시와 실제 개수가 다릅니다: "
                f"expected={args.expected_source_partitions}, "
                f"actual={args.source_partition_count}"
            )
    elif not args.allow_partial_period:
        raise RuntimeError("실제 0을 만들려면 Bronze 파티션 완성 증명이 필요합니다.")

    spark = (
        SparkSession.builder.appName("build-regional-shipment-monthly-gold")
        .config("spark.sql.session.timeZone", "Asia/Seoul")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("WARN")
    processed_at = datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds")

    try:
        if args.input_list:
            input_paths = [
                path.strip() for path in args.input_list.split(",") if path.strip()
            ]
            if not input_paths:
                raise ValueError("input-list에 유효한 Silver 경로가 없습니다.")
            enriched = spark.read.parquet(input_paths[0])
            for input_path in input_paths[1:]:
                enriched = enriched.unionByName(
                    spark.read.parquet(input_path), allowMissingColumns=True
                )
        else:
            input_reader = spark.read
            if args.input_base_path:
                input_reader = input_reader.option("basePath", args.input_base_path)
            enriched = input_reader.parquet(args.input)
        enriched = normalize_enriched_quantity(enriched).cache()
        input_row_count = enriched.count()
        if input_row_count == 0:
            raise RuntimeError("경매 Enriched Silver 데이터가 없습니다.")
        item_master = load_item_master(spark, args.item_master).cache()
        region_master = load_region_master(spark, args.region_master).cache()
        item_count = item_master.count()
        region_count = region_master.count()
        if item_count <= 0 or count_duplicate_keys(item_master, ["item_code"]):
            raise RuntimeError(
                "품목 기준정보는 비어 있지 않고 품목코드가 중복되지 않아야 합니다."
            )
        if region_count != 16 or count_duplicate_keys(region_master, ["region_code"]):
            raise RuntimeError("지역 기준정보는 중복 없는 16개여야 합니다.")

        row_derived_incomplete_month_count = find_incomplete_months(enriched).count()
        if (
            row_derived_incomplete_month_count
            and not args.period_coverage_verified
            and not args.allow_partial_period
        ):
            raise RuntimeError("요청 기간이 월 전체를 포함하지 않습니다.")
        source_complete = args.source_partitions_complete and (
            args.period_coverage_verified or not row_derived_incomplete_month_count
        )
        gold = build_regional_shipment_gold(
            enriched,
            item_master,
            region_master,
            source_complete,
            processed_at,
            args.minimum_origin_mapping_coverage,
            args.minimum_quantity_usable_coverage,
        ).cache()
        month_count = gold.select("shipment_month").distinct().count()
        expected_row_count = month_count * item_count * region_count
        validation_errors, quantity_difference = validate_gold(
            enriched, gold, expected_row_count
        )
        failed_checks = [key for key, value in validation_errors.items() if value]
        if failed_checks:
            raise RuntimeError(f"Gold 계약 검증 실패: {failed_checks}")

        item_month_results = collect_item_month_results(gold)
        incomplete_group_count = sum(
            row["shipment_data_status"] not in USABLE_STATUSES
            for row in item_month_results
        )
        partial_mapping_group_count = sum(
            row["shipment_data_status"] == PARTIAL_MAPPING_STATUS
            for row in item_month_results
        )
        partial_quantity_group_count = sum(
            row["shipment_data_status"] == PARTIAL_QUANTITY_STATUS
            for row in item_month_results
        )
        reported_total_group_count = sum(
            row["shipment_data_status"] == REPORTED_TOTAL_STATUS
            for row in item_month_results
        )
        report = {
            "status": (
                "PASS_WITH_WARNINGS"
                if (
                    incomplete_group_count
                    or partial_mapping_group_count
                    or partial_quantity_group_count
                    or reported_total_group_count
                )
                else "PASS"
            ),
            "data_contract_version": CONTRACT_VERSION,
            "shipment_gold_version": SHIPMENT_GOLD_VERSION,
            "input": args.input,
            "output": args.output,
            "pipeline_processed_at": processed_at,
            "source_partition_count": args.source_partition_count,
            "expected_source_partitions": args.expected_source_partitions,
            "period_coverage_verified": args.period_coverage_verified,
            "row_derived_incomplete_month_count": (row_derived_incomplete_month_count),
            "source_collection_complete": source_complete,
            "input_row_count": input_row_count,
            "month_count": month_count,
            "item_count": item_count,
            "region_count": region_count,
            "gold_row_count": gold.count(),
            "incomplete_item_month_count": incomplete_group_count,
            "partial_mapping_item_month_count": partial_mapping_group_count,
            "partial_quantity_item_month_count": partial_quantity_group_count,
            "reported_total_item_month_count": reported_total_group_count,
            "minimum_origin_mapping_coverage": (args.minimum_origin_mapping_coverage),
            "minimum_quantity_usable_coverage": (args.minimum_quantity_usable_coverage),
            "mapped_quantity_difference": quantity_difference,
            "validation_errors": validation_errors,
            "item_month_results": item_month_results,
        }
        write_report(args.report, report)

        print("=" * 60)
        print("Regional Shipment Monthly Gold Contract Validation")
        print("contract version:", CONTRACT_VERSION)
        print("Gold version:", SHIPMENT_GOLD_VERSION)
        print("source collection complete:", source_complete)
        print("input rows:", input_row_count)
        print("Gold rows:", report["gold_row_count"])
        print("incomplete item-month groups:", incomplete_group_count)
        print("usable partial-mapping groups:", partial_mapping_group_count)
        print("usable partial-quantity groups:", partial_quantity_group_count)
        print("usable reported-total groups:", reported_total_group_count)
        for result in item_month_results:
            print(result)
        print("validation errors:", validation_errors)

        gold.coalesce(1).write.mode(args.mode).parquet(args.output)
        print("Gold output:", args.output)
        print("validation report:", args.report)
        print("PASS: 결측·미매핑·실제 0을 구분한 출하량 Gold를 생성했습니다.")
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
