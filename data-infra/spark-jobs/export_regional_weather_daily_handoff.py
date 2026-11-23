"""검증된 지역별 일 날씨 Gold를 AI 전달용 단일 CSV로 내보낸다."""

import argparse
import csv
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from mvp_pipeline.contracts import REGIONS, WEATHER_GOLD_VERSION  # noqa: E402

OUTPUT_COLUMNS = (
    "weather_date",
    "region_code",
    "avg_temp",
    "min_temp",
    "max_temp",
    "rainfall_mean",
    "rainfall_max",
)


def parse_args():
    parser = argparse.ArgumentParser(description="AI 전달용 지역별 일 날씨 CSV 생성")
    parser.add_argument("--input", required=True, help="날씨 Gold Parquet 경로")
    parser.add_argument("--start-date", required=True, help="YYYY-MM-DD")
    parser.add_argument("--end-date", required=True, help="YYYY-MM-DD")
    parser.add_argument("--output", type=Path, required=True, help="전달 CSV")
    parser.add_argument("--report", type=Path, required=True, help="검증 JSON")
    return parser.parse_args()


def validate_date_range(start_value, end_value):
    start = datetime.strptime(start_value, "%Y-%m-%d").date()
    end = datetime.strptime(end_value, "%Y-%m-%d").date()
    if start > end:
        raise ValueError("start-date는 end-date보다 늦을 수 없습니다.")
    return start, end


def write_report(path, report):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


def file_sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def audit_written_csv(path, expected_row_count):
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        rows = list(reader)
        header = tuple(reader.fieldnames or ())
    keys = [(row["weather_date"], row["region_code"]) for row in rows]
    return {
        "utf8_bom_present": path.read_bytes().startswith(b"\xef\xbb\xbf"),
        "header_mismatch": header != OUTPUT_COLUMNS,
        "row_count_mismatch": len(rows) != expected_row_count,
        "duplicate_key_count": len(keys) - len(set(keys)),
    }


def main():
    args = parse_args()
    start_date, end_date = validate_date_range(args.start_date, args.end_date)
    expected_date_count = (end_date - start_date).days + 1
    expected_region_codes = {row["region_code"] for row in REGIONS}
    expected_row_count = expected_date_count * len(expected_region_codes)

    spark = (
        SparkSession.builder.appName("export-regional-weather-daily-handoff")
        .config("spark.sql.session.timeZone", "Asia/Seoul")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("WARN")

    try:
        gold = (
            spark.read.parquet(args.input)
            .filter(
                (F.col("weather_date") >= F.lit(start_date))
                & (F.col("weather_date") <= F.lit(end_date))
            )
            .select(*OUTPUT_COLUMNS)
            .cache()
        )
        row_count = gold.count()
        date_count = gold.select("weather_date").distinct().count()
        actual_region_codes = {
            row["region_code"]
            for row in gold.select("region_code").distinct().collect()
        }
        duplicate_key_count = (
            gold.groupBy("weather_date", "region_code")
            .count()
            .filter(F.col("count") > 1)
            .count()
        )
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
            for column in OUTPUT_COLUMNS[2:]
        }
        fatal_checks = {
            "date_count_mismatch": date_count != expected_date_count,
            "row_count_mismatch": row_count != expected_row_count,
            "region_code_set_mismatch": actual_region_codes != expected_region_codes,
            "duplicate_key_count": duplicate_key_count,
            "missing_key_count": missing_key_count,
            "negative_rainfall_count": negative_rainfall_count,
            "invalid_temperature_order_count": invalid_temperature_order_count,
        }
        report = {
            "status": "FAIL" if any(fatal_checks.values()) else "PASS",
            "input": args.input,
            "output": str(args.output),
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "expected_date_count": expected_date_count,
            "actual_date_count": date_count,
            "expected_row_count": expected_row_count,
            "actual_row_count": row_count,
            "expected_region_codes": sorted(expected_region_codes),
            "actual_region_codes": sorted(actual_region_codes),
            "missing_metric_counts": missing_metric_counts,
            "fatal_checks": fatal_checks,
            "weather_gold_version": WEATHER_GOLD_VERSION,
        }
        if report["status"] == "FAIL":
            write_report(args.report, report)
            raise RuntimeError(f"날씨 전달 CSV 사전검증 실패: {fatal_checks}")

        rows = gold.orderBy("weather_date", "region_code").collect()
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("w", encoding="utf-8-sig", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=OUTPUT_COLUMNS)
            writer.writeheader()
            for row in rows:
                values = row.asDict()
                values["weather_date"] = values["weather_date"].isoformat()
                writer.writerow(values)

        csv_audit = audit_written_csv(args.output, expected_row_count)
        csv_has_error = (not csv_audit["utf8_bom_present"]) or any(
            value for key, value in csv_audit.items() if key != "utf8_bom_present"
        )
        if csv_has_error:
            report["status"] = "FAIL"
        report["csv_audit"] = csv_audit
        report["file_size_bytes"] = args.output.stat().st_size
        report["sha256"] = file_sha256(args.output)
        if report["status"] == "PASS" and any(missing_metric_counts.values()):
            report["status"] = "PASS_WITH_WARNINGS"
        write_report(args.report, report)

        if report["status"] == "FAIL":
            raise RuntimeError(f"작성된 날씨 CSV 독립검증 실패: {csv_audit}")

        print("AI 전달용 지역별 일 날씨")
        print("date range:", start_date, "~", end_date)
        print("date count:", date_count)
        print("region count:", len(actual_region_codes))
        print("row count:", row_count)
        print("missing metrics:", missing_metric_counts)
        print("output:", args.output.resolve())
        print("validation report:", args.report.resolve())
        print("status:", report["status"])
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
