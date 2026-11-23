"""경매 반입량으로 가격 Gold용 월별 품종·시장 가중치 기준표를 만든다."""

import argparse
import csv
import json
import sys
from datetime import datetime
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from mvp_pipeline.auction_quantity import (  # noqa: E402
    normalize_enriched_quantity,
)
from mvp_pipeline.price_reference import (  # noqa: E402
    DEFAULT_PRICE_CITY_MASTER,
    DEFAULT_PRICE_VARIETY_EXCLUSION,
    DEFAULT_PRICE_VARIETY_MAPPING,
    DEFAULT_WHOLESALE_MARKET_MAPPING,
    load_price_references,
)
from mvp_pipeline.reference_data import (  # noqa: E402
    DEFAULT_ITEM_SOURCE_MAPPING,
    load_operational_item_scope,
    read_csv_rows,
)

DEFAULT_INPUT = Path("data/mvp/silver/auction_trades_enriched")
DEFAULT_RETAIL_OUTPUT = Path("data/mvp/reference/retail_variety_month_weights.csv")
DEFAULT_WHOLESALE_OUTPUT = Path(
    "data/mvp/reference/wholesale_market_variety_month_weights.csv"
)
DEFAULT_REPORT = Path("data/mvp/quality/price_monthly_weights_validation.json")
DEFAULT_OPERATIONAL_REFERENCE_ROOT = Path("data/mvp/reference/operational_price")
WEIGHT_VERSION = "mvp_price_weight_v2"
TOLERANCE = 0.000001
WEIGHTABLE_MAPPING_MODES = {
    "item_level",
    "representative_variety",
    "exact_variety",
    "grouped_exact_variety",
}

RETAIL_FIELDS = (
    "target_year",
    "calendar_month",
    "item_code",
    "canonical_variety_code",
    "canonical_variety_name",
    "mapping_mode",
    "reference_quantity_kg",
    "mapped_variety_quantity_kg",
    "national_item_quantity_kg",
    "national_variety_weight",
    "basket_variety_weight",
    "mapped_variety_coverage",
    "reference_start",
    "reference_end",
    "weight_version",
)
WHOLESALE_FIELDS = (
    "target_year",
    "calendar_month",
    "item_code",
    "price_market_cd",
    "price_market_name",
    "auction_market_cd",
    "auction_market_name",
    "canonical_variety_code",
    "canonical_variety_name",
    "mapping_mode",
    "reference_quantity_kg",
    "mapped_market_variety_quantity_kg",
    "national_item_quantity_kg",
    "national_market_variety_weight",
    "basket_market_variety_weight",
    "mapped_market_variety_coverage",
    "reference_start",
    "reference_end",
    "weight_version",
)


def parse_args():
    parser = argparse.ArgumentParser(description="가격용 월별 고정 가중치 생성")
    parser.add_argument(
        "--input",
        default=str(DEFAULT_INPUT),
        help="로컬 경로 또는 hdfs:// URI인 경매 Enriched Silver",
    )
    parser.add_argument("--reference-start", required=True, help="YYYY-MM-DD")
    parser.add_argument("--reference-end", required=True, help="YYYY-MM-DD")
    parser.add_argument(
        "--target-year",
        type=int,
        required=True,
        help="생성한 가중치를 적용할 연도",
    )
    parser.add_argument("--item-config", type=Path, default=DEFAULT_ITEM_SOURCE_MAPPING)
    parser.add_argument(
        "--operational-items",
        type=Path,
        help=(
            "36종 운영 품목 CSV. 지정하면 기존 MVP item-config 대신 운영 가격 "
            "기준표를 읽습니다."
        ),
    )
    parser.add_argument(
        "--operational-reference-root",
        type=Path,
        default=DEFAULT_OPERATIONAL_REFERENCE_ROOT,
    )
    parser.add_argument("--city-master", type=Path, default=DEFAULT_PRICE_CITY_MASTER)
    parser.add_argument(
        "--variety-mapping", type=Path, default=DEFAULT_PRICE_VARIETY_MAPPING
    )
    parser.add_argument(
        "--variety-exclusion", type=Path, default=DEFAULT_PRICE_VARIETY_EXCLUSION
    )
    parser.add_argument(
        "--wholesale-market-mapping",
        type=Path,
        default=DEFAULT_WHOLESALE_MARKET_MAPPING,
    )
    parser.add_argument("--retail-output", type=Path, default=DEFAULT_RETAIL_OUTPUT)
    parser.add_argument(
        "--wholesale-output", type=Path, default=DEFAULT_WHOLESALE_OUTPUT
    )
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--weight-version", default=WEIGHT_VERSION)
    parser.add_argument(
        "--coverage-threshold",
        type=float,
        default=0.70,
        help="참고 보고서에서 낮은 전국 매핑 커버리지를 표시할 기준",
    )
    parser.add_argument(
        "--require-complete-reference-window",
        action="store_true",
        help="참조기간의 달이 하나라도 입력에서 빠지면 실패",
    )
    return parser.parse_args()


