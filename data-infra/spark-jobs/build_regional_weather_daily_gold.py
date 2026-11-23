"""ASOS 관측소 Silver를 16개 지역의 일별 날씨 Gold로 집계한다."""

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
    REGIONS,
    WEATHER_GOLD_VERSION,
)

OUTPUT_FIELDS = (
    "weather_date",
    "region_code",
    "avg_temp",
    "min_temp",
    "max_temp",
    "rainfall_mean",
    "rainfall_max",
)


def parse_args():
    parser = argparse.ArgumentParser(description="16개 지역 일별 관측 날씨 Gold 생성")
    parser.add_argument("--input", required=True, help="ASOS Silver Parquet 경로")
    parser.add_argument("--station-mapping", required=True, help="관측소-지역 매핑 CSV")
    parser.add_argument("--start-date", required=True, help="YYYY-MM-DD")
    parser.add_argument("--end-date", required=True, help="YYYY-MM-DD")
    parser.add_argument("--output", required=True, help="Gold Parquet 경로")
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


def load_expected_station_counts(spark: SparkSession, path: str) -> DataFrame:
    return (
        spark.read.option("header", "true")
        .option("encoding", "UTF-8")
        .csv(path)
        .filter(F.trim(F.col("mapping_status")) == F.lit("MAPPED"))
        .select(
            F.trim(F.col("station_id")).alias("station_id"),
            F.col("region_code").cast("int").alias("region_code"),
        )
        .dropDuplicates(["station_id"])
        .groupBy("region_code")
        .agg(F.countDistinct("station_id").alias("expected_station_count"))
    )


def build_regional_weather_gold(
    silver: DataFrame,
    expected_station_counts: DataFrame,
    region_master: DataFrame,
    start_date,
    end_date,
) -> tuple[DataFrame, DataFrame]:
    dates = silver.sparkSession.range(1).select(
        F.explode(
            F.sequence(
                F.lit(start_date).cast("date"),
                F.lit(end_date).cast("date"),
                F.expr("interval 1 day"),
            )
        ).alias("weather_date")
    )
    complete_grid = dates.crossJoin(F.broadcast(region_master))

    in_range = silver.filter(
        (F.col("weather_date") >= F.lit(start_date))
        & (F.col("weather_date") <= F.lit(end_date))
    )
    daily = in_range.groupBy("weather_date", "region_code").agg(
        F.countDistinct("station_id").alias("observed_station_count"),
        F.count("avg_temp").alias("valid_avg_temp_station_count"),
        F.count("min_temp").alias("valid_min_temp_station_count"),
        F.count("max_temp").alias("valid_max_temp_station_count"),
        F.count("rainfall_mm").alias("valid_rainfall_station_count"),
        F.avg("avg_temp").alias("avg_temp"),
        F.min("min_temp").alias("min_temp"),
        F.max("max_temp").alias("max_temp"),
        F.avg("rainfall_mm").alias("rainfall_mean"),
        F.max("rainfall_mm").alias("rainfall_max"),
    )
    quality = (
        complete_grid.join(daily, ["weather_date", "region_code"], "left")
        .join(expected_station_counts, "region_code", "left")
        .fillna(
            0,
            subset=[
                "observed_station_count",
                "valid_avg_temp_station_count",
                "valid_min_temp_station_count",
                "valid_max_temp_station_count",
                "valid_rainfall_station_count",
            ],
        )
        .withColumn(
            "station_coverage",
            F.when(
                F.col("expected_station_count") > F.lit(0),
                F.col("observed_station_count") / F.col("expected_station_count"),
            ).otherwise(F.lit(None).cast("double")),
        )
        .withColumn(
            "weather_quality_status",
            F.when(F.col("expected_station_count").isNull(), F.lit("NO_STATION_MASTER"))
            .when(F.col("observed_station_count") == F.lit(0), F.lit("NO_OBSERVATION"))
            .when(
                F.col("observed_station_count") < F.col("expected_station_count"),
                F.lit("PARTIAL_STATIONS"),
            )
            .when(
                (F.col("valid_avg_temp_station_count") == F.lit(0))
                | (F.col("valid_min_temp_station_count") == F.lit(0))
                | (F.col("valid_max_temp_station_count") == F.lit(0))
                | (F.col("valid_rainfall_station_count") == F.lit(0)),
                F.lit("MISSING_REGION_METRIC"),
            )
            .otherwise(F.lit("COMPLETE")),
        )
    )
    gold = quality.select(*OUTPUT_FIELDS).orderBy("weather_date", "region_code")
    return gold, quality


