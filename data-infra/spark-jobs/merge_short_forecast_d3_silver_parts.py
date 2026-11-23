"""Merge independently built D+3 Silver ranges into one validated history."""

import argparse
import json
from datetime import date
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

GRID_COUNT = 97
ISSUE_HOUR = 23
HORIZON_DAY = 3


def parse_args():
    parser = argparse.ArgumentParser(description="23시 D+3 Silver 분할 결과 병합")
    parser.add_argument("--input", action="append", required=True)
    parser.add_argument("--start-date", required=True)
    parser.add_argument("--end-date", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--report", required=True)
    parser.add_argument("--mode", choices=("overwrite", "append"), default="overwrite")
    return parser.parse_args()


def duplicate_count(dataframe: DataFrame) -> int:
    return (
        dataframe.groupBy(
            "forecast_issued_at",
            "forecast_valid_date",
            "region_code",
            "grid_flat_index",
        )
        .count()
        .filter(F.col("count") > 1)
        .count()
    )


def main():
    args = parse_args()
    start_date = date.fromisoformat(args.start_date)
    end_date = date.fromisoformat(args.end_date)
    if start_date > end_date:
        raise ValueError("start-date는 end-date보다 늦을 수 없습니다.")

    spark = (
        SparkSession.builder.appName("merge-short-forecast-d3-silver-parts")
        .config("spark.sql.session.timeZone", "Asia/Seoul")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("WARN")
    try:
        silver = spark.read.parquet(args.input[0])
        for input_path in args.input[1:]:
            silver = silver.unionByName(spark.read.parquet(input_path))
        silver = silver.filter(
            (F.to_date("forecast_issued_at") >= F.lit(start_date))
            & (F.to_date("forecast_issued_at") <= F.lit(end_date))
        )
        silver = silver.cache()
        issue_count = (end_date - start_date).days + 1
        expected_row_count = issue_count * GRID_COUNT
        row_count = silver.count()
        fatal_errors = {
            "row_count_mismatch": row_count != expected_row_count,
            "duplicate_key_count": duplicate_count(silver),
            "invalid_issue_hour_count": silver.filter(
                F.hour("forecast_issued_at") != ISSUE_HOUR
            ).count(),
            "invalid_horizon_count": silver.filter(
                F.col("horizon_day") != HORIZON_DAY
            ).count(),
            "missing_key_count": silver.filter(
                F.col("forecast_issued_at").isNull()
                | F.col("forecast_valid_date").isNull()
                | F.col("region_code").isNull()
                | F.col("grid_flat_index").isNull()
            ).count(),
        }
        quality_counts = {
            row["grid_quality_status"]: row["count"]
            for row in silver.groupBy("grid_quality_status").count().collect()
        }
        report = {
            "status": "FAIL" if any(fatal_errors.values()) else "PASS",
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "issue_count": issue_count,
            "issue_hour": ISSUE_HOUR,
            "horizon_day": HORIZON_DAY,
            "grid_count": GRID_COUNT,
            "expected_row_count": expected_row_count,
            "row_count": row_count,
            "input_paths": args.input,
            "quality_status_counts": quality_counts,
            "fatal_errors": fatal_errors,
        }
        report_path = Path(args.report)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        if report["status"] != "PASS":
            raise RuntimeError(f"D+3 Silver 병합 검증 실패: {fatal_errors}")

        (
            silver.orderBy(
                "forecast_issued_at",
                "forecast_valid_date",
                "region_code",
                "grid_flat_index",
            )
            .write.mode(args.mode)
            .partitionBy("forecast_issue_year")
            .parquet(args.output)
        )
        print("D+3 Silver merge")
        print("rows:", row_count)
        print("quality:", quality_counts)
        print("report:", report_path)
        print("PASS: 연도별 D+3 Silver를 전체 이력으로 병합했습니다.")
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
