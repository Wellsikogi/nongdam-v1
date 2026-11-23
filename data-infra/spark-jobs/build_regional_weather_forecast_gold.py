"""단기·중기 Silver를 계약형 D+1~D+7 지역 예보 Gold로 통합한다."""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from mvp_pipeline.contracts import (  # noqa: E402
    CONTRACT_VERSION,
    FORECAST_GRID_MAPPING_VERSION,
    MID_FORECAST_SILVER_VERSION,
    REGIONS,
    SHORT_FORECAST_SILVER_VERSION,
    WEATHER_FORECAST_GOLD_VERSION,
)

SHORT_D12_HORIZONS = (1, 2)
SHORT_D3_HORIZONS = (3,)
MID_HORIZONS = (4, 5, 6, 7)
BUNDLE_AVAILABLE_HOUR = 23

CONTRACT_FIELDS = (
    "forecast_issued_at",
    "forecast_valid_date",
    "region_code",
    "forecast_avg_temp",
    "forecast_min_temp",
    "forecast_max_temp",
    "forecast_rainfall",
    "forecast_rain_probability",
)

OUTPUT_FIELDS = CONTRACT_FIELDS + (
    "forecast_issue_year",
    "horizon_day",
    "region_name",
    "forecast_source",
    "source_forecast_issued_at",
    "bundle_available_at",
    "valid_avg_temp_source_count",
    "valid_min_temp_source_count",
    "valid_max_temp_source_count",
    "valid_rain_source_count",
    "expected_source_count",
    "minimum_metric_coverage",
    "forecast_quality_status",
    "forecast_grid_mapping_version",
    "short_forecast_silver_version",
    "mid_forecast_silver_version",
    "weather_forecast_gold_version",
    "data_contract_version",
)


def parse_args():
    parser = argparse.ArgumentParser(
        description=(
            "08시 단기 D+1~D+2, 23시 단기 D+3, 06시 중기 D+4~D+7을 "
            "지역 예보 Gold로 통합"
        )
    )
    parser.add_argument(
        "--short-d12-input", required=True, help="08시 단기예보 D+1~D+2 Silver"
    )
    parser.add_argument(
        "--short-d3-input", required=True, help="23시 단기예보 D+3 Silver"
    )
    parser.add_argument("--mid-input", required=True, help="중기예보 지역 Silver")
    parser.add_argument("--grid-mapping", required=True, help="단기 고정 격자 CSV")
    parser.add_argument("--start-date", required=True, help="발표 시작일 YYYY-MM-DD")
    parser.add_argument("--end-date", required=True, help="발표 종료일 YYYY-MM-DD")
    parser.add_argument("--output", required=True, help="통합 Gold Parquet 경로")
    parser.add_argument("--report", required=True, help="품질보고서 JSON 경로")
    parser.add_argument("--mode", choices=("overwrite", "append"), default="overwrite")
    return parser.parse_args()


def validate_date_range(start_value: str, end_value: str):
    start = datetime.strptime(start_value, "%Y-%m-%d").date()
    end = datetime.strptime(end_value, "%Y-%m-%d").date()
    if start > end:
        raise ValueError("start-date는 end-date보다 늦을 수 없습니다.")
    return start, end


def write_report(path: str, report: dict):
    report_path = Path(path)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def load_expected_grid_counts(spark: SparkSession, path: str) -> DataFrame:
    mapping = (
        spark.read.option("header", "true")
        .option("encoding", "UTF-8")
        .csv(path)
        .select(
            F.col("region_code").cast("int").alias("region_code"),
            F.col("grid_flat_index").cast("int").alias("grid_flat_index"),
            F.trim("forecast_grid_mapping_version").alias("mapping_version"),
        )
        .dropDuplicates(["region_code", "grid_flat_index"])
    )
    versions = {
        row["mapping_version"]
        for row in mapping.select("mapping_version").distinct().collect()
    }
    if versions != {FORECAST_GRID_MAPPING_VERSION}:
        raise RuntimeError(f"단기예보 격자 매핑 버전이 다릅니다: {sorted(versions)}")
    return mapping.groupBy("region_code").agg(
        F.countDistinct("grid_flat_index").alias("expected_source_count")
    )


