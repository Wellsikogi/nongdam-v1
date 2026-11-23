"""
경매원천 Bronze JSON을 Spark로 읽어 Silver Parquet으로 변환한다.

주요 처리:
- JSON 내부 rows 배열 펼치기
- 날짜·숫자 자료형 변환
- kg 단위 확인
- unit_qty × qty == unit_tot_qty 검증
- 거래별 최신 수정본 선택 및 완전 동일 중복 제거
- 같은 최신 수정시각의 취소·정정 행은 모두 보존
- 가격 계산 불일치는 별도 품질 플래그로 보존
- 날짜·품목 파티션 Parquet 저장
"""

import argparse
import sys
from pathlib import Path

from pyspark import StorageLevel
from pyspark.sql import SparkSession
from pyspark.sql import functions as F
from pyspark.sql.window import Window

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from mvp_pipeline.auction_quantity import (  # noqa: E402
    QUANTITY_OK,
    REPORTED_TOTAL_FORMULA_MISMATCH,
    REPORTED_UNIT_TOTAL_SOURCE,
    UNUSABLE_FORMULA_MISMATCH,
    reported_total_is_usable_expression,
)

DECIMAL_TYPE = "decimal(20, 3)"
TOLERANCE = 0.001


def parse_args():
    parser = argparse.ArgumentParser(
        description=("경매원천 Bronze JSON을 Silver Parquet으로 변환")
    )

    parser.add_argument(
        "--input",
        required=True,
        help="경매 Bronze JSON 루트 경로",
    )

    parser.add_argument(
        "--output",
        required=True,
        help="Silver Parquet 저장 경로",
    )

    parser.add_argument(
        "--mode",
        choices=("overwrite", "append"),
        default="overwrite",
        help="Parquet 저장 방식",
    )

    parser.add_argument(
        "--storage-level",
        choices=("MEMORY_AND_DISK", "DISK_ONLY"),
        default="MEMORY_AND_DISK",
        help=(
            "반복 품질검사용 중간 결과 저장 방식. "
            "대용량 월별 Backfill은 DISK_ONLY를 사용"
        ),
    )

    return parser.parse_args()


def resolve_storage_level(value):
    return {
        "MEMORY_AND_DISK": StorageLevel.MEMORY_AND_DISK,
        "DISK_ONLY": StorageLevel.DISK_ONLY,
    }[value]


def parse_decimal(struct_name, field_name):
    """
    구조체 안의 문자열 숫자를 Decimal로 변환한다.

    예:
    '1,234.500' → Decimal('1234.500')
    '-', 빈 문자열 → null
    """
    return F.expr(
        "try_cast("
        f"regexp_replace(trim({struct_name}.{field_name}), ',', '') "
        f"as {DECIMAL_TYPE}"
        ")"
    )


