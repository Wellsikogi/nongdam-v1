"""중기예보 Bronze를 D+3~D+7의 16개 지역 Silver로 변환한다."""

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
    MID_FORECAST_BRONZE_VERSION,
    MID_FORECAST_REGION_MAPPING_VERSION,
    MID_FORECAST_SILVER_VERSION,
    REGIONS,
)

MID_HORIZONS = (3, 4, 5, 6, 7)

OUTPUT_FIELDS = (
    "forecast_issued_at",
    "forecast_issue_year",
    "forecast_valid_date",
    "horizon_day",
    "region_code",
    "region_name",
    "forecast_avg_temp",
    "forecast_min_temp",
    "forecast_max_temp",
    "forecast_rainfall",
    "forecast_rain_probability",
    "temperature_source_count",
    "invalid_temperature_source_count",
    "expected_temperature_source_count",
    "land_source_count",
    "expected_land_source_count",
    "temperature_source_coverage",
    "land_source_coverage",
    "forecast_quality_status",
    "mid_forecast_region_mapping_version",
    "mid_forecast_bronze_version",
    "mid_forecast_silver_version",
    "data_contract_version",
)


def parse_args():
    parser = argparse.ArgumentParser(
        description="중기예보 D+3~D+7을 16개 지역 Silver로 변환"
    )
    parser.add_argument("--input", required=True, help="중기예보 Bronze 루트")
    parser.add_argument("--region-mapping", required=True, help="중기 권역 매핑 CSV")
    parser.add_argument("--start-date", required=True, help="발표 시작일 YYYY-MM-DD")
    parser.add_argument("--end-date", required=True, help="발표 종료일 YYYY-MM-DD")
    parser.add_argument("--output", required=True, help="Silver Parquet 경로")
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


def load_mapping(spark: SparkSession, path: str) -> DataFrame:
    mapping = (
        spark.read.option("header", "true")
        .option("encoding", "UTF-8")
        .csv(path)
        .filter(F.col("mapping_status") == F.lit("MAPPED"))
        .select(
            "source_dataset",
            F.trim("source_region_id").alias("source_region_id"),
            F.col("region_code").cast("int").alias("region_code"),
            F.trim("region_name").alias("region_name"),
            F.trim("mid_forecast_region_mapping_version").alias("mapping_version"),
        )
        .dropDuplicates(["source_dataset", "source_region_id", "region_code"])
    )
    versions = {
        row["mapping_version"]
        for row in mapping.select("mapping_version").distinct().collect()
    }
    if versions != {MID_FORECAST_REGION_MAPPING_VERSION}:
        raise RuntimeError(f"중기예보 지역 매핑 버전이 다릅니다: {sorted(versions)}")
    return mapping


def read_source_lines(spark: SparkSession, root: str, filename: str) -> DataFrame:
    return (
        spark.read.format("text")
        .option("recursiveFileLookup", "true")
        .option("pathGlobFilter", filename)
        .option("encoding", "EUC-KR")
        .load(root)
        .withColumn("path", F.input_file_name())
        .filter(~F.col("value").startswith("#") & (F.length(F.trim("value")) > 0))
        .withColumn("parts", F.split("value", ","))
    )


def parse_temperature(lines: DataFrame) -> DataFrame:
    return (
        lines.filter(F.size("parts") >= 8)
        .select(
            "path",
            F.trim(F.element_at("parts", 1)).alias("source_region_id"),
            F.trim(F.element_at("parts", 2)).alias("tmfc_text"),
            F.trim(F.element_at("parts", 3)).alias("tmef_text"),
            F.trim(F.element_at("parts", 7)).cast("double").alias("source_min_temp"),
            F.trim(F.element_at("parts", 8)).cast("double").alias("source_max_temp"),
        )
        .withColumn("forecast_issued_at", F.to_timestamp("tmfc_text", "yyyyMMddHHmm"))
        .withColumn("forecast_valid_at", F.to_timestamp("tmef_text", "yyyyMMddHHmm"))
        .withColumn("forecast_valid_date", F.to_date("forecast_valid_at"))
        .withColumn(
            "horizon_day",
            F.datediff("forecast_valid_date", F.to_date("forecast_issued_at")),
        )
        .withColumn("path_issue", F.regexp_extract("path", r"issue=(\d{10})", 1))
        .filter(F.col("horizon_day").isin(*MID_HORIZONS))
    )