def validate_reference_window(start_value, end_value):
    try:
        start = datetime.strptime(start_value, "%Y-%m-%d").date()
        end = datetime.strptime(end_value, "%Y-%m-%d").date()
    except ValueError as error:
        raise ValueError("reference 기간은 YYYY-MM-DD 형식이어야 합니다.") from error
    if start > end:
        raise ValueError("reference-start는 reference-end보다 늦을 수 없습니다.")
    return start, end


def validate_production_reference_window(start, end, target_year, lookback_years=3):
    if target_year < 1900:
        raise ValueError("target-year가 올바르지 않습니다.")
    latest_allowed = datetime.strptime(f"{target_year - 1}-12-31", "%Y-%m-%d").date()
    earliest_allowed = datetime.strptime(
        f"{target_year - lookback_years}-01-01", "%Y-%m-%d"
    ).date()
    if end != latest_allowed:
        raise ValueError(
            "reference-end는 target-year 직전 완료 연도의 12월 31일이어야 합니다."
        )
    if start < earliest_allowed:
        raise ValueError("가중치 참조기간은 이전 3개년을 초과할 수 없습니다.")


def expected_reference_months(start, end):
    months = []
    current_year, current_month = start.year, start.month
    while (current_year, current_month) <= (end.year, end.month):
        months.append(f"{current_year:04d}-{current_month:02d}")
        if current_month == 12:
            current_year += 1
            current_month = 1
        else:
            current_month += 1
    return months


def expand_mapping_rows(rows, source, mapping_modes):
    """여러 경매 소분류를 가리키는 가격 품종을 Spark 조인 행으로 펼친다."""
    if isinstance(mapping_modes, str):
        mapping_modes = {mapping_modes}
    else:
        mapping_modes = set(mapping_modes)

    selected = []
    for source_row in rows:
        if source_row["source"] != source:
            continue
        if source_row["mapping_mode"] not in mapping_modes:
            continue
        small_codes = [source_row.get("auction_sclsf_cd", "")]
        if source_row["mapping_mode"] == "grouped_exact_variety":
            small_codes = [
                value.strip()
                for value in source_row.get("auction_sclsf_cd", "").split(";")
                if value.strip()
            ]
        for small_code in small_codes:
            row = dict(source_row)
            row["auction_sclsf_cd"] = small_code
            selected.append(row)
    return selected


def mapping_frame(spark, rows, source, mapping_modes):
    selected = expand_mapping_rows(rows, source, mapping_modes)
    if not selected:
        return None
    columns = (
        "item_code",
        "canonical_variety_code",
        "canonical_variety_name",
        "mapping_mode",
        "auction_lclsf_cd",
        "auction_mclsf_cd",
        "auction_sclsf_cd",
    )
    return spark.createDataFrame(
        [{column: row.get(column, "") for column in columns} for row in selected]
    ).dropDuplicates(list(columns))


def load_weight_references(args):
    """기존 4품목 또는 36종 운영 기준표를 같은 내부 구조로 읽는다."""
    if args.operational_items is None:
        return load_price_references(
            item_config=args.item_config,
            city_master=args.city_master,
            variety_mapping=args.variety_mapping,
            variety_exclusion=args.variety_exclusion,
            wholesale_market_mapping=args.wholesale_market_mapping,
        )

    root = args.operational_reference_root
    items = load_operational_item_scope(args.operational_items)
    varieties = read_csv_rows(root / "price_variety_mapping.csv")
    markets = read_csv_rows(root / "wholesale_market_mapping.csv")
    if not varieties:
        raise RuntimeError("운영 가격 품종 매핑 기준표가 비어 있습니다.")
    if not markets:
        raise RuntimeError("운영 중도매시장 매핑 기준표가 비어 있습니다.")
    return {
        "items": items,
        "varieties": varieties,
        "markets": markets,
    }