def build_short_regional(
    short_silver: DataFrame,
    expected_counts: DataFrame,
    horizons: tuple[int, ...],
    source_name: str,
) -> DataFrame:
    keys = [
        "forecast_issued_at",
        "forecast_valid_date",
        "horizon_day",
        "region_code",
        "region_name",
    ]
    regional = (
        short_silver.filter(F.col("horizon_day").isin(*horizons))
        .groupBy(*keys)
        .agg(
            F.avg("forecast_avg_temp").alias("forecast_avg_temp"),
            F.min("forecast_min_temp").alias("forecast_min_temp"),
            F.max("forecast_max_temp").alias("forecast_max_temp"),
            F.avg("forecast_rainfall").alias("forecast_rainfall"),
            F.count("forecast_avg_temp").alias("valid_avg_temp_source_count"),
            F.count("forecast_min_temp").alias("valid_min_temp_source_count"),
            F.count("forecast_max_temp").alias("valid_max_temp_source_count"),
            F.count("forecast_rainfall").alias("valid_rain_source_count"),
        )
    )
    with_quality = (
        regional.join(expected_counts, "region_code", "left")
        .withColumn(
            "minimum_metric_coverage",
            F.least(
                "valid_avg_temp_source_count",
                "valid_min_temp_source_count",
                "valid_max_temp_source_count",
                "valid_rain_source_count",
            )
            / F.col("expected_source_count"),
        )
        .withColumn(
            "forecast_quality_status",
            F.when(F.col("minimum_metric_coverage") == 1, F.lit("COMPLETE"))
            .when(F.col("minimum_metric_coverage") == 0, F.lit("NO_COMPLETE_GRID"))
            .otherwise(F.lit("PARTIAL_GRID_COVERAGE")),
        )
    )
    return (
        with_quality.withColumn(
            "source_forecast_issued_at", F.col("forecast_issued_at")
        )
        .withColumn(
            "bundle_available_at",
            F.to_timestamp(
                F.concat(
                    F.date_format("source_forecast_issued_at", "yyyy-MM-dd"),
                    F.lit(f" {BUNDLE_AVAILABLE_HOUR:02d}:00:00"),
                )
            ),
        )
        .withColumn("forecast_rain_probability", F.lit(None).cast("double"))
        .withColumn("forecast_issue_year", F.year("forecast_issued_at"))
        .withColumn("forecast_source", F.lit(source_name))
        .withColumn(
            "forecast_grid_mapping_version", F.lit(FORECAST_GRID_MAPPING_VERSION)
        )
        .withColumn(
            "short_forecast_silver_version", F.lit(SHORT_FORECAST_SILVER_VERSION)
        )
        .withColumn("mid_forecast_silver_version", F.lit(None).cast("string"))
        .withColumn(
            "weather_forecast_gold_version", F.lit(WEATHER_FORECAST_GOLD_VERSION)
        )
        .withColumn("data_contract_version", F.lit(CONTRACT_VERSION))
        .select(*OUTPUT_FIELDS)
    )


def build_mid_regional(mid_silver: DataFrame) -> DataFrame:
    return (
        mid_silver.filter(F.col("horizon_day").isin(*MID_HORIZONS))
        .withColumn("source_forecast_issued_at", F.col("forecast_issued_at"))
        .withColumn(
            "bundle_available_at",
            F.to_timestamp(
                F.concat(
                    F.date_format("source_forecast_issued_at", "yyyy-MM-dd"),
                    F.lit(f" {BUNDLE_AVAILABLE_HOUR:02d}:00:00"),
                )
            ),
        )
        .withColumn("valid_avg_temp_source_count", F.lit(0).cast("long"))
        .withColumn("valid_min_temp_source_count", F.col("temperature_source_count"))
        .withColumn("valid_max_temp_source_count", F.col("temperature_source_count"))
        .withColumn("valid_rain_source_count", F.col("land_source_count"))
        .withColumn(
            "expected_source_count",
            F.greatest(
                "expected_temperature_source_count", "expected_land_source_count"
            ),
        )
        .withColumn(
            "minimum_metric_coverage",
            F.least("temperature_source_coverage", "land_source_coverage"),
        )
        .withColumn("forecast_source", F.lit("MID_REGIONAL"))
        .withColumn("forecast_grid_mapping_version", F.lit(None).cast("string"))
        .withColumn("short_forecast_silver_version", F.lit(None).cast("string"))
        .withColumn(
            "weather_forecast_gold_version", F.lit(WEATHER_FORECAST_GOLD_VERSION)
        )
        .select(*OUTPUT_FIELDS)
    )


def build_gold(
    short_d12_silver: DataFrame,
    short_d3_silver: DataFrame,
    mid_silver: DataFrame,
    expected_grid_counts: DataFrame,
) -> DataFrame:
    short_d12_regional = build_short_regional(
        short_d12_silver,
        expected_grid_counts,
        SHORT_D12_HORIZONS,
        "SHORT_GRID_08_D12",
    )
    short_d3_regional = build_short_regional(
        short_d3_silver,
        expected_grid_counts,
        SHORT_D3_HORIZONS,
        "SHORT_GRID_23_D3",
    )
    mid_regional = build_mid_regional(mid_silver)
    return short_d12_regional.unionByName(short_d3_regional).unionByName(mid_regional)


