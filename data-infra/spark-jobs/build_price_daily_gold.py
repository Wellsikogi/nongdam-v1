"""가격 Silver와 고정 가중치로 날짜×품목 단위 가격 Gold를 만든다."""

import argparse
import csv
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from mvp_pipeline.contracts import (  # noqa: E402
    CONTRACT_VERSION,
    ITEM_MAPPING_VERSION,
    PRICE_VARIETY_MAPPING_VERSION,
    WHOLESALE_MARKET_MAPPING_VERSION,
)

DEFAULT_INPUT = "data/mvp/silver/prices"
DEFAULT_ITEM_MASTER = Path("data/mvp/gold/item_master.csv")
DEFAULT_OUTPUT = Path("data/mvp/gold/price_daily_smoke.csv")
DEFAULT_REPORT = Path("data/mvp/quality/price_daily_gold_smoke_validation.json")
PRICE_GOLD_VERSION = "mvp_price_daily_v5"
PRICE_WEIGHT_VERSION = "mvp_price_weight_v2"
TOLERANCE = 0.000001

OUTPUT_FIELDS = (
    "date",
    "item_code",
    "retail_price_mean",
    "wholesale_price_mean",
    "retail_valid_city_count",
    "retail_available_weight_min",
    "retail_mapped_variety_coverage",
    "retail_low_weight_city_count",
    "retail_price_status",
    "wholesale_available_weight",
    "wholesale_national_mapping_coverage",
    "wholesale_price_status",
    "weight_reference_start",
    "weight_reference_end",
    "price_weight_version",
    "price_weight_mode",
    "weight_history_status",
    "price_gold_version",
)


def parse_args():
    parser = argparse.ArgumentParser(description="일별 전국 가격 Gold 생성")
    # Keep this as a string. pathlib.Path normalizes ``hdfs://`` into
    # ``hdfs:/`` on Windows and makes Spark read the wrong location.
    parser.add_argument("--input", default=DEFAULT_INPUT)
    parser.add_argument(
        "--input-format",
        choices=("csv", "parquet"),
        default="csv",
        help="가격 Silver 저장 형식. 기존 로컬 산출물은 csv, HDFS 운영 Silver는 parquet",
    )
    parser.add_argument("--item-master", type=Path, default=DEFAULT_ITEM_MASTER)
    parser.add_argument(
        "--retail-weights",
        type=Path,
        required=True,
        help="mvp_price_weight_v2 이상 소매 가중치 CSV",
    )
    parser.add_argument(
        "--wholesale-weights",
        type=Path,
        required=True,
        help="mvp_price_weight_v2 이상 중도매 가중치 CSV",
    )
    parser.add_argument("--start-date", required=True, help="YYYY-MM-DD")
    parser.add_argument("--end-date", required=True, help="YYYY-MM-DD")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--min-retail-city-count", type=int, default=4)
    parser.add_argument("--min-wholesale-market-count", type=int, default=4)
    parser.add_argument("--coverage-threshold", type=float, default=0.70)
    parser.add_argument(
        "--weights-required-from",
        required=True,
        help="이 날짜부터 가중치 메타데이터를 필수로 요구, YYYY-MM-DD",
    )
    parser.add_argument(
        "--weight-mode",
        choices=("RETROSPECTIVE_MVP", "PRIOR_YEARS_PRODUCTION"),
        required=True,
        help="가중치 시간 기준. 진단용 전체기간 가중치는 RETROSPECTIVE_MVP",
    )
    parser.add_argument(
        "--seasonal-item-codes",
        nargs="*",
        default=(),
        help=(
            "소매·중도매 관측이 모두 없는 날에만 가중치 공백을 "
            "계절 미제공으로 허용할 품목코드"
        ),
    )
    return parser.parse_args()


def validate_date_range(start_value, end_value):
    try:
        start = datetime.strptime(start_value, "%Y-%m-%d").date()
        end = datetime.strptime(end_value, "%Y-%m-%d").date()
    except ValueError as error:
        raise ValueError("날짜는 YYYY-MM-DD 형식이어야 합니다.") from error
    if start > end:
        raise ValueError("start-date는 end-date보다 늦을 수 없습니다.")
    return start, end


def validate_weights_required_from(value):
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError as error:
        raise ValueError(
            "weights-required-from은 YYYY-MM-DD 형식이어야 합니다."
        ) from error