def summarize_weightability(references):
    item_codes = {row["item_code"] for row in references["items"]}
    weightable_pairs = {
        (row["item_code"], row["source"])
        for row in references["varieties"]
        if row["mapping_mode"] in WEIGHTABLE_MAPPING_MODES
    }
    expected_pairs = {
        (item_code, source)
        for item_code in item_codes
        for source in ("retail", "wholesale")
    }
    pending = sorted(
        {
            (row["item_code"], row["source"])
            for row in references["varieties"]
            if row["mapping_mode"] == "price_only_pending_weight"
        }
    )
    return {
        "weightable_item_sources": sorted(weightable_pairs),
        "unweightable_item_sources": sorted(expected_pairs - weightable_pairs),
        "pending_weight_item_sources": pending,
    }


def add_reference_metadata(dataframe, args):
    return (
        dataframe.withColumn("target_year", F.lit(args.target_year))
        .withColumn("reference_start", F.lit(args.reference_start))
        .withColumn("reference_end", F.lit(args.reference_end))
        .withColumn("weight_version", F.lit(args.weight_version))
    )


def build_retail_weights(source, national, references, spark, args):
    outputs = []
    exact = mapping_frame(
        spark,
        references["varieties"],
        "retail",
        {"exact_variety", "grouped_exact_variety"},
    )
    if exact is not None:
        mapped = source.join(
            F.broadcast(exact),
            (source.item_code == exact.item_code)
            & (source.large_class_code == exact.auction_lclsf_cd)
            & (source.middle_class_code == exact.auction_mclsf_cd)
            & (source.small_class_code == exact.auction_sclsf_cd),
            "inner",
        )
        outputs.append(
            mapped.groupBy(
                "calendar_month",
                exact.item_code,
                "canonical_variety_code",
                "canonical_variety_name",
                "mapping_mode",
            ).agg(F.sum("quantity_kg").alias("reference_quantity_kg"))
        )

    item_level = mapping_frame(
        spark,
        references["varieties"],
        "retail",
        {"item_level", "representative_variety"},
    )
    if item_level is not None:
        outputs.append(
            national.join(
                F.broadcast(
                    item_level.select(
                        "item_code",
                        "canonical_variety_code",
                        "canonical_variety_name",
                        "mapping_mode",
                    )
                ),
                "item_code",
                "inner",
            ).select(
                "calendar_month",
                "item_code",
                "canonical_variety_code",
                "canonical_variety_name",
                "mapping_mode",
                F.col("national_item_quantity_kg").alias("reference_quantity_kg"),
            )
        )

    retail = outputs[0]
    for dataframe in outputs[1:]:
        retail = retail.unionByName(dataframe)
    totals = retail.groupBy("calendar_month", "item_code").agg(
        F.sum("reference_quantity_kg").alias("mapped_variety_quantity_kg")
    )
    retail = (
        retail.join(totals, ["calendar_month", "item_code"], "inner")
        .join(national, ["calendar_month", "item_code"], "inner")
        .withColumn(
            "national_variety_weight",
            F.col("reference_quantity_kg") / F.col("national_item_quantity_kg"),
        )
        .withColumn(
            "basket_variety_weight",
            F.col("reference_quantity_kg") / F.col("mapped_variety_quantity_kg"),
        )
        .withColumn(
            "mapped_variety_coverage",
            F.col("mapped_variety_quantity_kg") / F.col("national_item_quantity_kg"),
        )
    )
    return add_reference_metadata(retail, args)


