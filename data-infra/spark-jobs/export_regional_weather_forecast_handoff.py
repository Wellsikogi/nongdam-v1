"""검증된 지역별 D+1~D+7 예보 Gold를 AI 계약 CSV로 내보낸다."""

import argparse
import csv
import hashlib
import json
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from mvp_pipeline.contracts import REGIONS, WEATHER_FORECAST_GOLD_VERSION  # noqa: E402

OUTPUT_COLUMNS = (
    "forecast_issued_at",
    "forecast_valid_date",
    "region_code",
    "forecast_avg_temp",
    "forecast_min_temp",
    "forecast_max_temp",
    "forecast_rainfall",
    "forecast_rain_probability",
)

EXPECTED_ISSUE_HOUR_BY_HORIZON = {
    1: 8,
    2: 8,
    3: 23,
    4: 6,
    5: 6,
    6: 6,
    7: 6,
}


def parse_args():
    parser = argparse.ArgumentParser(description="AI 전달용 지역별 D+1~D+7 예보 CSV")
    parser.add_argument("--input", required=True, help="지역별 예보 Gold Parquet")
    parser.add_argument("--start-date", required=True, help="발표 시작일 YYYY-MM-DD")
    parser.add_argument("--end-date", required=True, help="발표 종료일 YYYY-MM-DD")
    parser.add_argument("--output", type=Path, required=True, help="전달 CSV")
    parser.add_argument("--report", type=Path, required=True, help="검증 JSON")
    return parser.parse_args()


def validate_date_range(start_value: str, end_value: str):
    start = datetime.strptime(start_value, "%Y-%m-%d").date()
    end = datetime.strptime(end_value, "%Y-%m-%d").date()
    if start > end:
        raise ValueError("start-date는 end-date보다 늦을 수 없습니다.")
    return start, end


def write_report(path: Path, report: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


def file_sha256(path: Path):
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def audit_csv(path: Path, expected_row_count: int):
    horizons_by_issue_date_region = defaultdict(set)
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        keys = []
        row_count = 0
        previous_sort_key = None
        out_of_order_count = 0
        invalid_snapshot_hour_count = 0
        invalid_horizon_count = 0
        for row in reader:
            row_count += 1
            snapshot_at = datetime.fromisoformat(row["forecast_issued_at"])
            valid_date = datetime.strptime(
                row["forecast_valid_date"], "%Y-%m-%d"
            ).date()
            issue_date = snapshot_at.date()
            key = (
                issue_date.isoformat(),
                row["forecast_valid_date"],
                int(row["region_code"]),
            )
            keys.append(key)
            if previous_sort_key is not None and key < previous_sort_key:
                out_of_order_count += 1
            previous_sort_key = key

            horizon = (valid_date - issue_date).days
            if horizon not in range(1, 8):
                invalid_horizon_count += 1
            elif snapshot_at.hour != EXPECTED_ISSUE_HOUR_BY_HORIZON[horizon]:
                invalid_snapshot_hour_count += 1
            horizons_by_issue_date_region[(issue_date, row["region_code"])].add(horizon)
        header = tuple(reader.fieldnames or ())
    incomplete_snapshot_region_count = sum(
        horizons != set(range(1, 8))
        for horizons in horizons_by_issue_date_region.values()
    )
    return {
        "utf8_bom_present": path.read_bytes()[:3] == b"\xef\xbb\xbf",
        "header_mismatch": header != OUTPUT_COLUMNS,
        "row_count_mismatch": row_count != expected_row_count,
        "duplicate_key_count": row_count - len(set(keys)),
        "out_of_order_count": out_of_order_count,
        "invalid_snapshot_hour_count": invalid_snapshot_hour_count,
        "invalid_horizon_count": invalid_horizon_count,
        "incomplete_snapshot_region_count": incomplete_snapshot_region_count,
    }


def main():
    args = parse_args()
    start_date, end_date = validate_date_range(args.start_date, args.end_date)
    expected_issue_count = (end_date - start_date).days + 1
    expected_row_count = expected_issue_count * 7 * len(REGIONS)
    spark = (
        SparkSession.builder.appName("export-regional-weather-forecast-handoff")
        .config("spark.sql.session.timeZone", "Asia/Seoul")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("WARN")
    try:
        data = (
            spark.read.parquet(args.input)
            .filter(
                (F.to_date("forecast_issued_at") >= F.lit(start_date))
                & (F.to_date("forecast_issued_at") <= F.lit(end_date))
            )
            .cache()
        )
        row_count = data.count()
        duplicate_count = (
            data.groupBy("forecast_issued_at", "forecast_valid_date", "region_code")
            .count()
            .filter(F.col("count") > 1)
            .count()
        )
        actual_regions = {
            row["region_code"]
            for row in data.select("region_code").distinct().collect()
        }
        expected_regions = {row["region_code"] for row in REGIONS}
        source_versions = {
            row["weather_forecast_gold_version"]
            for row in data.select("weather_forecast_gold_version").distinct().collect()
        }
        fatal_checks = {
            "row_count_mismatch": row_count != expected_row_count,
            "duplicate_key_count": duplicate_count,
            "region_code_set_mismatch": actual_regions != expected_regions,
            "gold_version_mismatch": source_versions != {WEATHER_FORECAST_GOLD_VERSION},
        }
        report = {
            "status": "FAIL" if any(fatal_checks.values()) else "PASS",
            "input": args.input,
            "output": str(args.output),
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "expected_row_count": expected_row_count,
            "actual_row_count": row_count,
            "output_columns": list(OUTPUT_COLUMNS),
            "fatal_checks": fatal_checks,
            "weather_forecast_gold_version": WEATHER_FORECAST_GOLD_VERSION,
        }
        if report["status"] == "FAIL":
            write_report(args.report, report)
            raise RuntimeError(f"예보 전달 CSV 사전검증 실패: {fatal_checks}")

        rows = (
            data.select(
                F.concat(
                    F.date_format("forecast_issued_at", "yyyy-MM-dd'T'HH:mm:ss"),
                    F.lit("+09:00"),
                ).alias("forecast_issued_at"),
                F.date_format("forecast_valid_date", "yyyy-MM-dd").alias(
                    "forecast_valid_date"
                ),
                *OUTPUT_COLUMNS[2:],
            )
            # 발표시각은 원천별 실제 시각(06/08/23시)을 보존하되, 전달 행은
            # 발표일 안에서 D+1부터 D+7까지 순서대로 정렬한다.
            .orderBy(
                F.to_date("forecast_issued_at"),
                "forecast_valid_date",
                "region_code",
            )
            .toLocalIterator()
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("w", encoding="utf-8-sig", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=OUTPUT_COLUMNS)
            writer.writeheader()
            for row in rows:
                writer.writerow(row.asDict())

        csv_audit = audit_csv(args.output, expected_row_count)
        csv_has_error = (not csv_audit["utf8_bom_present"]) or any(
            value for key, value in csv_audit.items() if key != "utf8_bom_present"
        )
        report["csv_audit"] = csv_audit
        report["file_size_bytes"] = args.output.stat().st_size
        report["sha256"] = file_sha256(args.output)
        if csv_has_error:
            report["status"] = "FAIL"
        write_report(args.report, report)
        if report["status"] == "FAIL":
            raise RuntimeError(f"작성된 예보 CSV 검증 실패: {csv_audit}")

        print("AI 전달용 지역별 날씨예보")
        print("rows:", row_count)
        print("output:", args.output.resolve())
        print("report:", args.report.resolve())
        print("PASS: 계약 컬럼의 D+1~D+7 날씨예보 CSV를 생성했습니다.")
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