def resolve_weight_paths(path):
    """운영 규칙에 맞는 연도별 가중치 CSV만 선택한다."""
    path = Path(path)
    if path.is_file():
        return [str(path)]
    if not path.is_dir():
        raise FileNotFoundError(f"가격 가중치 경로가 없습니다: {path}")
    paths = sorted(path.glob("price_weights_target_year=[0-9][0-9][0-9][0-9].csv"))
    if not paths:
        raise FileNotFoundError(f"연도별 가격 가중치 CSV가 없습니다: {path}")
    return [str(candidate) for candidate in paths]


def load_local_csvs_on_driver(spark, paths):
    """Spark 워커와 공유되지 않는 작은 기준 CSV를 드라이버에서 읽는다."""
    fieldnames = None
    rows = []
    for source_path in paths:
        with Path(source_path).open(encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file)
            current_fields = tuple(reader.fieldnames or ())
            if not current_fields:
                raise RuntimeError(f"CSV 헤더가 없습니다: {source_path}")
            if fieldnames is None:
                fieldnames = current_fields
            elif current_fields != fieldnames:
                raise RuntimeError(f"가중치 CSV 헤더가 서로 다릅니다: {source_path}")
            rows.extend(
                tuple(row.get(field) or None for field in fieldnames) for row in reader
            )
    if not rows or fieldnames is None:
        raise RuntimeError("읽을 기준 CSV 행이 없습니다.")
    schema = ", ".join(f"`{field}` string" for field in fieldnames)
    return spark.createDataFrame(rows, schema)


def load_silver(spark, path, start, end, input_format="csv"):
    reader = spark.read.option("recursiveFileLookup", "true")
    if input_format == "csv":
        source = (
            reader.option("header", "true").option("encoding", "UTF-8").csv(str(path))
        )
        parsed_date = F.to_date("date", "yyyyMMdd")
    elif input_format == "parquet":
        source = reader.parquet(str(path))
        if "price_type" not in source.columns:
            source = source.withColumn(
                "price_type",
                F.regexp_extract(
                    F.input_file_name(),
                    r"[/\\]price_type=([^/\\]+)",
                    1,
                ),
            )
        parsed_date = F.col("date").cast("date")
    else:
        raise ValueError(f"지원하지 않는 가격 Silver 형식: {input_format}")
    return (
        source.withColumn("date", parsed_date)
        .withColumn("price_won_per_kg", F.col("price_won_per_kg").cast("double"))
        .filter(
            (F.col("date") >= F.lit(start.isoformat()))
            & (F.col("date") <= F.lit(end.isoformat()))
        )
    )


def load_active_items(spark, path):
    """품목 기준표에 활성 여부가 있으면 활성 품목만 Gold 격자에 포함한다."""
    with Path(path).open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    if not rows or "item_code" not in rows[0]:
        raise RuntimeError(f"품목 기준 CSV가 비었거나 item_code가 없습니다: {path}")
    active_values = {"true", "1", "yes", "y"}
    item_codes = sorted(
        {
            row["item_code"].strip()
            for row in rows
            if row["item_code"].strip()
            and (
                "is_active" not in row
                or row.get("is_active", "").strip().lower() in active_values
            )
        }
    )
    return spark.createDataFrame([(code,) for code in item_codes], "item_code string")


def load_retail_weights(spark, path):
    return load_local_csvs_on_driver(spark, resolve_weight_paths(path)).select(
        F.col("target_year").cast("int").alias("weight_year"),
        F.col("calendar_month").cast("int").alias("weight_month"),
        "item_code",
        "canonical_variety_code",
        F.col("basket_variety_weight")
        .cast("double")
        .alias("retail_basket_variety_weight"),
        F.col("mapped_variety_coverage")
        .cast("double")
        .alias("retail_mapped_variety_coverage"),
        "reference_start",
        "reference_end",
        "weight_version",
    )


def load_wholesale_weights(spark, path):
    return load_local_csvs_on_driver(spark, resolve_weight_paths(path)).select(
        F.col("target_year").cast("int").alias("weight_year"),
        F.col("calendar_month").cast("int").alias("weight_month"),
        "item_code",
        "price_market_cd",
        "canonical_variety_code",
        F.col("basket_market_variety_weight")
        .cast("double")
        .alias("wholesale_basket_market_variety_weight"),
        F.col("mapped_market_variety_coverage")
        .cast("double")
        .alias("wholesale_national_mapping_coverage"),
        "reference_start",
        "reference_end",
        "weight_version",
    )