def duplicate_key_count(dataframe: DataFrame) -> int:
    return (
        dataframe.groupBy("forecast_issued_at", "forecast_valid_date", "region_code")
        .count()
        .filter(F.col("count") > 1)
        .count()
    )


def duplicate_bundle_key_count(dataframe: DataFrame) -> int:
    return (
        dataframe.groupBy(
            F.to_date("bundle_available_at").alias("bundle_date"),
            "forecast_valid_date",
            "region_code",
        )
        .count()
        .filter(F.col("count") > 1)
        .count()
    )


def main():
    args = parse_args()
    start_date, end_date = validate_date_range(args.start_date, args.end_date)
    spark = (
        SparkSession.builder.appName("build-regional-weather-forecast-gold")
        .config("spark.sql.session.timeZone", "Asia/Seoul")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("WARN")
    try:
        issue_filter = (F.to_date("forecast_issued_at") >= F.lit(start_date)) & (
            F.to_date("forecast_issued_at") <= F.lit(end_date)
        )
        short_d12_silver = spark.read.parquet(args.short_d12_input).filter(issue_filter)
        short_d3_silver = spark.read.parquet(args.short_d3_input).filter(issue_filter)
        mid_silver = spark.read.parquet(args.mid_input).filter(issue_filter)
        expected_grid_counts = load_expected_grid_counts(spark, args.grid_mapping)
        gold = build_gold(
            short_d12_silver,
            short_d3_silver,
            mid_silver,
            expected_grid_counts,
        ).cache()

        expected_issue_count = (end_date - start_date).days + 1
        expected_row_count = expected_issue_count * 7 * len(REGIONS)
        row_count = gold.count()
        duplicate_count = duplicate_key_count(gold)
        duplicate_bundle_count = duplicate_bundle_key_count(gold)
        missing_key_count = gold.filter(
            F.col("forecast_issued_at").isNull()
            | F.col("forecast_valid_date").isNull()
            | F.col("region_code").isNull()
        ).count()
        invalid_horizon_count = gold.filter(~F.col("horizon_day").between(1, 7)).count()
        invalid_source_issue_hour_count = gold.filter(
            (
                (F.col("forecast_source") == "SHORT_GRID_08_D12")
                & (F.hour("source_forecast_issued_at") != 8)
            )
            | (
                (F.col("forecast_source") == "SHORT_GRID_23_D3")
                & (F.hour("source_forecast_issued_at") != 23)
            )
            | (
                (F.col("forecast_source") == "MID_REGIONAL")
                & (F.hour("source_forecast_issued_at") != 6)
            )
        ).count()
        invalid_bundle_available_hour_count = gold.filter(
            F.hour("bundle_available_at") != BUNDLE_AVAILABLE_HOUR
        ).count()
        invalid_horizon_date_count = gold.filter(
            F.datediff("forecast_valid_date", F.to_date("forecast_issued_at"))
            != F.col("horizon_day")
        ).count()
        invalid_source_horizon_count = gold.filter(
            (
                (F.col("forecast_source") == "SHORT_GRID_08_D12")
                & ~F.col("horizon_day").isin(*SHORT_D12_HORIZONS)
            )
            | (
                (F.col("forecast_source") == "SHORT_GRID_23_D3")
                & ~F.col("horizon_day").isin(*SHORT_D3_HORIZONS)
            )
            | (
                (F.col("forecast_source") == "MID_REGIONAL")
                & ~F.col("horizon_day").isin(*MID_HORIZONS)
            )
        ).count()
        incomplete_snapshot_region_count = (
            gold.groupBy(F.to_date("bundle_available_at"), "region_code")
            .agg(
                F.countDistinct("horizon_day").alias("horizon_count"),
                F.min("horizon_day").alias("min_horizon"),
                F.max("horizon_day").alias("max_horizon"),
            )
            .filter(
                (F.col("horizon_count") != 7)
                | (F.col("min_horizon") != 1)
                | (F.col("max_horizon") != 7)
            )
            .count()
        )
        invalid_temperature_order_count = gold.filter(
            F.col("forecast_min_temp").isNotNull()
            & F.col("forecast_max_temp").isNotNull()
            & (F.col("forecast_min_temp") > F.col("forecast_max_temp"))
        ).count()
        invalid_average_order_count = gold.filter(
            F.col("forecast_avg_temp").isNotNull()
            & F.col("forecast_min_temp").isNotNull()
            & F.col("forecast_max_temp").isNotNull()
            & ~F.col("forecast_avg_temp").between(
                F.col("forecast_min_temp"), F.col("forecast_max_temp")
            )
        ).count()
        invalid_rainfall_count = gold.filter(F.col("forecast_rainfall") < 0).count()
        invalid_probability_count = gold.filter(
            (F.col("forecast_rain_probability") < 0)
            | (F.col("forecast_rain_probability") > 100)
        ).count()
        mid_contract_violation_count = gold.filter(
            (F.col("horizon_day").between(4, 7))
            & (
                F.col("forecast_avg_temp").isNotNull()
                | F.col("forecast_rainfall").isNotNull()
            )
        ).count()
        source_counts = {
            row["forecast_source"]: row["count"]
            for row in gold.groupBy("forecast_source").count().collect()
        }
        quality_counts = {
            row["forecast_quality_status"]: row["count"]
            for row in gold.groupBy("forecast_quality_status").count().collect()
        }
        required_missing = {
            "short_avg_temp": gold.filter(
                F.col("horizon_day").between(1, 3) & F.col("forecast_avg_temp").isNull()
            ).count(),
            "short_min_temp": gold.filter(
                F.col("horizon_day").between(1, 3) & F.col("forecast_min_temp").isNull()
            ).count(),
            "short_max_temp": gold.filter(
                F.col("horizon_day").between(1, 3) & F.col("forecast_max_temp").isNull()
            ).count(),
            "short_rainfall": gold.filter(
                F.col("horizon_day").between(1, 3) & F.col("forecast_rainfall").isNull()
            ).count(),
            "mid_min_temp": gold.filter(
                F.col("horizon_day").between(4, 7) & F.col("forecast_min_temp").isNull()
            ).count(),
            "mid_max_temp": gold.filter(
                F.col("horizon_day").between(4, 7) & F.col("forecast_max_temp").isNull()
            ).count(),
            "mid_rain_probability": gold.filter(
                F.col("horizon_day").between(4, 7)
                & F.col("forecast_rain_probability").isNull()
            ).count(),
        }
        fatal_errors = {
            "row_count_mismatch": row_count != expected_row_count,
            "duplicate_key_count": duplicate_count,
            "duplicate_bundle_key_count": duplicate_bundle_count,
            "missing_key_count": missing_key_count,
            "invalid_horizon_count": invalid_horizon_count,
            "invalid_source_issue_hour_count": invalid_source_issue_hour_count,
            "invalid_bundle_available_hour_count": (
                invalid_bundle_available_hour_count
            ),
            "invalid_horizon_date_count": invalid_horizon_date_count,
            "invalid_source_horizon_count": invalid_source_horizon_count,
            "incomplete_snapshot_region_count": incomplete_snapshot_region_count,
            "invalid_temperature_order_count": invalid_temperature_order_count,
            "invalid_average_order_count": invalid_average_order_count,
            "invalid_rainfall_count": invalid_rainfall_count,
            "invalid_probability_count": invalid_probability_count,
            "mid_contract_violation_count": mid_contract_violation_count,
        }
        report = {
            "status": "FAIL" if any(fatal_errors.values()) else "PASS",
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "expected_row_count": expected_row_count,
            "row_count": row_count,
            "source_counts": source_counts,
            "quality_status_counts": quality_counts,
            "required_metric_missing_counts": required_missing,
            "fatal_errors": fatal_errors,
            "contract_fields": list(CONTRACT_FIELDS),
            "forecast_grid_mapping_version": FORECAST_GRID_MAPPING_VERSION,
            "short_forecast_silver_version": SHORT_FORECAST_SILVER_VERSION,
            "mid_forecast_silver_version": MID_FORECAST_SILVER_VERSION,
            "weather_forecast_gold_version": WEATHER_FORECAST_GOLD_VERSION,
            "data_contract_version": CONTRACT_VERSION,
        }
        write_report(args.report, report)
        if report["status"] != "PASS":
            raise RuntimeError(f"지역 예보 Gold 검증 실패: {fatal_errors}")

        (
            gold.orderBy("forecast_issued_at", "forecast_valid_date", "region_code")
            .write.mode(args.mode)
            .partitionBy("forecast_issue_year")
            .parquet(args.output)
        )
        print("지역별 날씨예보 Gold")
        print("rows:", row_count)
        print("sources:", source_counts)
        print("quality:", quality_counts)
        print("required missing:", required_missing)
        print("output:", args.output)
        print("report:", args.report)
        print("PASS: D+1~D+7 지역별 날씨예보 Gold를 생성했습니다.")
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