def count_duplicate_keys(dataframe: DataFrame) -> int:
    return (
        dataframe.groupBy("weather_date", "region_code")
        .count()
        .filter(F.col("count") > 1)
        .count()
    )


def main():
    args = parse_args()
    start_date, end_date = validate_date_range(args.start_date, args.end_date)
    spark = (
        SparkSession.builder.appName("build-regional-weather-daily-gold")
        .config("spark.sql.session.timeZone", "Asia/Seoul")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("WARN")

    try:
        silver = spark.read.parquet(args.input)
        expected_station_counts = load_expected_station_counts(
            spark, args.station_mapping
        )
        region_master = spark.createDataFrame(
            [(row["region_code"], row["region_name"]) for row in REGIONS],
            "region_code int, region_name string",
        )
        gold, quality = build_regional_weather_gold(
            silver,
            expected_station_counts,
            region_master,
            start_date,
            end_date,
        )
        gold = gold.cache()
        quality = quality.cache()

        expected_date_count = (end_date - start_date).days + 1
        expected_row_count = expected_date_count * len(REGIONS)
        row_count = gold.count()
        duplicate_key_count = count_duplicate_keys(gold)
        region_count = gold.select("region_code").distinct().count()
        missing_key_count = gold.filter(
            F.col("weather_date").isNull() | F.col("region_code").isNull()
        ).count()
        negative_rainfall_count = gold.filter(
            (F.col("rainfall_mean") < F.lit(0)) | (F.col("rainfall_max") < F.lit(0))
        ).count()
        invalid_temperature_order_count = gold.filter(
            F.col("min_temp").isNotNull()
            & F.col("avg_temp").isNotNull()
            & F.col("max_temp").isNotNull()
            & ~(
                (F.col("min_temp") <= F.col("avg_temp"))
                & (F.col("avg_temp") <= F.col("max_temp"))
            )
        ).count()
        missing_metric_counts = {
            column: gold.filter(F.col(column).isNull()).count()
            for column in OUTPUT_FIELDS[2:]
        }
        quality_status_counts = {
            row["weather_quality_status"]: row["count"]
            for row in quality.groupBy("weather_quality_status").count().collect()
        }
        quality_warning_samples = [
            {
                "weather_date": row["weather_date"].isoformat(),
                "region_code": row["region_code"],
                "region_name": row["region_name"],
                "weather_quality_status": row["weather_quality_status"],
                "expected_station_count": row["expected_station_count"],
                "observed_station_count": row["observed_station_count"],
                "valid_avg_temp_station_count": row["valid_avg_temp_station_count"],
                "valid_min_temp_station_count": row["valid_min_temp_station_count"],
                "valid_max_temp_station_count": row["valid_max_temp_station_count"],
                "valid_rainfall_station_count": row["valid_rainfall_station_count"],
            }
            for row in quality.filter(
                F.col("weather_quality_status") != F.lit("COMPLETE")
            )
            .orderBy("weather_date", "region_code")
            .limit(20)
            .collect()
        ]
        fatal_errors = {
            "row_count_mismatch": row_count != expected_row_count,
            "duplicate_key_count": duplicate_key_count,
            "region_count_mismatch": region_count != len(REGIONS),
            "missing_key_count": missing_key_count,
            "negative_rainfall_count": negative_rainfall_count,
            "invalid_temperature_order_count": invalid_temperature_order_count,
        }
        report = {
            "status": "FAIL" if any(fatal_errors.values()) else "PASS",
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "expected_date_count": expected_date_count,
            "expected_region_count": len(REGIONS),
            "expected_row_count": expected_row_count,
            "row_count": row_count,
            "region_count": region_count,
            "missing_metric_counts": missing_metric_counts,
            "quality_status_counts": quality_status_counts,
            "quality_warning_samples": quality_warning_samples,
            "fatal_errors": fatal_errors,
            "data_contract_version": CONTRACT_VERSION,
            "weather_gold_version": WEATHER_GOLD_VERSION,
        }
        write_report(args.report, report)
        if report["status"] == "FAIL":
            raise RuntimeError(f"지역 날씨 Gold 품질검사 실패: {fatal_errors}")

        gold.coalesce(1).write.mode(args.mode).parquet(args.output)

        print("Regional weather Gold row count:", row_count)
        print("date count:", expected_date_count)
        print("region count:", region_count)
        print("quality status:", quality_status_counts)
        print("missing metrics:", missing_metric_counts)
        print("output:", args.output)
        print("validation report:", args.report)
        print("PASS: 16개 지역 일별 관측 날씨 Gold를 생성했습니다.")
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