def build_weight_metadata(retail_weights, wholesale_weights):
    """가격 유무와 무관한 월×품목 고정 가중치 기준정보를 만든다."""
    retail_metadata = retail_weights.groupBy(
        "weight_year", "weight_month", "item_code"
    ).agg(
        F.max("retail_mapped_variety_coverage").alias("retail_mapped_variety_coverage"),
        F.first("reference_start").alias("retail_weight_reference_start"),
        F.first("reference_end").alias("retail_weight_reference_end"),
        F.first("weight_version").alias("retail_price_weight_version"),
    )
    wholesale_metadata = wholesale_weights.groupBy(
        "weight_year", "weight_month", "item_code"
    ).agg(
        F.max("wholesale_national_mapping_coverage").alias(
            "wholesale_national_mapping_coverage"
        ),
        F.first("reference_start").alias("wholesale_weight_reference_start"),
        F.first("reference_end").alias("wholesale_weight_reference_end"),
        F.first("weight_version").alias("wholesale_price_weight_version"),
    )
    return (
        retail_metadata.join(
            wholesale_metadata,
            ["weight_year", "weight_month", "item_code"],
            "full",
        )
        .withColumn(
            "weight_reference_start",
            F.coalesce(
                "retail_weight_reference_start",
                "wholesale_weight_reference_start",
            ),
        )
        .withColumn(
            "weight_reference_end",
            F.coalesce(
                "retail_weight_reference_end",
                "wholesale_weight_reference_end",
            ),
        )
        .withColumn(
            "price_weight_version",
            F.coalesce(
                "retail_price_weight_version",
                "wholesale_price_weight_version",
            ),
        )
    )


def build_retail_daily(silver, weights, coverage_threshold):
    market_average = (
        silver.filter(
            (F.col("price_type") == F.lit("retail"))
            & (F.col("silver_eligibility_status") == F.lit("ELIGIBLE"))
            & (F.col("quality_flag") == F.lit("OK"))
            & F.col("price_won_per_kg").isNotNull()
        )
        .groupBy("date", "item_code", "city_code", "canonical_variety_code")
        .agg(F.avg("price_won_per_kg").alias("city_variety_price"))
        .withColumn("weight_year", F.year("date"))
        .withColumn("weight_month", F.month("date"))
    )
    joined = market_average.join(
        F.broadcast(weights),
        [
            "weight_year",
            "weight_month",
            "item_code",
            "canonical_variety_code",
        ],
        "inner",
    )
    city_price = (
        joined.groupBy("date", "item_code", "city_code")
        .agg(
            F.sum(
                F.col("city_variety_price") * F.col("retail_basket_variety_weight")
            ).alias("weighted_price_sum"),
            F.sum("retail_basket_variety_weight").alias("available_weight"),
        )
        .withColumn(
            "city_item_price",
            F.when(
                F.col("available_weight") >= F.lit(coverage_threshold),
                F.col("weighted_price_sum") / F.col("available_weight"),
            ),
        )
        .withColumn(
            "city_price_observed",
            F.when(F.col("available_weight") > F.lit(0), F.lit(1)).otherwise(F.lit(0)),
        )
    )
    return city_price.groupBy("date", "item_code").agg(
        F.avg("city_item_price").alias("retail_candidate_price"),
        F.count(F.when(F.col("city_item_price").isNotNull(), F.lit(1))).alias(
            "retail_valid_city_count"
        ),
        F.sum("city_price_observed").alias("retail_observed_city_count"),
        F.min(
            F.when(
                F.col("available_weight") >= F.lit(coverage_threshold),
                F.col("available_weight"),
            )
        ).alias("retail_available_weight_min"),
        F.sum(
            F.when(
                (F.col("available_weight") > F.lit(0))
                & (F.col("available_weight") < F.lit(coverage_threshold)),
                F.lit(1),
            ).otherwise(F.lit(0))
        ).alias("retail_low_weight_city_count"),
    )


