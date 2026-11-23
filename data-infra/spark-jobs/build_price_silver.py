"""가격 Bronze를 검토 상태를 보존한 HDFS Silver Parquet으로 변환한다."""

import argparse
import json
import sys
from pathlib import Path

from pyspark.sql import SparkSession, Window
from pyspark.sql import functions as F
from pyspark.sql.types import ArrayType, StructType

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

PRICE_SILVER_VERSION = "operational_price_silver_v3"
PRICE_VARIETY_MAPPING_VERSION = "operational_price_variety_v2"
WHOLESALE_MARKET_MAPPING_VERSION = "operational_wholesale_market_v1"
PIECE_WEIGHT_POLICY_VERSION = "operational_price_piece_weight_v1"
PIECE_WEIGHT_ITEM_CODES = (
    "APPLE",
    "PEAR",
    "WATERMELON",
    "CABBAGE",
    "CABBAGE_ROUND",
    "CUCUMBER",
    "AEHOBAK",
    "ZUCCHINI",
    "RADISH",
    "PAPRIKA",
    "MELON",
    "BROCCOLI",
)

PRICE_BUSINESS_KEY_COLUMNS = (
    "exmn_ymd",
    "item_cd",
    "vrty_cd",
    "grd_cd",
    "mrkt_cd",
    "sgg_cd",
    "unit",
    "unit_sz",
    "se_cd",
)


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="HDFS Bronze prices.json")
    parser.add_argument("--operational-items", required=True)
    parser.add_argument("--city-master", required=True)
    parser.add_argument("--variety-mapping", required=True)
    parser.add_argument("--variety-exclusion", required=True)
    parser.add_argument("--wholesale-market-mapping", required=True)
    parser.add_argument("--wholesale-market-exclusion", required=True)
    parser.add_argument("--piece-weight-policy", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--mode", choices=("error", "overwrite"), default="error")
    return parser.parse_args()


def is_struct_array(document, column_name):
    """Return whether Spark inferred ``column_name`` as an array of structs.

    An empty JSON array is inferred as ``array<string>`` by Spark.  Daily price
    responses can legitimately contain rows for only one of retail/wholesale,
    so an empty source must contribute zero rows instead of being expanded with
    ``row.*``.
    """

    field = next(
        (field for field in document.schema.fields if field.name == column_name),
        None,
    )
    return bool(
        field
        and isinstance(field.dataType, ArrayType)
        and isinstance(field.dataType.elementType, StructType)
    )


def load_raw_prices(spark, path):
    document = spark.read.option("multiLine", "true").json(path)
    frames = []
    for source in ("retail", "wholesale"):
        column_name = f"{source}_rows"
        if not is_struct_array(document, column_name):
            continue
        rows = document.select(F.explode(column_name).alias("row"))
        frames.append(rows.select("row.*").withColumn("price_type", F.lit(source)))
    if not frames:
        raise RuntimeError("가격 Bronze에 소매·중도매 원본 행이 모두 없습니다.")
    combined = frames[0]
    for frame in frames[1:]:
        combined = combined.unionByName(frame, allowMissingColumns=True)
    return combined


def load_item_scope(spark, path):
    source = (
        spark.read.option("header", "true")
        .option("encoding", "UTF-8")
        .csv(path)
        .filter(F.lower(F.trim("is_active")).isin("true", "1", "yes", "y"))
    )
    item_master = source.select("item_code", "item_name").dropDuplicates(["item_code"])
    candidates = (
        source.select(
            "item_code",
            F.explode(F.split("price_item_codes", ";")).alias("price_item_cd"),
        )
        .withColumn("price_item_cd", F.trim("price_item_cd"))
        .groupBy("price_item_cd")
        .agg(
            F.sort_array(F.collect_set("item_code")).alias("candidate_item_codes"),
            F.countDistinct("item_code").alias("candidate_item_count"),
        )
        .withColumn(
            "sole_candidate_item_code",
            F.when(
                F.col("candidate_item_count") == F.lit(1),
                F.element_at("candidate_item_codes", 1),
            ),
        )
    )
    return item_master, candidates


def load_variety_references(spark, mapping_path, exclusion_path):
    common = (
        "source",
        "price_item_cd",
        "price_variety_cd",
        "item_code",
        "canonical_variety_code",
        "canonical_variety_name",
        "mapping_mode",
    )
    mappings = (
        spark.read.option("header", "true")
        .option("encoding", "UTF-8")
        .csv(mapping_path)
        .select(
            *common,
            F.lit("INCLUDED").alias("reference_status"),
            F.lit("").alias("reference_exclusion_reason"),
        )
    )
    exclusions = (
        spark.read.option("header", "true")
        .option("encoding", "UTF-8")
        .csv(exclusion_path)
        .select(
            *common,
            F.lit("EXCLUDED").alias("reference_status"),
            F.col("exclusion_reason").alias("reference_exclusion_reason"),
        )
    )
    references = mappings.unionByName(exclusions).select(
        F.col("source").alias("reference_source"),
        F.col("price_item_cd").alias("reference_item_cd"),
        F.col("price_variety_cd").alias("reference_variety_cd"),
        F.col("item_code").alias("reference_item_code"),
        "canonical_variety_code",
        "canonical_variety_name",
        "mapping_mode",
        "reference_status",
        "reference_exclusion_reason",
    )
    duplicate_count = (
        references.groupBy(
            "reference_source", "reference_item_cd", "reference_variety_cd"
        )
        .count()
        .filter(F.col("count") > F.lit(1))
        .count()
    )
    if duplicate_count:
        raise RuntimeError("가격 품종이 포함·제외 기준에 중복되어 있습니다.")
    return references


def load_location_references(spark, city_path, market_path, market_exclusion_path):
    cities = (
        spark.read.option("header", "true")
        .option("encoding", "UTF-8")
        .csv(city_path)
        .select(
            F.col("city_code").alias("target_city_code"),
            F.col("city_name").alias("target_city_name"),
        )
    )
    markets = (
        spark.read.option("header", "true")
        .option("encoding", "UTF-8")
        .csv(market_path)
        .select(
            F.col("price_market_cd").alias("mapped_price_market_cd"),
            F.col("city_code").alias("mapped_city_code"),
            F.col("city_name").alias("mapped_city_name"),
            F.col("auction_market_cd").alias("mapped_auction_market_code"),
            F.col("auction_market_name").alias("mapped_auction_market_name"),
        )
    )
    market_exclusions = (
        spark.read.option("header", "true")
        .option("encoding", "UTF-8")
        .csv(market_exclusion_path)
        .select(
            F.col("price_market_cd").alias("excluded_price_market_cd"),
            F.col("exclusion_reason").alias("market_exclusion_reason"),
        )
    )
    return cities, markets, market_exclusions


def load_piece_weight_policy(spark, path):
    """승인된 개·포기 기준만 읽고 기간 중복·잘못된 중량을 차단한다."""
    from mvp_pipeline.price_piece_weight_policy import (
        APPLIED_STATUSES,
        validate_policy_rows,
    )

    source = spark.read.option("header", "true").option("encoding", "UTF-8").csv(path)
    rows = [row.asDict() for row in source.collect()]
    validate_policy_rows(rows)
    return source.filter(F.col("status").isin(*APPLIED_STATUSES)).select(
        F.col("item_code").alias("weight_item_code"),
        F.col("source_item_code").alias("weight_source_item_code"),
        F.col("source_variety_code").alias("weight_source_variety_code"),
        F.col("original_unit").alias("weight_original_unit"),
        F.col("grade_scope").alias("weight_grade_scope"),
        F.col("valid_from_mmdd").alias("weight_from_mmdd"),
        F.col("valid_to_mmdd").alias("weight_to_mmdd"),
        F.col("grams_per_unit").cast("decimal(20,3)").alias("grams_per_unit"),
        F.col("status").alias("piece_weight_status"),
        F.col("basis").alias("piece_weight_basis"),
    )


def with_kg_price(joined):
    """12품목만 원본 가격으로 재환산하고 나머지 품목의 기존 값을 보존한다."""
    unit = F.trim(F.col("unit"))
    unit_size = F.col("unit_sz").cast("decimal(20,3)")
    original_price = F.col("exmn_dd_prc").cast("decimal(20,3)")
    mass_in_kg = (
        F.when(unit.rlike(r"^kg(?:\(.*\))?$"), unit_size)
        .when(unit == F.lit("g"), unit_size / F.lit(1000))
        .when(
            F.col("grams_per_unit").isNotNull(),
            unit_size * F.col("grams_per_unit") / F.lit(1000),
        )
    )
    recalculated_price = F.when(
        (mass_in_kg > F.lit(0)) & (original_price > F.lit(0)),
        (original_price / mass_in_kg).cast("decimal(20,3)"),
    )
    return joined.withColumn(
        "_price_won_per_kg",
        F.when(
            F.col("resolved_item_code").isin(*PIECE_WEIGHT_ITEM_CODES),
            recalculated_price,
        ).otherwise(F.col("exmn_dd_cnvs_prc").cast("decimal(20,3)")),
    )


def normalise_prices(
    raw,
    item_master,
    candidates,
    references,
    cities,
    markets,
    market_exclusions,
    piece_weights,
):
    raw_columns = sorted(column for column in raw.columns if column != "price_type")
    prepared = (
        raw.withColumn(
            "source_row_hash",
            F.sha2(F.to_json(F.struct(*[F.col(name) for name in raw_columns])), 256),
        )
        .withColumn(
            "source_business_key",
            F.sha2(
                F.concat_ws(
                    "||",
                    F.col("price_type"),
                    *[
                        F.coalesce(F.trim(F.col(name)), F.lit(""))
                        for name in PRICE_BUSINESS_KEY_COLUMNS
                    ],
                ),
                256,
            ),
        )
        .withColumn("source_modified_at", F.to_timestamp("orgnl_reg_dt"))
        .withColumn("source_item_code", F.trim(F.col("item_cd")))
        .withColumn("source_variety_code", F.trim(F.col("vrty_cd")))
        .withColumn("source_market_code", F.trim(F.col("mrkt_cd")))
        .withColumn("source_city_code", F.trim(F.col("sgg_cd")))
    )
    raw_row_count = prepared.count()
    revision_window = Window.partitionBy("price_type", "source_business_key")
    latest_revisions = (
        prepared.withColumn(
            "_latest_source_modified_at",
            F.max("source_modified_at").over(revision_window),
        )
        .filter(
            F.col("source_modified_at").eqNullSafe(F.col("_latest_source_modified_at"))
        )
        .drop("_latest_source_modified_at")
    )
    latest_revision_row_count = latest_revisions.count()
    superseded_revision_rows_removed = raw_row_count - latest_revision_row_count
    deduplicated = latest_revisions.dropDuplicates(["price_type", "source_row_hash"])
    exact_duplicate_rows_removed = latest_revision_row_count - deduplicated.count()
    scoped = deduplicated.join(
        F.broadcast(candidates),
        deduplicated.source_item_code == candidates.price_item_cd,
        "inner",
    )
    scoped_row_count = scoped.count()
    product_grade = scoped.filter(F.trim(F.col("grd_nm")) == F.lit("상품"))
    non_product_grade_rows_excluded = scoped_row_count - product_grade.count()
    joined = (
        product_grade.join(
            F.broadcast(references),
            (product_grade.price_type == references.reference_source)
            & (product_grade.source_item_code == references.reference_item_cd)
            & (product_grade.source_variety_code == references.reference_variety_cd),
            "left",
        )
        .withColumn(
            "resolved_item_code",
            F.coalesce("reference_item_code", "sole_candidate_item_code"),
        )
        .join(
            F.broadcast(item_master),
            F.col("resolved_item_code") == item_master.item_code,
            "left",
        )
        .join(
            F.broadcast(cities),
            F.col("source_city_code") == cities.target_city_code,
            "left",
        )
        .join(
            F.broadcast(markets),
            F.col("source_market_code") == markets.mapped_price_market_cd,
            "left",
        )
        .join(
            F.broadcast(market_exclusions),
            F.col("source_market_code") == market_exclusions.excluded_price_market_cd,
            "left",
        )
    )
    joined = joined.join(
        F.broadcast(piece_weights),
        (F.col("resolved_item_code") == F.col("weight_item_code"))
        & (F.col("source_item_code") == F.col("weight_source_item_code"))
        & (F.col("source_variety_code") == F.col("weight_source_variety_code"))
        & (F.trim(F.col("unit")) == F.col("weight_original_unit"))
        & (F.trim(F.col("grd_nm")) == F.col("weight_grade_scope"))
        & (
            F.date_format(F.to_date("exmn_ymd", "yyyyMMdd"), "MMdd")
            >= F.col("weight_from_mmdd")
        )
        & (
            F.date_format(F.to_date("exmn_ymd", "yyyyMMdd"), "MMdd")
            <= F.col("weight_to_mmdd")
        ),
        "left",
    )
    joined = with_kg_price(joined)
    variety_status = F.coalesce("reference_status", F.lit("UNREVIEWED"))
    market_status = (
        F.when(
            F.col("price_type") == F.lit("retail"),
            F.when(
                F.col("target_city_code").isNotNull(), F.lit("TARGET_CITY")
            ).otherwise(F.lit("NON_TARGET_CITY")),
        )
        .when(
            F.col("mapped_price_market_cd").isNotNull(),
            F.lit("MAPPED"),
        )
        .when(
            F.col("excluded_price_market_cd").isNotNull(),
            F.lit("EXCLUDED"),
        )
        .otherwise(F.lit("UNMAPPED"))
    )
    quality_flag = F.when(
        F.col("_price_won_per_kg").isNull(),
        F.lit("MISSING_KG_PRICE"),
    ).otherwise(F.lit("OK"))
    eligibility = (
        F.when(F.col("resolved_item_code").isNull(), F.lit("AMBIGUOUS_ITEM"))
        .when(variety_status == F.lit("EXCLUDED"), F.lit("EXCLUDED_VARIETY"))
        .when(variety_status != F.lit("INCLUDED"), F.lit("UNREVIEWED_VARIETY"))
        .when(
            F.col("mapping_mode") == F.lit("price_only_pending_weight"),
            F.lit("PENDING_WEIGHT_CROSSWALK"),
        )
        .when(
            (F.col("price_type") == F.lit("retail"))
            & (market_status != F.lit("TARGET_CITY")),
            F.lit("RETAIL_NON_TARGET_CITY"),
        )
        .when(
            (F.col("price_type") == F.lit("wholesale"))
            & (market_status == F.lit("EXCLUDED")),
            F.lit("WHOLESALE_EXCLUDED_MARKET"),
        )
        .when(
            (F.col("price_type") == F.lit("wholesale"))
            & (market_status == F.lit("UNMAPPED")),
            F.lit("WHOLESALE_UNMAPPED_MARKET"),
        )
        .when(quality_flag != F.lit("OK"), quality_flag)
        .otherwise(F.lit("ELIGIBLE"))
    )
    silver = joined.select(
        F.to_date("exmn_ymd", "yyyyMMdd").alias("date"),
        "price_type",
        F.col("resolved_item_code").alias("item_code"),
        "item_name",
        "canonical_variety_code",
        "canonical_variety_name",
        "mapping_mode",
        F.when(F.col("price_type") == F.lit("retail"), F.col("target_city_code"))
        .otherwise(F.coalesce("mapped_city_code", "source_city_code"))
        .alias("city_code"),
        F.when(F.col("price_type") == F.lit("retail"), F.col("target_city_name"))
        .otherwise(F.coalesce("mapped_city_name", F.col("sgg_nm")))
        .alias("city_name"),
        F.col("source_market_code").alias("market_code"),
        F.col("mrkt_nm").alias("market_name"),
        "mapped_auction_market_code",
        "mapped_auction_market_name",
        F.col("grd_cd").alias("grade_code"),
        F.col("grd_nm").alias("grade_name"),
        F.col("unit").alias("original_unit"),
        F.col("unit_sz").alias("original_unit_size"),
        F.col("exmn_dd_prc").cast("decimal(20,3)").alias("original_price_won"),
        F.col("exmn_dd_cnvs_prc")
        .cast("decimal(20,3)")
        .alias("source_converted_price_won"),
        F.col("_price_won_per_kg").alias("price_won_per_kg"),
        F.col("grams_per_unit").alias("piece_grams_per_unit"),
        "piece_weight_status",
        "piece_weight_basis",
        F.lit(PIECE_WEIGHT_POLICY_VERSION).alias("piece_weight_policy_version"),
        "source_item_code",
        F.col("item_nm").alias("source_item_name"),
        "source_variety_code",
        F.col("vrty_nm").alias("source_variety_name"),
        variety_status.alias("variety_mapping_status"),
        market_status.alias("market_mapping_status"),
        eligibility.alias("silver_eligibility_status"),
        F.when(
            variety_status == F.lit("EXCLUDED"),
            F.col("reference_exclusion_reason"),
        )
        .when(market_status == F.lit("EXCLUDED"), F.col("market_exclusion_reason"))
        .when(
            F.col("mapping_mode") == F.lit("price_only_pending_weight"),
            F.lit("가격 노지·시설 구분에 대응하는 경매 물량 구분이 없음"),
        )
        .otherwise(F.lit(""))
        .alias("gold_exclusion_reason"),
        F.lit(PRICE_VARIETY_MAPPING_VERSION).alias("price_variety_mapping_version"),
        F.when(F.col("price_type") == F.lit("retail"), F.lit("source_market_only"))
        .otherwise(F.lit(WHOLESALE_MARKET_MAPPING_VERSION))
        .alias("market_mapping_version"),
        quality_flag.alias("quality_flag"),
        "source_business_key",
        "source_modified_at",
        "source_row_hash",
    )
    metrics = {
        "raw_row_count": raw_row_count,
        "superseded_revision_rows_removed": superseded_revision_rows_removed,
        "exact_duplicate_rows_removed": exact_duplicate_rows_removed,
        "scoped_row_count": scoped_row_count,
        "non_product_grade_rows_excluded": non_product_grade_rows_excluded,
    }
    return silver, metrics


def resolve_gold_readiness(
    structural_errors,
    *,
    unreviewed_variety_row_count,
    ambiguous_item_row_count,
    unmapped_wholesale_market_row_count,
    pending_weight_crosswalk_row_count,
):
    """미검토 오류와 명시적으로 보류한 품종을 구분한다."""
    unresolved_reference_row_count = (
        unreviewed_variety_row_count
        + ambiguous_item_row_count
        + unmapped_wholesale_market_row_count
    )
    gold_ready = (
        not any(structural_errors.values()) and unresolved_reference_row_count == 0
    )
    return {
        "gold_ready": gold_ready,
        "fully_gold_ready": gold_ready and pending_weight_crosswalk_row_count == 0,
        "unresolved_reference_row_count": unresolved_reference_row_count,
        "known_pending_exclusion_row_count": pending_weight_crosswalk_row_count,
        "gold_inclusion_status": "ELIGIBLE",
    }


def validation_report(silver, metrics, input_path, output_path):
    row_count = silver.count()
    status_counts = {
        row["silver_eligibility_status"]: row["count"]
        for row in silver.groupBy("silver_eligibility_status").count().collect()
    }
    source_counts = {
        row["price_type"]: row["count"]
        for row in silver.groupBy("price_type").count().collect()
    }
    duplicate_hash_count = (
        silver.groupBy("price_type", "source_row_hash")
        .count()
        .filter(F.col("count") > F.lit(1))
        .count()
    )
    duplicate_business_key_count = (
        silver.groupBy("price_type", "source_business_key")
        .count()
        .filter(F.col("count") > F.lit(1))
        .count()
    )
    missing_required_key_count = silver.filter(
        F.col("date").isNull()
        | F.col("price_type").isNull()
        | F.col("source_item_code").isNull()
        | F.col("source_variety_code").isNull()
        | F.col("source_business_key").isNull()
        | F.col("source_row_hash").isNull()
    ).count()
    invalid_source_modified_at_count = silver.filter(
        F.col("source_modified_at").isNull()
    ).count()
    unreviewed_variety_row_count = silver.filter(
        F.col("variety_mapping_status") == F.lit("UNREVIEWED")
    ).count()
    ambiguous_item_row_count = silver.filter(F.col("item_code").isNull()).count()
    unmapped_wholesale_market_row_count = silver.filter(
        (F.col("price_type") == F.lit("wholesale"))
        & (F.col("market_mapping_status") == F.lit("UNMAPPED"))
    ).count()
    pending_weight_crosswalk_row_count = silver.filter(
        F.col("mapping_mode") == F.lit("price_only_pending_weight")
    ).count()
    non_target_retail_city_row_count = silver.filter(
        (F.col("price_type") == F.lit("retail"))
        & (F.col("market_mapping_status") == F.lit("NON_TARGET_CITY"))
    ).count()
    structural_errors = {
        "duplicate_source_hash_count": duplicate_hash_count,
        "duplicate_source_business_key_count": duplicate_business_key_count,
        "missing_required_key_count": missing_required_key_count,
        "invalid_source_modified_at_count": invalid_source_modified_at_count,
        "empty_output": int(row_count == 0),
    }
    warning_row_count = silver.filter(
        (F.col("item_code").isNull())
        | (F.col("variety_mapping_status") == F.lit("UNREVIEWED"))
        | (F.col("mapping_mode") == F.lit("price_only_pending_weight"))
        | (
            (F.col("price_type") == F.lit("wholesale"))
            & (F.col("market_mapping_status") == F.lit("UNMAPPED"))
        )
    ).count()
    status = "FAIL" if any(structural_errors.values()) else "PASS"
    if status == "PASS" and warning_row_count:
        status = "PASS_WITH_WARNINGS"
    readiness = resolve_gold_readiness(
        structural_errors,
        unreviewed_variety_row_count=unreviewed_variety_row_count,
        ambiguous_item_row_count=ambiguous_item_row_count,
        unmapped_wholesale_market_row_count=unmapped_wholesale_market_row_count,
        pending_weight_crosswalk_row_count=pending_weight_crosswalk_row_count,
    )
    return {
        "status": status,
        **readiness,
        "price_silver_version": PRICE_SILVER_VERSION,
        "price_variety_mapping_version": PRICE_VARIETY_MAPPING_VERSION,
        "wholesale_market_mapping_version": WHOLESALE_MARKET_MAPPING_VERSION,
        "piece_weight_policy_version": PIECE_WEIGHT_POLICY_VERSION,
        "input": input_path,
        "output": output_path,
        **metrics,
        "output_row_count": row_count,
        "source_row_count": source_counts,
        "eligibility_status_count": status_counts,
        "unreviewed_variety_row_count": unreviewed_variety_row_count,
        "ambiguous_item_row_count": ambiguous_item_row_count,
        "unmapped_wholesale_market_row_count": (unmapped_wholesale_market_row_count),
        "pending_weight_crosswalk_row_count": pending_weight_crosswalk_row_count,
        "non_target_retail_city_row_count": non_target_retail_city_row_count,
        "warning_row_count": warning_row_count,
        "validation_errors": structural_errors,
    }


def main():
    args = parse_args()
    spark = (
        SparkSession.builder.appName("build-price-silver")
        .config("spark.sql.session.timeZone", "Asia/Seoul")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("WARN")
    try:
        raw = load_raw_prices(spark, args.input).cache()
        item_master, candidates = load_item_scope(spark, args.operational_items)
        references = load_variety_references(
            spark,
            args.variety_mapping,
            args.variety_exclusion,
        )
        cities, markets, market_exclusions = load_location_references(
            spark,
            args.city_master,
            args.wholesale_market_mapping,
            args.wholesale_market_exclusion,
        )
        piece_weights = load_piece_weight_policy(spark, args.piece_weight_policy)
        silver, metrics = normalise_prices(
            raw,
            item_master,
            candidates,
            references,
            cities,
            markets,
            market_exclusions,
            piece_weights,
        )
        silver = silver.cache()
        report = validation_report(silver, metrics, args.input, args.output)
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        if report["status"] == "FAIL":
            raise RuntimeError(
                f"가격 Silver 품질검증 실패: {report['validation_errors']}"
            )
        (
            silver.write.mode(args.mode)
            .option("compression", "snappy")
            .partitionBy("price_type")
            .parquet(args.output)
        )
        print("가격 Silver 변환 결과")
        print("raw rows:", report["raw_row_count"])
        print("scoped rows:", report["scoped_row_count"])
        print("output rows:", report["output_row_count"])
        print("eligibility:", report["eligibility_status_count"])
        print("status:", report["status"])
        print("gold ready:", report["gold_ready"])
        print("fully gold ready:", report["fully_gold_ready"])
        print("output:", args.output)
        print("report:", args.report.resolve())
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
