"""Reuse validated history Silver and keep only the canonical forecast horizons."""

import argparse
import json
from datetime import date
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

SHORT_HORIZONS = (1, 2)
MID_HORIZONS = (4, 5, 6, 7)
SHORT_ISSUE_HOUR = 8
MID_ISSUE_HOUR = 6
EXPECTED_GRID_COUNT = 97
EXPECTED_REGION_COUNT = 16


def parse_args():
    parser = argparse.ArgumentParser(
        description="기존 전체 이력 Silver에서 현재 계약 범위만 재사용"
    )
    parser.add_argument("--short-input", required=True)
    parser.add_argument("--mid-input", required=True)
    parser.add_argument("--start-date", required=True)
    parser.add_argument("--end-date", required=True)
    parser.add_argument("--short-output", required=True)
    parser.add_argument("--mid-output", required=True)
    parser.add_argument("--report", required=True)
    parser.add_argument("--mode", choices=("overwrite", "append"), default="overwrite")
    return parser.parse_args()


def filter_history(
    dataframe: DataFrame,
    start_date: date,
    end_date: date,
    issue_hour: int,
    horizons: tuple[int, ...],
) -> DataFrame:
    return dataframe.filter(
        (F.to_date("forecast_issued_at") >= F.lit(start_date))
        & (F.to_date("forecast_issued_at") <= F.lit(end_date))
        & (F.hour("forecast_issued_at") == issue_hour)
        & F.col("horizon_day").isin(*horizons)
    )


def duplicate_count(dataframe: DataFrame, keys: list[str]) -> int:
    return dataframe.groupBy(*keys).count().filter(F.col("count") > 1).count()


def write_report(path: str, report: dict):
    report_path = Path(path)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def main():
    args = parse_args()
    start_date = date.fromisoformat(args.start_date)
    end_date = date.fromisoformat(args.end_date)
    if start_date > end_date:
        raise ValueError("start-date는 end-date보다 늦을 수 없습니다.")

    spark = (
        SparkSession.builder.appName("prepare-weather-history-silver")
        .config("spark.sql.session.timeZone", "Asia/Seoul")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("WARN")
    try:
        short = filter_history(
            spark.read.parquet(args.short_input),
            start_date,
            end_date,
            SHORT_ISSUE_HOUR,
            SHORT_HORIZONS,
        ).cache()
        mid = filter_history(
            spark.read.parquet(args.mid_input),
            start_date,
            end_date,
            MID_ISSUE_HOUR,
            MID_HORIZONS,
        ).cache()

        issue_count = (end_date - start_date).days + 1
        expected_short_rows = issue_count * len(SHORT_HORIZONS) * EXPECTED_GRID_COUNT
        expected_mid_rows = issue_count * len(MID_HORIZONS) * EXPECTED_REGION_COUNT
        short_rows = short.count()
        mid_rows = mid.count()
        checks = {
            "short_row_count_mismatch": short_rows != expected_short_rows,
            "mid_row_count_mismatch": mid_rows != expected_mid_rows,
            "short_duplicate_key_count": duplicate_count(
                short,
                [
                    "forecast_issued_at",
                    "forecast_valid_date",
                    "region_code",
                    "grid_flat_index",
                ],
            ),
            "mid_duplicate_key_count": duplicate_count(
                mid,
                ["forecast_issued_at", "forecast_valid_date", "region_code"],
            ),
            "short_invalid_key_count": short.filter(
                F.col("forecast_issued_at").isNull()
                | F.col("forecast_valid_date").isNull()
                | F.col("region_code").isNull()
                | F.col("grid_flat_index").isNull()
            ).count(),
            "mid_invalid_key_count": mid.filter(
                F.col("forecast_issued_at").isNull()
                | F.col("forecast_valid_date").isNull()
                | F.col("region_code").isNull()
            ).count(),
        }
        report = {
            "status": "FAIL" if any(checks.values()) else "PASS",
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "issue_count": issue_count,
            "short_issue_hour": SHORT_ISSUE_HOUR,
            "short_horizons": list(SHORT_HORIZONS),
            "short_expected_row_count": expected_short_rows,
            "short_row_count": short_rows,
            "mid_issue_hour": MID_ISSUE_HOUR,
            "mid_horizons": list(MID_HORIZONS),
            "mid_expected_row_count": expected_mid_rows,
            "mid_row_count": mid_rows,
            "fatal_errors": checks,
        }
        write_report(args.report, report)
        if report["status"] != "PASS":
            raise RuntimeError(f"날씨 이력 Silver 재사용 검증 실패: {checks}")

        (
            short.orderBy(
                "forecast_issued_at",
                "forecast_valid_date",
                "region_code",
                "grid_flat_index",
            )
            .write.mode(args.mode)
            .partitionBy("forecast_issue_year")
            .parquet(args.short_output)
        )
        (
            mid.orderBy("forecast_issued_at", "forecast_valid_date", "region_code")
            .write.mode(args.mode)
            .partitionBy("forecast_issue_year")
            .parquet(args.mid_output)
        )
        print("weather history Silver reuse")
        print("short D+1~D+2 rows:", short_rows)
        print("mid D+4~D+7 rows:", mid_rows)
        print("report:", args.report)
        print("PASS: 기존 검증 Silver에서 현재 계약 범위만 분리했습니다.")
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