def build_wholesale_daily(silver, weights):
    market_average = (
        silver.filter(
            (F.col("price_type") == F.lit("wholesale"))
            & (F.col("silver_eligibility_status") == F.lit("ELIGIBLE"))
            & (F.col("quality_flag") == F.lit("OK"))
            & F.col("price_won_per_kg").isNotNull()
        )
        .groupBy("date", "item_code", "market_code", "canonical_variety_code")
        .agg(F.avg("price_won_per_kg").alias("market_variety_price"))
        .withColumn("weight_year", F.year("date"))
        .withColumn("weight_month", F.month("date"))
    )
    joined = market_average.join(
        F.broadcast(weights),
        (market_average.weight_year == weights.weight_year)
        & (market_average.weight_month == weights.weight_month)
        & (market_average.item_code == weights.item_code)
        & (market_average.market_code == weights.price_market_cd)
        & (market_average.canonical_variety_code == weights.canonical_variety_code),
        "inner",
    )
    return joined.groupBy(market_average.date, market_average.item_code).agg(
        F.sum(
            F.col("market_variety_price")
            * F.col("wholesale_basket_market_variety_weight")
        ).alias("wholesale_weighted_price_sum"),
        F.sum("wholesale_basket_market_variety_weight").alias(
            "wholesale_available_weight"
        ),
    )


def build_retail_equal_weight_fallback(silver):
    """과거 가중치가 없는 기간의 소매가격을 관측된 품종·도시 동일가중치로 계산한다."""
    city_average = (
        silver.filter(
            (F.col("price_type") == F.lit("retail"))
            & (F.col("silver_eligibility_status") == F.lit("ELIGIBLE"))
            & (F.col("quality_flag") == F.lit("OK"))
            & F.col("price_won_per_kg").isNotNull()
        )
        .groupBy("date", "item_code", "city_code", "canonical_variety_code")
        .agg(F.avg("price_won_per_kg").alias("fallback_city_variety_price"))
        .groupBy("date", "item_code", "city_code")
        .agg(F.avg("fallback_city_variety_price").alias("fallback_city_price"))
    )
    return city_average.groupBy("date", "item_code").agg(
        F.avg("fallback_city_price").alias("retail_fallback_candidate_price"),
        F.count(F.lit(1)).alias("retail_fallback_valid_city_count"),
    )


def build_wholesale_equal_weight_fallback(silver):
    """과거 가중치가 없는 기간의 중도매가격을 관측된 품종·시장 동일가중치로 계산한다."""
    market_average = (
        silver.filter(
            (F.col("price_type") == F.lit("wholesale"))
            & (F.col("silver_eligibility_status") == F.lit("ELIGIBLE"))
            & (F.col("quality_flag") == F.lit("OK"))
            & F.col("price_won_per_kg").isNotNull()
        )
        .groupBy("date", "item_code", "market_code", "canonical_variety_code")
        .agg(F.avg("price_won_per_kg").alias("fallback_market_variety_price"))
        .groupBy("date", "item_code", "market_code")
        .agg(F.avg("fallback_market_variety_price").alias("fallback_market_price"))
    )
    return market_average.groupBy("date", "item_code").agg(
        F.avg("fallback_market_price").alias("wholesale_fallback_candidate_price"),
        F.count(F.lit(1)).alias("wholesale_fallback_valid_market_count"),
    )


def write_csv(path, dataframe: DataFrame):
    rows = dataframe.select(*OUTPUT_FIELDS).orderBy("date", "item_code").collect()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=OUTPUT_FIELDS)
        writer.writeheader()
        for row in rows:
            values = row.asDict()
            values["date"] = values["date"].isoformat()
            writer.writerow(values)
    return len(rows)