def parse_land(lines: DataFrame) -> DataFrame:
    return (
        lines.filter(F.size("parts") >= 11)
        .select(
            "path",
            F.trim(F.element_at("parts", 1)).alias("source_region_id"),
            F.trim(F.element_at("parts", 2)).alias("tmfc_text"),
            F.trim(F.element_at("parts", 3)).alias("tmef_text"),
            F.trim(F.element_at("parts", 11))
            .cast("double")
            .alias("source_rain_probability"),
        )
        .withColumn("forecast_issued_at", F.to_timestamp("tmfc_text", "yyyyMMddHHmm"))
        .withColumn("forecast_valid_at", F.to_timestamp("tmef_text", "yyyyMMddHHmm"))
        .withColumn("forecast_valid_date", F.to_date("forecast_valid_at"))
        .withColumn(
            "horizon_day",
            F.datediff("forecast_valid_date", F.to_date("forecast_issued_at")),
        )
        .withColumn("path_issue", F.regexp_extract("path", r"issue=(\d{10})", 1))
        .filter(F.col("horizon_day").isin(*MID_HORIZONS))
    )


def build_mid_forecast_silver(
    temperature: DataFrame,
    land: DataFrame,
    mapping: DataFrame,
    region_master: DataFrame,
    start_date,
    end_date,
) -> tuple[DataFrame, DataFrame]:
    temperature_mapping = mapping.filter(
        F.col("source_dataset") == F.lit("mid_temperature")
    )
    land_mapping = mapping.filter(F.col("source_dataset") == F.lit("mid_land"))

    expected_temperature = temperature_mapping.groupBy("region_code").agg(
        F.countDistinct("source_region_id").alias("expected_temperature_source_count")
    )
    expected_land = land_mapping.groupBy("region_code").agg(
        F.countDistinct("source_region_id").alias("expected_land_source_count")
    )

    date_filter = (F.to_date("forecast_issued_at") >= F.lit(start_date)) & (
        F.to_date("forecast_issued_at") <= F.lit(end_date)
    )
    temperature_mapped = temperature.filter(date_filter).join(
        F.broadcast(temperature_mapping), "source_region_id", "inner"
    )
    land_mapped = land.filter(date_filter).join(
        F.broadcast(land_mapping), "source_region_id", "inner"
    )

    group_keys = [
        "forecast_issued_at",
        "forecast_valid_date",
        "horizon_day",
        "region_code",
    ]
    valid_temperature = (
        F.col("source_min_temp").isNotNull()
        & F.col("source_max_temp").isNotNull()
        & (F.col("source_min_temp") <= F.col("source_max_temp"))
    )
    temperature_daily = temperature_mapped.groupBy(*group_keys).agg(
        F.min(F.when(valid_temperature, F.col("source_min_temp"))).alias(
            "forecast_min_temp"
        ),
        F.max(F.when(valid_temperature, F.col("source_max_temp"))).alias(
            "forecast_max_temp"
        ),
        F.countDistinct(F.when(valid_temperature, F.col("source_region_id"))).alias(
            "temperature_source_count"
        ),
        F.countDistinct(F.when(~valid_temperature, F.col("source_region_id"))).alias(
            "invalid_temperature_source_count"
        ),
    )
    land_daily = land_mapped.groupBy(*group_keys).agg(
        F.max("source_rain_probability").alias("forecast_rain_probability"),
        F.countDistinct("source_region_id").alias("land_source_count"),
    )

    issue_dates = (
        temperature.filter(date_filter).select("forecast_issued_at").distinct()
    )
    horizons = temperature.sparkSession.createDataFrame(
        [(horizon,) for horizon in MID_HORIZONS], "horizon_day int"
    )
    complete_grid = (
        issue_dates.crossJoin(horizons)
        .crossJoin(F.broadcast(region_master))
        .withColumn(
            "forecast_valid_date",
            F.date_add(F.to_date("forecast_issued_at"), F.col("horizon_day")),
        )
    )
    quality = (
        complete_grid.join(temperature_daily, group_keys, "left")
        .join(land_daily, group_keys, "left")
        .join(expected_temperature, "region_code", "left")
        .join(expected_land, "region_code", "left")
        .fillna(
            0,
            subset=[
                "temperature_source_count",
                "invalid_temperature_source_count",
                "land_source_count",
            ],
        )
        .withColumn(
            "temperature_source_coverage",
            F.col("temperature_source_count")
            / F.col("expected_temperature_source_count"),
        )
        .withColumn(
            "land_source_coverage",
            F.col("land_source_count") / F.col("expected_land_source_count"),
        )
        .withColumn(
            "forecast_quality_status",
            F.when(
                F.col("invalid_temperature_source_count") > 0,
                F.lit("INVALID_TEMPERATURE_SOURCE"),
            )
            .when(
                (F.col("temperature_source_count") == 0)
                & (F.col("land_source_count") == 0),
                F.lit("MISSING_TEMPERATURE_AND_RAIN_PROBABILITY"),
            )
            .when(
                F.col("temperature_source_count") == 0,
                F.lit("MISSING_TEMPERATURE"),
            )
            .when(
                F.col("land_source_count") == 0,
                F.lit("MISSING_RAIN_PROBABILITY"),
            )
            .when(
                (
                    F.col("temperature_source_count")
                    < F.col("expected_temperature_source_count")
                )
                | (F.col("land_source_count") < F.col("expected_land_source_count")),
                F.lit("PARTIAL_SOURCE_COVERAGE"),
            )
            .otherwise(F.lit("COMPLETE")),
        )
    )
    silver = (
        quality.withColumn("forecast_issue_year", F.year("forecast_issued_at"))
        .withColumn("forecast_avg_temp", F.lit(None).cast("double"))
        .withColumn("forecast_rainfall", F.lit(None).cast("double"))
        .withColumn(
            "mid_forecast_region_mapping_version",
            F.lit(MID_FORECAST_REGION_MAPPING_VERSION),
        )
        .withColumn("mid_forecast_bronze_version", F.lit(MID_FORECAST_BRONZE_VERSION))
        .withColumn("mid_forecast_silver_version", F.lit(MID_FORECAST_SILVER_VERSION))
        .withColumn("data_contract_version", F.lit(CONTRACT_VERSION))
        .select(*OUTPUT_FIELDS)
    )
    return silver, quality