def build_silver_dataframe(bronze):
    """
    Bronze의 rows 배열을 한 행씩 펼치고
    필요한 필드를 표준화한다.
    """
    metadata_fields = set(bronze.schema["metadata"].dataType.fieldNames())

    def metadata_column(field_name, data_type="string"):
        if field_name in metadata_fields:
            return F.col(f"metadata.{field_name}")
        return F.lit(None).cast(data_type)

    # 과거 월별 Bronze는 request_start/end_date, 일일 Bronze는
    # settlement_date를 갖는다. 두 버전을 같은 Silver가 읽을 수 있게 한다.
    request_start_date = F.coalesce(
        metadata_column("request_start_date"),
        metadata_column("settlement_date"),
    )
    request_end_date = F.coalesce(
        metadata_column("request_end_date"),
        metadata_column("settlement_date"),
    )

    exploded = (
        bronze.select(
            request_start_date.alias("source_request_start_date"),
            request_end_date.alias("source_request_end_date"),
            F.col("metadata.item_code").alias("source_collection_code"),
            F.col("metadata.item_name").alias("source_collection_name"),
            F.col("metadata.collected_at").alias("source_collected_at"),
            F.input_file_name().alias("source_file"),
            F.explode("rows").alias("row"),
        )
        # 수집 파일·수집시각은 제외하고 API가 준 원본 행 자체만 해시한다.
        .withColumn(
            "source_payload_hash",
            F.sha2(
                F.to_json(
                    F.col("row"),
                    options={"ignoreNullFields": "false"},
                ),
                256,
            ),
        )
    )

    silver = exploded.select(
        # 기준 날짜와 품목
        F.to_date(
            F.col("row.trd_clcln_ymd"),
            "yyyy-MM-dd",
        ).alias("settlement_date"),
        # API 요청 단위와 최종 운영 품목은 다를 수 있다. 예를 들어
        # CABBAGE_YOUNG은 CABBAGE로 합치고 PUMPKIN은 소분류에 따라
        # AEHOBAK 또는 ZUCCHINI로 나눈다. 이 단계에서는 수집분류를 보존한다.
        F.col("source_collection_code").alias("collection_code"),
        F.col("source_collection_name").alias("collection_name"),
        # Enriched Silver 전까지의 하위 호환용 임시 품목 컬럼이다.
        F.col("source_collection_code").alias("item_code"),
        F.col("source_collection_name").alias("item_name"),
        # 도매시장
        F.trim(F.col("row.whsl_mrkt_cd")).alias("market_code"),
        F.trim(F.col("row.whsl_mrkt_nm")).alias("market_name"),
        # 도매시장 법인
        F.trim(F.col("row.corp_cd")).alias("corporation_code"),
        F.trim(F.col("row.corp_nm")).alias("corporation_name"),
        # 원본 거래 식별값
        F.trim(F.col("row.spm_no")).alias("source_statement_number"),
        F.trim(F.col("row.auctn_seq")).alias("auction_sequence"),
        F.trim(F.col("row.auctn_seq2")).alias("auction_sequence_2"),
        F.trim(F.col("row.trd_se")).alias("trade_type"),
        # API 원본 수정 이력
        F.col("row.mdfcn_dt").alias("source_modified_at_raw"),
        F.to_timestamp(F.trim(F.col("row.mdfcn_dt"))).alias("source_modified_at"),
        # 상품 표준 분류
        F.trim(F.col("row.gds_lclsf_cd")).alias("large_class_code"),
        F.trim(F.col("row.gds_lclsf_nm")).alias("large_class_name"),
        F.trim(F.col("row.gds_mclsf_cd")).alias("middle_class_code"),
        F.trim(F.col("row.gds_mclsf_nm")).alias("middle_class_name"),
        F.trim(F.col("row.gds_sclsf_cd")).alias("small_class_code"),
        F.trim(F.col("row.gds_sclsf_nm")).alias("small_class_name"),
        # 법인이 입력한 품목·품종
        F.trim(F.col("row.corp_gds_cd")).alias("corporation_item_code"),
        F.trim(F.col("row.corp_gds_item_nm")).alias("corporation_item_name"),
        F.trim(F.col("row.corp_gds_vrty_nm")).alias("corporation_variety_name"),
        # 물량 원본 문자열
        F.col("row.unit_qty").alias("raw_unit_quantity"),
        F.col("row.qty").alias("raw_trade_quantity"),
        F.col("row.unit_tot_qty").alias("raw_unit_total_quantity"),
        # 물량 숫자 변환
        parse_decimal(
            "row",
            "unit_qty",
        ).alias("unit_quantity"),
        parse_decimal(
            "row",
            "qty",
        ).alias("trade_quantity"),
        parse_decimal(
            "row",
            "unit_tot_qty",
        ).alias("unit_total_quantity"),
        # 단위와 포장
        F.trim(F.col("row.unit_cd")).alias("unit_code"),
        F.trim(F.col("row.unit_nm")).alias("unit_name"),
        F.trim(F.col("row.pkg_cd")).alias("package_code"),
        F.trim(F.col("row.pkg_nm")).alias("package_name"),
        F.trim(F.col("row.sz_cd")).alias("size_code"),
        F.trim(F.col("row.sz_nm")).alias("size_name"),
        F.trim(F.col("row.grd_cd")).alias("grade_code"),
        F.trim(F.col("row.grd_nm")).alias("grade_name"),
        # 가격 원본과 숫자 변환
        F.col("row.scsbd_prc").alias("raw_successful_bid_price"),
        F.col("row.totprc").alias("raw_total_price"),
        parse_decimal(
            "row",
            "scsbd_prc",
        ).alias("successful_bid_price"),
        parse_decimal(
            "row",
            "totprc",
        ).alias("total_price"),
        # 산지
        F.trim(F.col("row.plor_cd")).alias("origin_code"),
        F.trim(F.col("row.plor_nm")).alias("origin_name"),
        F.trim(F.col("row.spmt_se")).alias("shipment_type"),
        # 낙찰일시
        F.col("row.scsbd_dt").alias("successful_bid_datetime_raw"),
        # 수집 메타데이터
        F.col("source_request_start_date"),
        F.col("source_request_end_date"),
        F.col("source_collected_at"),
        F.col("source_file"),
        F.col("source_payload_hash"),
    )

    # 표준 단위코드별 kg 환산계수.
    # API의 unit_tot_qty는 원본 총량으로 보존하고 아래 환산식은 품질검사에 쓴다.
    unit_conversion_factor_to_kg = (
        F.when(F.col("unit_code").isin("10", "12", "70", "72"), F.lit(1))
        .when(F.col("unit_code").isin("11", "71"), F.lit(0.001))
        .when(F.col("unit_code").isin("13", "73"), F.lit(1000))
        .otherwise(F.lit(None).cast(DECIMAL_TYPE))
    )
    silver = silver.withColumn(
        "unit_conversion_factor_to_kg",
        unit_conversion_factor_to_kg.cast(DECIMAL_TYPE),
    )

    # 물량 계산값(kg)
    silver = silver.withColumn(
        "calculated_unit_total_quantity",
        F.col("unit_quantity")
        * F.col("trade_quantity")
        * F.col("unit_conversion_factor_to_kg"),
    )

    # 물량 품질검사. 공식이 달라도 API가 제공한 총수량이 숫자이고
    # 거래수량과 부호가 일치하면 총수량을 출하량으로 사용할 수 있다.
    formula_mismatch = F.abs(
        F.col("calculated_unit_total_quantity") - F.col("unit_total_quantity")
    ) > F.lit(TOLERANCE)
    reported_total_is_usable = reported_total_is_usable_expression()
    silver = silver.withColumn(
        "quantity_quality_flag",
        F.when(
            F.col("unit_quantity").isNull()
            | F.col("trade_quantity").isNull()
            | F.col("unit_total_quantity").isNull(),
            F.lit("INVALID_NUMERIC_VALUE"),
        )
        .when(F.col("unit_conversion_factor_to_kg").isNull(), F.lit("UNSUPPORTED_UNIT"))
        .when(
            formula_mismatch & reported_total_is_usable,
            F.lit(REPORTED_TOTAL_FORMULA_MISMATCH),
        )
        .when(formula_mismatch, F.lit(UNUSABLE_FORMULA_MISMATCH))
        .otherwise(F.lit(QUANTITY_OK)),
    )

    silver = (
        silver.withColumn(
            "quantity_is_usable",
            F.col("quantity_quality_flag").isin(
                QUANTITY_OK, REPORTED_TOTAL_FORMULA_MISMATCH
            ),
        )
        .withColumn(
            "quantity_recovered",
            F.col("quantity_quality_flag") == F.lit(REPORTED_TOTAL_FORMULA_MISMATCH),
        )
        .withColumn(
            "quantity_value_source",
            F.when(
                F.col("quantity_quality_flag") == F.lit(QUANTITY_OK),
                F.lit("FORMULA_VALIDATED_REPORTED_TOTAL"),
            )
            .when(
                F.col("quantity_quality_flag")
                == F.lit(REPORTED_TOTAL_FORMULA_MISMATCH),
                F.lit(REPORTED_UNIT_TOTAL_SOURCE),
            )
            .otherwise(F.lit("UNUSABLE")),
        )
        # AI 출하량 계산에는 재계산값이 아니라 API 원본 총수량을 사용한다.
        .withColumn(
            "shipment_quantity_kg",
            F.when(
                F.col("quantity_is_usable"),
                F.col("unit_total_quantity"),
            ).otherwise(F.lit(None).cast(DECIMAL_TYPE)),
        )
    )

    # 가격 계산값
    silver = silver.withColumn(
        "calculated_total_price",
        F.col("successful_bid_price") * F.col("trade_quantity"),
    )

    # 가격 계산 불일치는 삭제하지 않고 표시만 한다.
    silver = silver.withColumn(
        "price_quality_flag",
        F.when(
            F.col("successful_bid_price").isNull()
            | F.col("trade_quantity").isNull()
            | F.col("total_price").isNull(),
            F.lit("INVALID_NUMERIC_VALUE"),
        )
        .when(
            F.abs(F.col("calculated_total_price") - F.col("total_price"))
            > F.lit(TOLERANCE),
            F.lit("PRICE_FORMULA_MISMATCH"),
        )
        .otherwise(F.lit("OK")),
    )

    # 한 거래의 수정 이력을 묶는 업무 키다. 품목을 포함해야 서로 다른
    # 품목 수집 파티션에서 식별값이 우연히 같아도 합쳐지지 않는다.
    silver = silver.withColumn(
        "source_business_key",
        F.sha2(
            F.concat_ws(
                "||",
                F.coalesce(
                    F.col("collection_code"),
                    F.lit(""),
                ),
                F.coalesce(
                    F.col("settlement_date").cast("string"),
                    F.lit(""),
                ),
                F.coalesce(
                    F.col("market_code"),
                    F.lit(""),
                ),
                F.coalesce(
                    F.col("corporation_code"),
                    F.lit(""),
                ),
                F.coalesce(
                    F.col("source_statement_number"),
                    F.lit(""),
                ),
                F.coalesce(
                    F.col("auction_sequence"),
                    F.lit(""),
                ),
                F.coalesce(
                    F.col("auction_sequence_2"),
                    F.lit(""),
                ),
            ),
            256,
        ),
    )

    return silver