def build_wholesale_weights(source, national, references, spark, args):
    markets = spark.createDataFrame(references["markets"]).select(
        "price_market_cd",
        "price_market_name",
        F.col("auction_market_cd").alias("mapped_auction_market_cd"),
        "auction_market_name",
    )
    market_source = source.join(
        F.broadcast(markets),
        source.market_code == markets.mapped_auction_market_cd,
        "inner",
    )
    outputs = []
    exact = mapping_frame(
        spark,
        references["varieties"],
        "wholesale",
        {"exact_variety", "grouped_exact_variety"},
    )
    if exact is not None:
        mapped = market_source.join(
            F.broadcast(exact),
            (market_source.item_code == exact.item_code)
            & (market_source.large_class_code == exact.auction_lclsf_cd)
            & (market_source.middle_class_code == exact.auction_mclsf_cd)
            & (market_source.small_class_code == exact.auction_sclsf_cd),
            "inner",
        )
        outputs.append(
            mapped.groupBy(
                "calendar_month",
                exact.item_code,
                "price_market_cd",
                "price_market_name",
                "mapped_auction_market_cd",
                "auction_market_name",
                "canonical_variety_code",
                "canonical_variety_name",
                "mapping_mode",
            ).agg(F.sum("quantity_kg").alias("reference_quantity_kg"))
        )

    item_level = mapping_frame(
        spark,
        references["varieties"],
        "wholesale",
        {"item_level", "representative_variety"},
    )
    if item_level is not None:
        outputs.append(
            market_source.join(
                F.broadcast(
                    item_level.select(
                        "item_code",
                        "canonical_variety_code",
                        "canonical_variety_name",
                        "mapping_mode",
                    )
                ),
                "item_code",
                "inner",
            )
            .groupBy(
                "calendar_month",
                "item_code",
                "price_market_cd",
                "price_market_name",
                "mapped_auction_market_cd",
                "auction_market_name",
                "canonical_variety_code",
                "canonical_variety_name",
                "mapping_mode",
            )
            .agg(F.sum("quantity_kg").alias("reference_quantity_kg"))
        )

    wholesale = outputs[0]
    for dataframe in outputs[1:]:
        wholesale = wholesale.unionByName(dataframe)
    wholesale = wholesale.groupBy(
        "calendar_month",
        "item_code",
        "price_market_cd",
        "price_market_name",
        "mapped_auction_market_cd",
        "auction_market_name",
        "canonical_variety_code",
        "canonical_variety_name",
        "mapping_mode",
    ).agg(F.sum("reference_quantity_kg").alias("reference_quantity_kg"))
    totals = wholesale.groupBy("calendar_month", "item_code").agg(
        F.sum("reference_quantity_kg").alias("mapped_market_variety_quantity_kg")
    )
    wholesale = (
        wholesale.join(totals, ["calendar_month", "item_code"], "inner")
        .join(national, ["calendar_month", "item_code"], "inner")
        .withColumn(
            "national_market_variety_weight",
            F.col("reference_quantity_kg") / F.col("national_item_quantity_kg"),
        )
        .withColumn(
            "basket_market_variety_weight",
            F.col("reference_quantity_kg") / F.col("mapped_market_variety_quantity_kg"),
        )
        .withColumn(
            "mapped_market_variety_coverage",
            F.col("mapped_market_variety_quantity_kg")
            / F.col("national_item_quantity_kg"),
        )
        .withColumnRenamed("mapped_auction_market_cd", "auction_market_cd")
    )
    return add_reference_metadata(wholesale, args)


def write_small_csv(path, dataframe: DataFrame, fields):
    rows = dataframe.select(*fields).orderBy(*fields[:5]).collect()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow(row.asDict())
    return len(rows)


def collect_coverage(dataframe, coverage_column):
    rows = (
        dataframe.select("calendar_month", "item_code", coverage_column)
        .distinct()
        .orderBy("calendar_month", "item_code")
        .collect()
    )
    return [
        {
            "calendar_month": int(row["calendar_month"]),
            "item_code": row["item_code"],
            "coverage": float(row[coverage_column]),
        }
        for row in rows
    ]


def load_enriched_silver(spark, path):
    """중첩 HDFS 파티션을 재귀 읽고 경로의 파티션 컬럼을 복원한다."""
    source = spark.read.option("recursiveFileLookup", "true").parquet(str(path))
    input_path = F.input_file_name()
    if "settlement_date" not in source.columns:
        source = source.withColumn(
            "settlement_date",
            F.to_date(
                F.regexp_extract(input_path, r"/settlement_date=([^/]+)(?:/|$)", 1),
                "yyyy-MM-dd",
            ),
        )
    if "item_code" not in source.columns:
        source = source.withColumn(
            "item_code",
            F.regexp_extract(input_path, r"/item_code=([^/]+)(?:/|$)", 1),
        )
    return source


