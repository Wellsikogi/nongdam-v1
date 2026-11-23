"""경매원천 수량의 사용 가능 여부와 복구 기준을 공통으로 정의한다."""

from pyspark.sql import Column, DataFrame
from pyspark.sql import functions as F

QUANTITY_OK = "OK"
LEGACY_FORMULA_MISMATCH = "QUANTITY_FORMULA_MISMATCH"
REPORTED_TOTAL_FORMULA_MISMATCH = "REPORTED_TOTAL_FORMULA_MISMATCH"
UNUSABLE_FORMULA_MISMATCH = "UNUSABLE_QUANTITY_FORMULA_MISMATCH"
REPORTED_UNIT_TOTAL_SOURCE = "REPORTED_UNIT_TOTAL"
RECOVERABLE_FORMULA_FLAGS = (
    LEGACY_FORMULA_MISMATCH,
    REPORTED_TOTAL_FORMULA_MISMATCH,
)


def reported_total_is_usable_expression() -> Column:
    """API 총수량을 재계산 없이 kg 출하량으로 사용할 수 있는지 판정한다.

    취소·정정 거래의 음수는 보존하되 거래수량과 총수량의 부호가 같아야 한다.
    단위수량은 양수여야 하며 지원 단위의 kg 환산계수가 존재해야 한다.
    """

    trade_quantity = F.col("trade_quantity")
    reported_total = F.col("unit_total_quantity")
    same_nonzero_sign = ((trade_quantity > F.lit(0)) & (reported_total > F.lit(0))) | (
        (trade_quantity < F.lit(0)) & (reported_total < F.lit(0))
    )
    both_zero = (trade_quantity == F.lit(0)) & (reported_total == F.lit(0))
    return (
        F.col("unit_quantity").isNotNull()
        & (F.col("unit_quantity") > F.lit(0))
        & trade_quantity.isNotNull()
        & reported_total.isNotNull()
        & F.col("unit_conversion_factor_to_kg").isNotNull()
        & (same_nonzero_sign | both_zero)
    )


def quantity_is_usable_expression() -> Column:
    """정상 공식 행과 검증 가능한 원본 총수량 불일치 행을 사용 가능으로 본다."""

    return (F.col("quantity_quality_flag") == F.lit(QUANTITY_OK)) | (
        F.col("quantity_quality_flag").isin(*RECOVERABLE_FORMULA_FLAGS)
        & reported_total_is_usable_expression()
    )


def normalize_enriched_quantity(enriched: DataFrame) -> DataFrame:
    """과거·신규 Enriched Silver에 동일한 수량 복구 규칙을 적용한다.

    과거 Silver의 ``QUANTITY_FORMULA_MISMATCH``도 원본 총수량이 안전하면
    복구하므로 수십 개월의 Silver를 다시 만들지 않고 Gold를 재생성할 수 있다.
    원본·계산값·품질 플래그는 수정하지 않는다.
    """

    quantity_is_usable = quantity_is_usable_expression()
    quantity_recovered = (
        F.col("quantity_quality_flag").isin(*RECOVERABLE_FORMULA_FLAGS)
        & quantity_is_usable
    )
    normalized = (
        enriched.withColumn("quantity_is_usable", quantity_is_usable)
        .withColumn("quantity_recovered", quantity_recovered)
        .withColumn(
            "quantity_value_source",
            F.when(
                F.col("quantity_quality_flag") == F.lit(QUANTITY_OK),
                F.lit("FORMULA_VALIDATED_REPORTED_TOTAL"),
            )
            .when(
                quantity_recovered,
                F.lit(REPORTED_UNIT_TOTAL_SOURCE),
            )
            .otherwise(F.lit("UNUSABLE")),
        )
        .withColumn(
            "shipment_quantity_kg",
            F.when(quantity_is_usable, F.col("unit_total_quantity")).otherwise(
                F.lit(None).cast("decimal(20, 3)")
            ),
        )
    )

    normalized = normalized.withColumn(
        "shipment_eligibility_status",
        F.when(~F.col("quantity_is_usable"), F.lit("EXCLUDED_QUANTITY_QUALITY"))
        .when(
            F.col("variety_eligibility_status") == F.lit("UNKNOWN_VARIETY"),
            F.lit("EXCLUDED_UNKNOWN_VARIETY"),
        )
        .when(
            ~F.coalesce(F.col("variety_is_eligible"), F.lit(False)),
            F.col("variety_eligibility_status"),
        )
        .when(
            F.col("origin_mapping_status") == F.lit("EXCLUDED_FOREIGN"),
            F.lit("EXCLUDED_IMPORT_ORIGIN"),
        )
        .when(
            F.col("origin_mapping_status") != F.lit("MAPPED"),
            F.lit("EXCLUDED_UNMAPPED_ORIGIN"),
        )
        .otherwise(F.lit("ELIGIBLE")),
    )
    normalized = normalized.withColumn(
        "shipment_eligible",
        F.col("shipment_eligibility_status") == F.lit("ELIGIBLE"),
    )
    return normalized.withColumn(
        "eligible_shipment_quantity_kg",
        F.when(F.col("shipment_eligible"), F.col("shipment_quantity_kg")).otherwise(
            F.lit(None).cast("decimal(20, 3)")
        ),
    )