def select_latest_source_revisions(silver):
    """
    거래 업무 키별 최신 수정본을 선택하고 완전 동일 중복만 제거한다.

    같은 업무 키와 최신 수정시각에 서로 다른 행이 여러 개 있으면
    취소·정정 원장일 수 있으므로 모두 보존한다. 예를 들어 +700kg과
    -700kg 행을 합쳐야 실제 순물량이 0kg이 되는 경우가 이에 해당한다.
    """
    business_key_window = Window.partitionBy("source_business_key")

    latest = (
        silver.withColumn(
            "_latest_source_modified_at",
            F.max("source_modified_at").over(business_key_window),
        )
        .filter(
            F.col("source_modified_at").eqNullSafe(F.col("_latest_source_modified_at"))
        )
        .drop("_latest_source_modified_at")
    )

    return latest


def remove_exact_source_duplicates(latest_revisions):
    """최신 수정본 안에서 API가 반복 제공한 완전 동일 행만 제거한다."""
    deduplicated = latest_revisions.dropDuplicates(
        [
            "source_business_key",
            "source_payload_hash",
        ]
    )

    return deduplicated.withColumn(
        "source_row_key",
        F.sha2(
            F.concat_ws(
                "||",
                F.col("source_business_key"),
                F.col("source_payload_hash"),
            ),
            256,
        ),
    )