def duplicate_key_count(dataframe: DataFrame) -> int:
    return (
        dataframe.groupBy("forecast_issued_at", "forecast_valid_date", "region_code")
        .count()
        .filter(F.col("count") > 1)
        .count()
    )


def main():
    args = parse_args()
    start_date, end_date = validate_date_range(args.start_date, args.end_date)
    spark = (
        SparkSession.builder.appName("build-mid-forecast-regional-silver")
        .config("spark.sql.session.timeZone", "Asia/Seoul")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("WARN")
    try:
        mapping = load_mapping(spark, args.region_mapping).cache()
        region_master = spark.createDataFrame(
            [(row["region_code"], row["region_name"]) for row in REGIONS],
            "region_code int, region_name string",
        )
        temperature = parse_temperature(
            read_source_lines(spark, args.input, "mid_temperature_raw.txt")
        ).cache()
        land = parse_land(
            read_source_lines(spark, args.input, "mid_land_raw.txt")
        ).cache()

        source_date_filter = (F.to_date("forecast_issued_at") >= F.lit(start_date)) & (
            F.to_date("forecast_issued_at") <= F.lit(end_date)
        )
        scoped_temperature = temperature.filter(source_date_filter)
        scoped_land = land.filter(source_date_filter)
        invalid_temperature_structure_count = scoped_temperature.filter(
            F.col("forecast_issued_at").isNull()
            | F.col("forecast_valid_date").isNull()
            | F.col("source_min_temp").isNull()
            | F.col("source_max_temp").isNull()
            | (F.date_format("forecast_issued_at", "yyyyMMddHH") != F.col("path_issue"))
        ).count()
        invalid_temperature_order_count = scoped_temperature.filter(
            F.col("source_min_temp").isNotNull()
            & F.col("source_max_temp").isNotNull()
            & (F.col("source_min_temp") > F.col("source_max_temp"))
        ).count()
        invalid_land_count = scoped_land.filter(
            F.col("forecast_issued_at").isNull()
            | F.col("forecast_valid_date").isNull()
            | F.col("source_rain_probability").isNull()
            | (F.col("source_rain_probability") < 0)
            | (F.col("source_rain_probability") > 100)
            | (F.date_format("forecast_issued_at", "yyyyMMddHH") != F.col("path_issue"))
        ).count()

        silver, quality = build_mid_forecast_silver(
            temperature, land, mapping, region_master, start_date, end_date
        )
        silver = silver.cache()
        quality = quality.cache()
        expected_issue_count = (end_date - start_date).days + 1
        expected_row_count = expected_issue_count * len(MID_HORIZONS) * len(REGIONS)
        issue_count = silver.select("forecast_issued_at").distinct().count()
        row_count = silver.count()
        duplicate_count = duplicate_key_count(silver)
        missing_key_count = silver.filter(
            F.col("forecast_issued_at").isNull()
            | F.col("forecast_valid_date").isNull()
            | F.col("region_code").isNull()
        ).count()
        quality_counts = {
            row["forecast_quality_status"]: row["count"]
            for row in quality.groupBy("forecast_quality_status").count().collect()
        }
        fatal_errors = {
            "issue_count_mismatch": issue_count != expected_issue_count,
            "row_count_mismatch": row_count != expected_row_count,
            "duplicate_key_count": duplicate_count,
            "missing_key_count": missing_key_count,
            "invalid_temperature_structure_count": invalid_temperature_structure_count,
            "invalid_land_source_count": invalid_land_count,
        }
        report = {
            "status": "FAIL" if any(fatal_errors.values()) else "PASS",
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "issue_count": issue_count,
            "expected_issue_count": expected_issue_count,
            "row_count": row_count,
            "expected_row_count": expected_row_count,
            "quality_status_counts": quality_counts,
            "invalid_temperature_order_source_row_count": (
                invalid_temperature_order_count
            ),
            "missing_metric_counts": {
                column: silver.filter(F.col(column).isNull()).count()
                for column in (
                    "forecast_min_temp",
                    "forecast_max_temp",
                    "forecast_rain_probability",
                )
            },
            "fatal_errors": fatal_errors,
            "mid_forecast_region_mapping_version": MID_FORECAST_REGION_MAPPING_VERSION,
            "mid_forecast_bronze_version": MID_FORECAST_BRONZE_VERSION,
            "mid_forecast_silver_version": MID_FORECAST_SILVER_VERSION,
            "data_contract_version": CONTRACT_VERSION,
        }
        write_report(args.report, report)
        if report["status"] != "PASS":
            raise RuntimeError(f"중기예보 Silver 검증 실패: {fatal_errors}")

        (
            silver.orderBy("forecast_issued_at", "forecast_valid_date", "region_code")
            .write.mode(args.mode)
            .partitionBy("forecast_issue_year")
            .parquet(args.output)
        )
        print("중기예보 지역 Silver")
        print("issues:", issue_count)
        print("rows:", row_count)
        print("quality:", quality_counts)
        print("output:", args.output)
        print("report:", args.report)
        print("PASS: 중기예보 D+3~D+7을 16개 지역 Silver로 변환했습니다.")
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