def main():
    args = parse_args()
    start, end = validate_date_range(args.start_date, args.end_date)
    weights_required_from = validate_weights_required_from(args.weights_required_from)
    if not 1 <= args.min_retail_city_count <= 5:
        raise ValueError("min-retail-city-count는 1~5여야 합니다.")
    if not 1 <= args.min_wholesale_market_count <= 5:
        raise ValueError("min-wholesale-market-count는 1~5여야 합니다.")
    if not 0 <= args.coverage_threshold <= 1:
        raise ValueError("coverage-threshold는 0~1이어야 합니다.")

    spark = (
        SparkSession.builder.appName("build-price-daily-gold")
        .config("spark.sql.session.timeZone", "Asia/Seoul")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("WARN")
    try:
        silver = load_silver(
            spark, args.input, start, end, input_format=args.input_format
        ).cache()
        if silver.count() == 0:
            raise RuntimeError("선택 기간의 가격 Silver가 없습니다.")
        items = load_active_items(spark, args.item_master)
        item_count = items.count()
        if item_count == 0:
            raise RuntimeError("품목 기준정보가 비어 있습니다.")
        retail_weights = load_retail_weights(spark, args.retail_weights)
        wholesale_weights = load_wholesale_weights(spark, args.wholesale_weights)
        weight_metadata = build_weight_metadata(
            retail_weights,
            wholesale_weights,
        )
        retail = build_retail_daily(silver, retail_weights, args.coverage_threshold)
        wholesale = build_wholesale_daily(silver, wholesale_weights).withColumn(
            "wholesale_candidate_price",
            F.when(
                F.col("wholesale_available_weight") > F.lit(0),
                F.col("wholesale_weighted_price_sum")
                / F.col("wholesale_available_weight"),
            ),
        )
        retail_fallback = build_retail_equal_weight_fallback(silver)
        wholesale_fallback = build_wholesale_equal_weight_fallback(silver)

        date_grid = (
            spark.sql(
                "SELECT explode(sequence("
                f"to_date('{start.isoformat()}'), to_date('{end.isoformat()}'), "
                "interval 1 day)) AS date"
            )
            .crossJoin(F.broadcast(items))
            .withColumn("weight_year", F.year("date"))
            .withColumn("weight_month", F.month("date"))
        )
        gold = (
            date_grid.join(
                F.broadcast(weight_metadata),
                ["weight_year", "weight_month", "item_code"],
                "left",
            )
            .join(retail, ["date", "item_code"], "left")
            .join(wholesale, ["date", "item_code"], "left")
            .join(retail_fallback, ["date", "item_code"], "left")
            .join(wholesale_fallback, ["date", "item_code"], "left")
            .withColumn(
                "weight_metadata_complete",
                F.coalesce(
                    F.col("weight_reference_start").isNotNull()
                    & F.col("weight_reference_end").isNotNull()
                    & F.col("price_weight_version").isNotNull()
                    & (
                        F.col("retail_mapped_variety_coverage").isNotNull()
                        | F.col("wholesale_national_mapping_coverage").isNotNull()
                    ),
                    F.lit(False),
                ),
            )
            .withColumn(
                "cold_start_fallback_allowed",
                F.col("date") < F.lit(weights_required_from.isoformat()),
            )
            .withColumn(
                "seasonal_price_unavailable",
                F.coalesce(
                    F.col("item_code").isin(*args.seasonal_item_codes)
                    & ~F.col("weight_metadata_complete")
                    & (
                        F.coalesce(F.col("retail_fallback_valid_city_count"), F.lit(0))
                        == F.lit(0)
                    )
                    & (
                        F.coalesce(
                            F.col("wholesale_fallback_valid_market_count"), F.lit(0)
                        )
                        == F.lit(0)
                    ),
                    F.lit(False),
                ),
            )
            .withColumn(
                "weight_history_status",
                F.when(
                    F.col("weight_metadata_complete"),
                    F.lit("AVAILABLE"),
                )
                .when(
                    F.col("seasonal_price_unavailable"),
                    F.lit("SEASONAL_PRICE_UNAVAILABLE"),
                )
                .otherwise(F.lit("NO_PRIOR_WEIGHT_HISTORY")),
            )
            .withColumn(
                "retail_valid_city_count",
                F.when(
                    F.col("weight_metadata_complete"),
                    F.coalesce(F.col("retail_valid_city_count"), F.lit(0)),
                ).otherwise(
                    F.coalesce(F.col("retail_fallback_valid_city_count"), F.lit(0))
                ),
            )
            .withColumn(
                "retail_low_weight_city_count",
                F.coalesce(F.col("retail_low_weight_city_count"), F.lit(0)),
            )
            .withColumn(
                "retail_observed_city_count",
                F.coalesce(F.col("retail_observed_city_count"), F.lit(0)),
            )
            .withColumn(
                "retail_price_status",
                F.when(
                    F.col("seasonal_price_unavailable"),
                    F.lit("SEASONAL_PRICE_UNAVAILABLE"),
                )
                .when(
                    ~F.col("weight_metadata_complete")
                    & F.col("cold_start_fallback_allowed")
                    & (
                        F.col("retail_fallback_valid_city_count")
                        >= F.lit(args.min_retail_city_count)
                    ),
                    F.lit("FALLBACK_EQUAL_WEIGHT_COMPLETE"),
                )
                .when(
                    ~F.col("weight_metadata_complete"),
                    F.lit("NO_PRIOR_WEIGHT_HISTORY"),
                )
                .when(
                    F.col("retail_observed_city_count")
                    < F.lit(args.min_retail_city_count),
                    F.lit("INSUFFICIENT_CITIES"),
                )
                .when(
                    F.col("retail_valid_city_count")
                    < F.lit(args.min_retail_city_count),
                    F.lit("LOW_WEIGHT_COVERAGE"),
                )
                .otherwise(F.lit("COMPLETE")),
            )
            .withColumn(
                "retail_price_mean",
                F.when(
                    ~F.col("weight_metadata_complete")
                    & F.col("cold_start_fallback_allowed")
                    & (
                        F.col("retail_fallback_valid_city_count")
                        >= F.lit(args.min_retail_city_count)
                    ),
                    F.col("retail_fallback_candidate_price"),
                ).when(
                    (
                        F.col("retail_valid_city_count")
                        >= F.lit(args.min_retail_city_count)
                    ),
                    F.col("retail_candidate_price"),
                ),
            )
            .withColumn(
                "wholesale_price_status",
                F.when(
                    F.col("seasonal_price_unavailable"),
                    F.lit("SEASONAL_PRICE_UNAVAILABLE"),
                )
                .when(
                    ~F.col("weight_metadata_complete")
                    & F.col("cold_start_fallback_allowed")
                    & (
                        F.col("wholesale_fallback_valid_market_count")
                        >= F.lit(args.min_wholesale_market_count)
                    ),
                    F.lit("FALLBACK_EQUAL_WEIGHT_COMPLETE"),
                )
                .when(
                    ~F.col("weight_metadata_complete"),
                    F.lit("NO_PRIOR_WEIGHT_HISTORY"),
                )
                .when(
                    F.col("wholesale_available_weight").isNull()
                    | (F.col("wholesale_available_weight") <= F.lit(0)),
                    F.lit("MISSING"),
                )
                .when(
                    F.col("wholesale_available_weight")
                    < F.lit(args.coverage_threshold),
                    F.lit("LOW_WEIGHT_COVERAGE"),
                )
                .otherwise(F.lit("COMPLETE")),
            )
            .withColumn(
                "wholesale_price_mean",
                F.when(
                    ~F.col("weight_metadata_complete")
                    & F.col("cold_start_fallback_allowed")
                    & (
                        F.col("wholesale_fallback_valid_market_count")
                        >= F.lit(args.min_wholesale_market_count)
                    ),
                    F.col("wholesale_fallback_candidate_price"),
                ).when(
                    F.col("wholesale_available_weight")
                    >= F.lit(args.coverage_threshold),
                    F.col("wholesale_candidate_price"),
                ),
            )
            .withColumn(
                "price_weight_mode",
                F.when(
                    F.col("weight_metadata_complete"),
                    F.lit(args.weight_mode),
                )
                .when(
                    F.col("seasonal_price_unavailable"),
                    F.lit("SEASONAL_PRICE_UNAVAILABLE"),
                )
                .when(
                    (F.col("retail_price_status") == "FALLBACK_EQUAL_WEIGHT_COMPLETE")
                    | (
                        F.col("wholesale_price_status")
                        == "FALLBACK_EQUAL_WEIGHT_COMPLETE"
                    ),
                    F.lit("EQUAL_WEIGHT_COLD_START"),
                )
                .otherwise(F.lit("NO_PRIOR_WEIGHT_HISTORY")),
            )
            .withColumn("price_gold_version", F.lit(PRICE_GOLD_VERSION))
            .cache()
        )

        expected_rows = (end - start).days + 1
        expected_rows *= item_count
        row_count = gold.count()
        duplicate_count = (
            gold.groupBy("date", "item_code").count().filter(F.col("count") > 1).count()
        )
        invalid_price_count = gold.filter(
            (F.col("retail_price_mean") < F.lit(0))
            | (F.col("wholesale_price_mean") < F.lit(0))
        ).count()
        invalid_weight_count = gold.filter(
            (F.col("retail_available_weight_min") > F.lit(1 + TOLERANCE))
            | (F.col("wholesale_available_weight") > F.lit(1 + TOLERANCE))
        ).count()
        version_mismatch_count = gold.filter(
            F.col("retail_price_weight_version").isNotNull()
            & F.col("wholesale_price_weight_version").isNotNull()
            & (
                F.col("retail_price_weight_version")
                != F.col("wholesale_price_weight_version")
            )
        ).count()
        unexpected_weight_version_count = gold.filter(
            F.col("price_weight_version").isNotNull()
            & (F.col("price_weight_version") != F.lit(PRICE_WEIGHT_VERSION))
        ).count()
        future_or_same_year_reference_count = gold.filter(
            F.to_date("weight_reference_end") >= F.trunc(F.col("date"), "year")
        ).count()
        invalid_reference_range_count = gold.filter(
            F.to_date("weight_reference_start") > F.to_date("weight_reference_end")
        ).count()
        missing_weight_metadata_row_count = gold.filter(
            (F.col("date") >= F.lit(weights_required_from.isoformat()))
            & ~F.col("weight_metadata_complete")
            & ~F.col("seasonal_price_unavailable")
        ).count()
        seasonal_price_unavailable_row_count = gold.filter(
            F.col("seasonal_price_unavailable")
        ).count()
        no_prior_weight_history_row_count = gold.filter(
            F.col("weight_history_status") == F.lit("NO_PRIOR_WEIGHT_HISTORY")
        ).count()
        fallback_retail_row_count = gold.filter(
            F.col("retail_price_status") == F.lit("FALLBACK_EQUAL_WEIGHT_COMPLETE")
        ).count()
        fallback_wholesale_row_count = gold.filter(
            F.col("wholesale_price_status") == F.lit("FALLBACK_EQUAL_WEIGHT_COMPLETE")
        ).count()
        invalid_retail_status_price_count = gold.filter(
            ~F.col("retail_price_status").isin(
                "COMPLETE", "FALLBACK_EQUAL_WEIGHT_COMPLETE"
            )
            & F.col("retail_price_mean").isNotNull()
        ).count()
        invalid_wholesale_status_price_count = gold.filter(
            ~F.col("wholesale_price_status").isin(
                "COMPLETE", "FALLBACK_EQUAL_WEIGHT_COMPLETE"
            )
            & F.col("wholesale_price_mean").isNotNull()
        ).count()
        null_complete_retail_price_count = gold.filter(
            F.col("retail_price_status").isin(
                "COMPLETE", "FALLBACK_EQUAL_WEIGHT_COMPLETE"
            )
            & F.col("retail_price_mean").isNull()
        ).count()
        null_complete_wholesale_price_count = gold.filter(
            F.col("wholesale_price_status").isin(
                "COMPLETE", "FALLBACK_EQUAL_WEIGHT_COMPLETE"
            )
            & F.col("wholesale_price_mean").isNull()
        ).count()
        invalid_fallback_mode_count = gold.filter(
            (
                (
                    F.col("retail_price_status")
                    == F.lit("FALLBACK_EQUAL_WEIGHT_COMPLETE")
                )
                | (
                    F.col("wholesale_price_status")
                    == F.lit("FALLBACK_EQUAL_WEIGHT_COMPLETE")
                )
            )
            & (F.col("price_weight_mode") != F.lit("EQUAL_WEIGHT_COLD_START"))
        ).count()
        invalid_weighted_mode_count = gold.filter(
            F.col("weight_metadata_complete")
            & (F.col("price_weight_mode") != F.lit(args.weight_mode))
        ).count()
        fallback_with_weight_metadata_count = gold.filter(
            (
                (
                    F.col("retail_price_status")
                    == F.lit("FALLBACK_EQUAL_WEIGHT_COMPLETE")
                )
                | (
                    F.col("wholesale_price_status")
                    == F.lit("FALLBACK_EQUAL_WEIGHT_COMPLETE")
                )
            )
            & (
                F.col("weight_reference_start").isNotNull()
                | F.col("weight_reference_end").isNotNull()
                | F.col("price_weight_version").isNotNull()
            )
        ).count()
        retail_price_missing_count = gold.filter(
            F.col("retail_price_mean").isNull()
        ).count()
        wholesale_price_missing_count = gold.filter(
            F.col("wholesale_price_mean").isNull()
        ).count()
        status_counts = {
            "retail": {
                row["retail_price_status"]: row["count"]
                for row in gold.groupBy("retail_price_status").count().collect()
            },
            "wholesale": {
                row["wholesale_price_status"]: row["count"]
                for row in gold.groupBy("wholesale_price_status").count().collect()
            },
        }
        low_national_coverage_complete_counts = {
            "retail": gold.filter(
                (F.col("retail_price_status") == F.lit("COMPLETE"))
                & (
                    F.col("retail_mapped_variety_coverage")
                    < F.lit(args.coverage_threshold)
                )
            ).count(),
            "wholesale": gold.filter(
                (F.col("wholesale_price_status") == F.lit("COMPLETE"))
                & (
                    F.col("wholesale_national_mapping_coverage")
                    < F.lit(args.coverage_threshold)
                )
            ).count(),
        }
        validation_errors = {
            "row_count_mismatch": row_count != expected_rows,
            "duplicate_key_count": duplicate_count,
            "negative_price_count": invalid_price_count,
            "invalid_available_weight_count": invalid_weight_count,
            "retail_wholesale_weight_version_mismatch_count": version_mismatch_count,
            "unexpected_price_weight_version_count": (unexpected_weight_version_count),
            "future_or_same_year_reference_count": (
                future_or_same_year_reference_count
            ),
            "invalid_reference_range_count": invalid_reference_range_count,
            "invalid_fallback_mode_count": invalid_fallback_mode_count,
            "invalid_weighted_mode_count": invalid_weighted_mode_count,
            "fallback_with_weight_metadata_count": (
                fallback_with_weight_metadata_count
            ),
            "invalid_retail_status_price_count": invalid_retail_status_price_count,
            "invalid_wholesale_status_price_count": (
                invalid_wholesale_status_price_count
            ),
            "null_complete_retail_price_count": null_complete_retail_price_count,
            "null_complete_wholesale_price_count": (
                null_complete_wholesale_price_count
            ),
        }
        report = {
            "status": "FAIL" if any(validation_errors.values()) else "PASS",
            "generated_at": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(
                timespec="seconds"
            ),
            "input": str(args.input),
            "output": str(args.output),
            "start_date": args.start_date,
            "end_date": args.end_date,
            "expected_row_count": expected_rows,
            "actual_row_count": row_count,
            "min_retail_city_count": args.min_retail_city_count,
            "min_wholesale_market_count": args.min_wholesale_market_count,
            "daily_available_weight_threshold": args.coverage_threshold,
            "weights_required_from": args.weights_required_from,
            "missing_weight_metadata_row_count": (missing_weight_metadata_row_count),
            "no_prior_weight_history_row_count": (no_prior_weight_history_row_count),
            "seasonal_item_codes": sorted(set(args.seasonal_item_codes)),
            "seasonal_price_unavailable_row_count": (
                seasonal_price_unavailable_row_count
            ),
            "cold_start_fallback_row_counts": {
                "retail": fallback_retail_row_count,
                "wholesale": fallback_wholesale_row_count,
            },
            "national_mapping_coverage_role": "METADATA_ONLY",
            "price_weight_mode": args.weight_mode,
            "price_gold_version": PRICE_GOLD_VERSION,
            "versions": {
                "data_contract_version": CONTRACT_VERSION,
                "item_mapping_version": ITEM_MAPPING_VERSION,
                "price_variety_mapping_version": PRICE_VARIETY_MAPPING_VERSION,
                "wholesale_market_mapping_version": (WHOLESALE_MARKET_MAPPING_VERSION),
                "price_weight_version": PRICE_WEIGHT_VERSION,
                "price_gold_version": PRICE_GOLD_VERSION,
            },
            "missing_value_counts": {
                "retail_price_mean": retail_price_missing_count,
                "wholesale_price_mean": wholesale_price_missing_count,
            },
            "missing_value_rates": {
                "retail_price_mean": retail_price_missing_count / row_count,
                "wholesale_price_mean": wholesale_price_missing_count / row_count,
            },
            "status_counts": status_counts,
            "complete_rows_below_national_mapping_coverage": (
                low_national_coverage_complete_counts
            ),
            "validation_errors": validation_errors,
        }
        args.report.parent.mkdir(parents=True, exist_ok=True)
        if report["status"] == "FAIL":
            args.report.write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            raise RuntimeError(f"가격 Gold 검증 실패: {validation_errors}")
        written_row_count = write_csv(args.output, gold)
        report["artifact"] = {
            "path": str(args.output),
            "row_count": written_row_count,
            "byte_size": args.output.stat().st_size,
            "sha256": hashlib.sha256(args.output.read_bytes()).hexdigest(),
        }
        args.report.write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print("일별 전국 가격 Gold")
        print("date range:", args.start_date, "~", args.end_date)
        print("row count:", row_count)
        print("retail status:", status_counts["retail"])
        print("wholesale status:", status_counts["wholesale"])
        print("output:", args.output.resolve())
        print("report:", args.report.resolve())
        print("PASS: 날짜×품목 가격 Gold를 생성했습니다.")
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