def main():
    args = parse_args()
    reference_start, reference_end = validate_reference_window(
        args.reference_start, args.reference_end
    )
    validate_production_reference_window(
        reference_start,
        reference_end,
        args.target_year,
    )
    if not 0 <= args.coverage_threshold <= 1:
        raise ValueError("coverage-threshold는 0~1이어야 합니다.")
    references = load_weight_references(args)
    weightability = summarize_weightability(references)
    spark = (
        SparkSession.builder.appName("build-price-monthly-weights")
        .config("spark.sql.session.timeZone", "Asia/Seoul")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("WARN")
    try:
        enriched = (
            normalize_enriched_quantity(load_enriched_silver(spark, args.input))
            .filter(
                (F.col("settlement_date") >= F.lit(reference_start.isoformat()))
                & (F.col("settlement_date") <= F.lit(reference_end.isoformat()))
                & F.col("shipment_eligible")
            )
            .select(
                "settlement_date",
                F.year("settlement_date").alias("reference_year"),
                F.month("settlement_date").alias("calendar_month"),
                "item_code",
                "market_code",
                "large_class_code",
                "middle_class_code",
                "small_class_code",
                F.col("eligible_shipment_quantity_kg")
                .cast("double")
                .alias("quantity_kg"),
            )
            .cache()
        )
        input_row_count = enriched.count()
        if input_row_count == 0:
            raise RuntimeError("reference 기간에 적격 경매 물량이 없습니다.")
        invalid_quantity_row_count = enriched.filter(
            F.col("quantity_kg").isNull()
        ).count()
        if invalid_quantity_row_count:
            raise RuntimeError("적격 경매 행에 수량 결측이 있습니다.")

        expected_months = expected_reference_months(reference_start, reference_end)
        observed_months = sorted(
            f"{row['reference_year']:04d}-{row['calendar_month']:02d}"
            for row in enriched.select("reference_year", "calendar_month")
            .distinct()
            .collect()
        )
        missing_reference_months = sorted(set(expected_months) - set(observed_months))
        bounds = enriched.agg(
            F.min("settlement_date").alias("minimum_settlement_date"),
            F.max("settlement_date").alias("maximum_settlement_date"),
        ).first()

        national = enriched.groupBy("calendar_month", "item_code").agg(
            F.sum("quantity_kg").alias("national_item_quantity_kg")
        )
        nonpositive_national_groups = national.filter(
            F.col("national_item_quantity_kg") <= F.lit(0)
        ).count()
        if nonpositive_national_groups:
            raise RuntimeError("품목·월 전국 물량 합계가 0 이하인 그룹이 있습니다.")

        retail = build_retail_weights(
            enriched, national, references, spark, args
        ).cache()
        wholesale = build_wholesale_weights(
            enriched, national, references, spark, args
        ).cache()

        negative_retail_group_count = retail.filter(
            F.col("reference_quantity_kg") < F.lit(0)
        ).count()
        negative_wholesale_group_count = wholesale.filter(
            F.col("reference_quantity_kg") < F.lit(0)
        ).count()
        invalid_retail_weight_count = retail.filter(
            (F.col("basket_variety_weight") < F.lit(0))
            | (F.col("basket_variety_weight") > F.lit(1 + TOLERANCE))
        ).count()
        invalid_retail_weight_group_count = (
            retail.groupBy("calendar_month", "item_code")
            .agg(F.sum("basket_variety_weight").alias("weight_sum"))
            .filter(F.abs(F.col("weight_sum") - F.lit(1)) > F.lit(TOLERANCE))
            .count()
        )
        invalid_retail_coverage_count = retail.filter(
            (F.col("mapped_variety_coverage") < F.lit(0))
            | (F.col("mapped_variety_coverage") > F.lit(1 + TOLERANCE))
        ).count()
        invalid_wholesale_weight_group_count = (
            wholesale.groupBy("calendar_month", "item_code")
            .agg(F.sum("basket_market_variety_weight").alias("weight_sum"))
            .filter(F.abs(F.col("weight_sum") - F.lit(1)) > F.lit(TOLERANCE))
            .count()
        )
        invalid_wholesale_coverage_count = wholesale.filter(
            (F.col("mapped_market_variety_coverage") < F.lit(0))
            | (F.col("mapped_market_variety_coverage") > F.lit(1 + TOLERANCE))
        ).count()

        retail_coverage = collect_coverage(retail, "mapped_variety_coverage")
        wholesale_coverage = collect_coverage(
            wholesale, "mapped_market_variety_coverage"
        )
        retail_item_month_count = len(retail_coverage)
        wholesale_item_month_count = len(wholesale_coverage)
        low_retail_coverage = [
            row for row in retail_coverage if row["coverage"] < args.coverage_threshold
        ]
        low_wholesale_coverage = [
            row
            for row in wholesale_coverage
            if row["coverage"] < args.coverage_threshold
        ]

        active_item_count = len(references["items"])
        actual_item_month_count = (
            national.select("calendar_month", "item_code").distinct().count()
        )
        expected_item_months = spark.createDataFrame(
            [
                (calendar_month, item["item_code"])
                for calendar_month in range(1, 13)
                for item in references["items"]
            ],
            "calendar_month int, item_code string",
        )
        missing_item_months = [
            {
                "calendar_month": int(row["calendar_month"]),
                "item_code": row["item_code"],
            }
            for row in expected_item_months.join(
                national.select("calendar_month", "item_code").distinct(),
                ["calendar_month", "item_code"],
                "left_anti",
            )
            .orderBy("calendar_month", "item_code")
            .collect()
        ]
        missing_item_month_count = len(missing_item_months)
        validation_errors = {
            "negative_retail_quantity_group_count": negative_retail_group_count,
            "negative_wholesale_quantity_group_count": negative_wholesale_group_count,
            "invalid_retail_weight_count": invalid_retail_weight_count,
            "invalid_retail_weight_group_count": invalid_retail_weight_group_count,
            "invalid_retail_coverage_count": invalid_retail_coverage_count,
            "invalid_wholesale_weight_group_count": (
                invalid_wholesale_weight_group_count
            ),
            "invalid_wholesale_coverage_count": invalid_wholesale_coverage_count,
            "incomplete_reference_window": int(
                args.require_complete_reference_window
                and bool(missing_reference_months)
            ),
        }
        if any(validation_errors.values()):
            report_status = "FAIL"
        elif weightability["unweightable_item_sources"] or missing_reference_months:
            report_status = "PASS_WITH_WARNINGS"
        else:
            report_status = "PASS"
        report = {
            "status": report_status,
            "input": str(args.input),
            "reference_start": args.reference_start,
            "reference_end": args.reference_end,
            "target_year": args.target_year,
            "weight_version": args.weight_version,
            "input_eligible_row_count": input_row_count,
            "input_minimum_settlement_date": bounds[
                "minimum_settlement_date"
            ].isoformat(),
            "input_maximum_settlement_date": bounds[
                "maximum_settlement_date"
            ].isoformat(),
            "reference_window_complete": not missing_reference_months,
            "observed_reference_months": observed_months,
            "missing_reference_months": missing_reference_months,
            "complete_reference_window_required": (
                args.require_complete_reference_window
            ),
            "active_item_count": active_item_count,
            "actual_item_month_count": actual_item_month_count,
            "missing_item_month_count": missing_item_month_count,
            "missing_item_months": missing_item_months,
            "national_mapping_coverage_reference_threshold": (args.coverage_threshold),
            "national_mapping_coverage_role": "METADATA_ONLY",
            "retail_item_month_count": retail_item_month_count,
            "wholesale_item_month_count": wholesale_item_month_count,
            "retail_coverage_by_item_month": retail_coverage,
            "wholesale_coverage_by_item_month": wholesale_coverage,
            "low_retail_coverage": low_retail_coverage,
            "low_wholesale_coverage": low_wholesale_coverage,
            **weightability,
            "validation_errors": validation_errors,
        }
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        if report["status"] == "FAIL":
            raise RuntimeError(f"가격 가중치 검증 실패: {validation_errors}")

        retail_count = write_small_csv(args.retail_output, retail, RETAIL_FIELDS)
        wholesale_count = write_small_csv(
            args.wholesale_output, wholesale, WHOLESALE_FIELDS
        )
        print("가격 월별 고정 가중치 생성")
        print("reference:", args.reference_start, "~", args.reference_end)
        print("target year:", args.target_year)
        print("eligible auction rows:", input_row_count)
        print("retail weight rows:", retail_count)
        print("wholesale weight rows:", wholesale_count)
        print("missing item-month count:", missing_item_month_count)
        print("missing reference months:", missing_reference_months)
        print(
            "unweightable item-sources:",
            weightability["unweightable_item_sources"],
        )
        print("retail output:", args.retail_output.resolve())
        print("wholesale output:", args.wholesale_output.resolve())
        print("validation report:", args.report.resolve())
        print(f"{report['status']}: 월별 품종·시장 가중치 기준표를 생성했습니다.")
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
