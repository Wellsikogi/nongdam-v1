"""Validate compact weather history Silver/Gold after HDFS publication."""

import argparse
import json
from datetime import date
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

FORECAST_START = date(2023, 8, 2)
FORECAST_END = date(2026, 7, 31)
OBSERVED_START = date(2023, 8, 1)
OBSERVED_END = date(2026, 7, 31)
REGION_COUNT = 16
GRID_COUNT = 97
STATION_COUNT = 97
EXPECTED_ASOS_ROWS = 106308
GOLD_VERSION = "mvp_regional_weather_forecast_v3"


def parse_args():
    parser = argparse.ArgumentParser(description="HDFS 날씨 이력 Silver·Gold 최종검증")
    parser.add_argument("--hdfs-root", default="hdfs://namenode:9000/nongdam/dev")
    parser.add_argument("--report", required=True)
    return parser.parse_args()


def duplicate_count(dataframe: DataFrame, keys: list[str]) -> int:
    return dataframe.groupBy(*keys).count().filter(F.col("count") > 1).count()


def main():
    args = parse_args()
    root = args.hdfs_root.rstrip("/")
    paths = {
        "asos": f"{root}/silver/weather/history/asos_station_daily",
        "short_d12": f"{root}/silver/weather/history/short_forecast_d12_08",
        "short_d3": f"{root}/silver/weather/history/short_forecast_d3_23",
        "mid": f"{root}/silver/weather/history/mid_forecast_d4_d7",
        "observed": f"{root}/gold/weather/history/observed",
        "forecast": f"{root}/gold/weather/history/forecast",
    }
    spark = (
        SparkSession.builder.appName("validate-weather-history-hdfs")
        .config("spark.sql.session.timeZone", "Asia/Seoul")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("WARN")
    try:
        frames = {
            name: spark.read.parquet(path).cache() for name, path in paths.items()
        }
        forecast_days = (FORECAST_END - FORECAST_START).days + 1
        observed_days = (OBSERVED_END - OBSERVED_START).days + 1
        expected_counts = {
            # Four station-date rows are absent in the source history. The
            # observed Gold keeps all region-date rows and flags the partial
            # station coverage instead of fabricating observations.
            "asos": EXPECTED_ASOS_ROWS,
            "short_d12": forecast_days * 2 * GRID_COUNT,
            "short_d3": forecast_days * GRID_COUNT,
            "mid": forecast_days * 4 * REGION_COUNT,
            "observed": observed_days * REGION_COUNT,
            "forecast": forecast_days * 7 * REGION_COUNT,
        }
        row_counts = {name: frame.count() for name, frame in frames.items()}
        forecast = frames["forecast"]
        source_counts = {
            row["forecast_source"]: row["count"]
            for row in forecast.groupBy("forecast_source").count().collect()
        }
        expected_source_counts = {
            "SHORT_GRID_08_D12": forecast_days * 2 * REGION_COUNT,
            "SHORT_GRID_23_D3": forecast_days * REGION_COUNT,
            "MID_REGIONAL": forecast_days * 4 * REGION_COUNT,
        }
        versions = {
            row["weather_forecast_gold_version"]
            for row in forecast.select("weather_forecast_gold_version")
            .distinct()
            .collect()
        }
        fatal_errors = {
            "row_count_mismatches": {
                name: {"actual": row_counts[name], "expected": expected}
                for name, expected in expected_counts.items()
                if row_counts[name] != expected
            },
            "asos_duplicate_count": duplicate_count(
                frames["asos"], ["weather_date", "station_id"]
            ),
            "short_d12_duplicate_count": duplicate_count(
                frames["short_d12"],
                [
                    "forecast_issued_at",
                    "forecast_valid_date",
                    "region_code",
                    "grid_flat_index",
                ],
            ),
            "short_d3_duplicate_count": duplicate_count(
                frames["short_d3"],
                [
                    "forecast_issued_at",
                    "forecast_valid_date",
                    "region_code",
                    "grid_flat_index",
                ],
            ),
            "mid_duplicate_count": duplicate_count(
                frames["mid"],
                ["forecast_issued_at", "forecast_valid_date", "region_code"],
            ),
            "observed_duplicate_count": duplicate_count(
                frames["observed"], ["weather_date", "region_code"]
            ),
            "forecast_duplicate_count": duplicate_count(
                forecast, ["forecast_issued_at", "forecast_valid_date", "region_code"]
            ),
            "forecast_bundle_duplicate_count": (
                forecast.groupBy(
                    F.to_date("bundle_available_at").alias("bundle_date"),
                    "forecast_valid_date",
                    "region_code",
                )
                .count()
                .filter(F.col("count") > 1)
                .count()
            ),
            "source_count_mismatch": source_counts != expected_source_counts,
            "forecast_version_mismatch": versions != {GOLD_VERSION},
            "invalid_source_hour_count": forecast.filter(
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
            ).count(),
            "invalid_bundle_hour_count": forecast.filter(
                F.hour("bundle_available_at") != 23
            ).count(),
            "asos_station_count_mismatch": (
                frames["asos"].select("station_id").distinct().count() != STATION_COUNT
            ),
        }
        report = {
            "status": "FAIL" if any(fatal_errors.values()) else "PASS",
            "forecast_start_date": FORECAST_START.isoformat(),
            "forecast_end_date": FORECAST_END.isoformat(),
            "observed_start_date": OBSERVED_START.isoformat(),
            "observed_end_date": OBSERVED_END.isoformat(),
            "paths": paths,
            "expected_row_counts": expected_counts,
            "row_counts": row_counts,
            "asos_missing_station_date_rows": (
                observed_days * STATION_COUNT - row_counts["asos"]
            ),
            "expected_source_counts": expected_source_counts,
            "source_counts": source_counts,
            "forecast_versions": sorted(versions),
            "fatal_errors": fatal_errors,
        }
        report_path = Path(args.report)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        if report["status"] != "PASS":
            raise RuntimeError(f"HDFS 날씨 이력 검증 실패: {fatal_errors}")
        print("HDFS weather history validation")
        print("rows:", row_counts)
        print("sources:", source_counts)
        print("report:", report_path)
        print("PASS: HDFS 날씨 이력 Silver·Gold를 검증했습니다.")
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