def main():
    args = parse_args()
    storage_level = resolve_storage_level(args.storage_level)

    spark = (
        SparkSession.builder.appName("build-auction-silver")
        .config(
            "spark.sql.session.timeZone",
            "Asia/Seoul",
        )
        .getOrCreate()
    )

    spark.sparkContext.setLogLevel("WARN")

    try:
        bronze = (
            spark.read.option(
                "multiLine",
                "true",
            )
            .option(
                "recursiveFileLookup",
                "true",
            )
            .json(args.input)
        )

        bronze_file_count = bronze.count()

        if bronze_file_count == 0:
            raise RuntimeError("읽은 Bronze JSON 파일이 없습니다.")

        expected_row_count = (
            bronze.select(
                F.sum(F.col("metadata.total_count")).alias("expected_count")
            ).first()["expected_count"]
            or 0
        )

        silver_candidates = build_silver_dataframe(bronze).persist(storage_level)

        bronze_row_count = silver_candidates.count()

        if bronze_row_count != expected_row_count:
            raise RuntimeError(
                "Bronze 메타데이터와 펼친 원본 행 수가 "
                "일치하지 않습니다: "
                f"expected={expected_row_count}, "
                f"actual={bronze_row_count}"
            )

        latest_revisions = select_latest_source_revisions(silver_candidates).persist(
            storage_level
        )
        latest_revision_row_count = latest_revisions.count()

        silver = remove_exact_source_duplicates(latest_revisions).persist(storage_level)
        silver_row_count = silver.count()

        superseded_revision_count = bronze_row_count - latest_revision_row_count
        exact_duplicate_count = latest_revision_row_count - silver_row_count
        multirow_latest_business_key_count = (
            silver.groupBy("source_business_key")
            .count()
            .filter(F.col("count") > 1)
            .count()
        )

        duplicate_key_count = (
            silver.groupBy("source_row_key").count().filter(F.col("count") > 1).count()
        )

        print()
        print("=" * 60)
        print("Spark 경매 Silver 변환 결과")
        print(
            "Bronze file count:",
            bronze_file_count,
        )
        print(
            "expected row count:",
            expected_row_count,
        )
        print(
            "Bronze raw row count:",
            bronze_row_count,
        )
        print(
            "superseded revision rows removed:",
            superseded_revision_count,
        )
        print(
            "exact duplicate rows removed:",
            exact_duplicate_count,
        )
        print(
            "Silver latest row count:",
            silver_row_count,
        )
        print(
            "latest business keys with multiple adjustment rows:",
            multirow_latest_business_key_count,
        )
        print(
            "duplicate source key count:",
            duplicate_key_count,
        )

        print()
        print("Quantity quality")
        silver.groupBy("quantity_quality_flag").count().orderBy(
            "quantity_quality_flag"
        ).show(truncate=False)

        print("Price quality")
        silver.groupBy("price_quality_flag").count().orderBy("price_quality_flag").show(
            truncate=False
        )

        if duplicate_key_count:
            raise RuntimeError("중복된 경매 원본 키가 있습니다.")

        # 같은 날짜·품목을 같은 Spark 파티션으로 모아 작은 Parquet 파일이
        # 과도하게 생성되는 것을 막는다.
        (
            silver.repartition(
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

        print(
            "Silver output:",
            args.output,
        )

        print("PASS: 경매 Bronze를 Silver Parquet으로 변환했습니다.")

    finally:
        spark.stop()


if __name__ == "__main__":
    main()
