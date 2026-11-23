"""검증된 지역별 월 출하량 Gold를 AI 전달용 단일 CSV로 내보낸다."""

import argparse
import csv
import json
from datetime import date
from pathlib import Path

from pyspark.sql import SparkSession, Window
from pyspark.sql import functions as F

DEFAULT_ITEM_MASTER = Path("data/mvp/gold/item_master.csv")
DEFAULT_REGION_MASTER = Path("data/mvp/gold/region_master.csv")
EXPECTED_CONTRACT_VERSION = "v0.2"
EXPECTED_GOLD_VERSION = "mvp_regional_shipment_v4"
EXPECTED_ORIGIN_VERSION = "mvp_origin_region_v2"
EXPECTED_VARIETY_VERSION = "operational_auction_variety_v1"
SHARE_TOLERANCE = 0.000001
USABLE_STATUSES = (
    "COMPLETE",
    "USABLE_PARTIAL_MAPPING",
    "USABLE_PARTIAL_QUANTITY",
    "USABLE_REPORTED_TOTAL",
)

CONTRACT_COLUMNS = (
    "shipment_month",
    "item_code",
    "region_code",
    "shipment_qty_kg",
    "shipment_share",
    "mapped_shipment_qty_kg",
    "unmapped_origin_qty_kg",
    "unknown_variety_qty_kg",
    "invalid_quantity_row_count",
    "shipment_mapping_coverage",
    "shipment_data_status",
    "source_collection_complete",
    "shipment_available_at",
)

TRACEABILITY_COLUMNS = (
    "data_contract_version",
    "shipment_gold_version",
    "origin_mapping_version",
    "variety_eligibility_version",
)

OUTPUT_COLUMNS = CONTRACT_COLUMNS + TRACEABILITY_COLUMNS


def parse_args():
    parser = argparse.ArgumentParser(description="AI 전달용 월별 지역 출하량 CSV 생성")
    parser.add_argument("--input", required=True, help="출하량 Gold Parquet 루트")
    parser.add_argument("--start-month", required=True, help="시작 월 YYYY-MM")
    parser.add_argument("--end-month", required=True, help="종료 월 YYYY-MM")
    parser.add_argument("--output", type=Path, required=True, help="전달 CSV")
    parser.add_argument("--report", type=Path, required=True, help="전달 검증 JSON")
    parser.add_argument(
        "--item-master",
        type=Path,
        default=DEFAULT_ITEM_MASTER,
        help="활성 품목 기준 CSV",
    )
    parser.add_argument(
        "--region-master",
        type=Path,
        default=DEFAULT_REGION_MASTER,
        help="지역 기준 CSV",
    )
    parser.add_argument(
        "--allow-incomplete",
        action="store_true",
        help=(
            "미완전 월·품목을 계약상 NaN 상태로 포함한다. "
            "엄격 검증이 기본이며 AI 임시 전달에만 명시적으로 사용한다."
        ),
    )
    return parser.parse_args()


def parse_month(value):
    try:
        year_text, month_text = value.split("-", maxsplit=1)
        return date(int(year_text), int(month_text), 1)
    except (AttributeError, TypeError, ValueError) as error:
        raise ValueError(f"잘못된 월 형식입니다: {value!r}") from error


def month_count(start_month, end_month):
    if start_month > end_month:
        raise ValueError("start-month는 end-month보다 늦을 수 없습니다.")
    return (
        (end_month.year - start_month.year) * 12
        + end_month.month
        - start_month.month
        + 1
    )


def write_report(path, report):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def load_master_codes(path, code_field):
    """기준 CSV에서 비어 있지 않은 고유 코드를 읽는다."""
    if not path.exists():
        raise RuntimeError(f"기준 CSV가 없습니다: {path.resolve()}")
    with path.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    if not rows or code_field not in rows[0]:
        raise RuntimeError(f"기준 CSV에 {code_field}가 없습니다: {path.resolve()}")
    if "is_active" in rows[0]:
        active_values = {"1", "true", "yes", "y"}
        rows = [
            row
            for row in rows
            if str(row.get("is_active", "")).strip().lower() in active_values
        ]
    codes = [str(row.get(code_field, "")).strip() for row in rows]
    if any(not code for code in codes):
        raise RuntimeError(f"기준 CSV의 {code_field}가 비었습니다: {path.resolve()}")
    if len(codes) != len(set(codes)):
        raise RuntimeError(f"기준 CSV의 {code_field}가 중복됐습니다: {path.resolve()}")
    return set(codes)


def build_failure_checks(checks, allow_incomplete):
    """전달 모드에 따라 실패로 볼 검사만 반환한다."""
    failure_keys = (
        "month_count_mismatch",
        "row_count_mismatch",
        "item_code_set_mismatch",
        "region_code_set_mismatch",
        "duplicate_key_count",
        "version_mismatch_count",
        "null_complete_value_count",
        "nonnull_incomplete_value_count",
        "negative_complete_quantity_group_count",
        "invalid_share_group_count",
        "negative_mapped_quantity_count",
        "invalid_mapping_coverage_count",
    )
    if not allow_incomplete:
        failure_keys += ("incomplete_row_count", "null_contract_value_count")
    return {key: checks[key] for key in failure_keys if checks[key]}


def main():
    args = parse_args()
    start_month = parse_month(args.start_month)
    end_month = parse_month(args.end_month)
    expected_month_count = month_count(start_month, end_month)
    expected_item_codes = load_master_codes(args.item_master, "item_code")
    expected_region_codes = load_master_codes(args.region_master, "region_code")
    expected_row_count = (
        expected_month_count * len(expected_item_codes) * len(expected_region_codes)
    )

    spark = (
        SparkSession.builder.appName("export-regional-shipment-monthly-handoff")
        .config("spark.sql.session.timeZone", "Asia/Seoul")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("WARN")

    try:
        source = (
            spark.read.option("recursiveFileLookup", "true")
            .parquet(args.input)
            .filter(
                (F.col("shipment_month") >= F.lit(start_month.isoformat()))
                & (F.col("shipment_month") <= F.lit(end_month.isoformat()))
            )
        )
        metadata_defaulted_row_count = source.filter(
            F.col("origin_mapping_version").isNull()
            | F.col("variety_eligibility_version").isNull()
        ).count()
        gold = (
            source.withColumn(
                "origin_mapping_version",
                F.coalesce(
                    F.col("origin_mapping_version"), F.lit(EXPECTED_ORIGIN_VERSION)
                ),
            )
            .withColumn(
                "variety_eligibility_version",
                F.coalesce(
                    F.col("variety_eligibility_version"),
                    F.lit(EXPECTED_VARIETY_VERSION),
                ),
            )
            .cache()
        )

        complete = F.col("shipment_data_status").isin(*USABLE_STATUSES)
        item_month_window = Window.partitionBy("shipment_month", "item_code")
        gold = gold.withColumn(
            "_item_month_quantity_total",
            F.sum("shipment_qty_kg").over(item_month_window),
        )
        contract_value_is_null = (
            F.col("shipment_qty_kg").isNull() | F.col("shipment_share").isNull()
        )
        contract_value_is_present = (
            F.col("shipment_qty_kg").isNotNull() | F.col("shipment_share").isNotNull()
        )

        row_count = gold.count()
        actual_month_count = gold.select("shipment_month").distinct().count()
        actual_item_codes = {
            str(row["item_code"])
            for row in gold.select("item_code").distinct().collect()
        }
        actual_region_codes = {
            str(row["region_code"])
            for row in gold.select("region_code").distinct().collect()
        }
        duplicate_key_count = (
            gold.groupBy("shipment_month", "item_code", "region_code")
            .count()
            .filter(F.col("count") > 1)
            .count()
        )
        incomplete_row_count = gold.filter(~complete).count()
        null_contract_value_count = gold.filter(contract_value_is_null).count()
        null_complete_value_count = gold.filter(
            complete
            & (
                F.col("shipment_qty_kg").isNull()
                | (
                    (F.col("_item_month_quantity_total") > F.lit(0))
                    & F.col("shipment_share").isNull()
                )
            )
        ).count()
        nonnull_incomplete_value_count = gold.filter(
            (~complete) & contract_value_is_present
        ).count()
        version_mismatch_count = gold.filter(
            (F.col("data_contract_version") != F.lit(EXPECTED_CONTRACT_VERSION))
            | (F.col("shipment_gold_version") != F.lit(EXPECTED_GOLD_VERSION))
            | (F.col("origin_mapping_version") != F.lit(EXPECTED_ORIGIN_VERSION))
            | (F.col("variety_eligibility_version") != F.lit(EXPECTED_VARIETY_VERSION))
        ).count()
        negative_complete_quantity_group_count = (
            gold.filter(complete)
            .select(
                "shipment_month",
                "item_code",
                "_item_month_quantity_total",
            )
            .distinct()
            .filter(F.col("_item_month_quantity_total") < F.lit(0))
            .count()
        )
        negative_mapped_quantity_count = gold.filter(
            F.col("mapped_shipment_qty_kg") < F.lit(0)
        ).count()
        invalid_mapping_coverage_count = gold.filter(
            F.col("shipment_mapping_coverage").isNotNull()
            & (
                (F.col("shipment_mapping_coverage") < F.lit(0))
                | (F.col("shipment_mapping_coverage") > F.lit(1))
            )
        ).count()
        invalid_share_group_count = (
            gold.filter(complete)
            .groupBy("shipment_month", "item_code")
            .agg(
                F.sum("shipment_qty_kg").alias("total_quantity"),
                F.sum("shipment_share").alias("share_sum"),
            )
            .filter(
                (F.col("total_quantity") > F.lit(0))
                & (F.abs(F.col("share_sum") - F.lit(1)) > F.lit(SHARE_TOLERANCE))
            )
            .count()
        )

        incomplete_item_months = [
            {
                "shipment_month": row["shipment_month"].isoformat(),
                "item_code": row["item_code"],
                "shipment_data_status": row["shipment_data_status"],
                "unmapped_origin_qty_kg": float(row["unmapped_origin_qty_kg"] or 0),
                "unknown_variety_qty_kg": float(row["unknown_variety_qty_kg"] or 0),
                "invalid_quantity_row_count": int(
                    row["invalid_quantity_row_count"] or 0
                ),
                "shipment_mapping_coverage": row["shipment_mapping_coverage"],
                "nonpositive_net_quantity": (row["invalid_mapped_region_count"] > 0),
                "invalid_mapped_region_count": row["invalid_mapped_region_count"],
            }
            for row in (
                gold.filter(~complete)
                .groupBy("shipment_month", "item_code")
                .agg(
                    F.first("shipment_data_status").alias("shipment_data_status"),
                    F.first("unmapped_origin_qty_kg").alias("unmapped_origin_qty_kg"),
                    F.first("unknown_variety_qty_kg").alias("unknown_variety_qty_kg"),
                    F.first("invalid_quantity_row_count").alias(
                        "invalid_quantity_row_count"
                    ),
                    F.first("shipment_mapping_coverage").alias(
                        "shipment_mapping_coverage"
                    ),
                    F.sum("mapped_shipment_qty_kg").alias("mapped_shipment_qty_kg"),
                    F.sum(
                        F.when(
                            F.col("mapped_shipment_qty_kg").isNull(), F.lit(1)
                        ).otherwise(F.lit(0))
                    ).alias("invalid_mapped_region_count"),
                )
                .orderBy("shipment_month", "item_code")
                .collect()
            )
        ]

        checks = {
            "month_count_mismatch": actual_month_count != expected_month_count,
            "row_count_mismatch": row_count != expected_row_count,
            "item_code_set_mismatch": actual_item_codes != expected_item_codes,
            "region_code_set_mismatch": actual_region_codes != expected_region_codes,
            "duplicate_key_count": duplicate_key_count,
            "incomplete_row_count": incomplete_row_count,
            "null_contract_value_count": null_contract_value_count,
            "null_complete_value_count": null_complete_value_count,
            "nonnull_incomplete_value_count": nonnull_incomplete_value_count,
            "version_mismatch_count": version_mismatch_count,
            "negative_complete_quantity_group_count": (
                negative_complete_quantity_group_count
            ),
            "invalid_share_group_count": invalid_share_group_count,
            "negative_mapped_quantity_count": negative_mapped_quantity_count,
            "invalid_mapping_coverage_count": invalid_mapping_coverage_count,
        }
        failure_checks = build_failure_checks(checks, args.allow_incomplete)
        has_error = bool(failure_checks)
        has_warning = bool(incomplete_item_months)
        report = {
            "status": (
                "FAIL" if has_error else "PASS_WITH_WARNINGS" if has_warning else "PASS"
            ),
            "handoff_mode": (
                "PROVISIONAL_ALLOW_INCOMPLETE" if args.allow_incomplete else "STRICT"
            ),
            "input": args.input,
            "output": str(args.output),
            "start_month": args.start_month,
            "end_month": args.end_month,
            "expected_month_count": expected_month_count,
            "actual_month_count": actual_month_count,
            "expected_row_count": expected_row_count,
            "actual_row_count": row_count,
            "expected_item_codes": sorted(expected_item_codes),
            "actual_item_codes": sorted(actual_item_codes),
            "expected_region_codes": sorted(expected_region_codes),
            "actual_region_codes": sorted(actual_region_codes),
            "contract_columns": list(CONTRACT_COLUMNS),
            "output_columns": list(OUTPUT_COLUMNS),
            "traceability_columns": list(TRACEABILITY_COLUMNS),
            "metadata_defaulted_row_count": metadata_defaulted_row_count,
            "versions": {
                "data_contract_version": EXPECTED_CONTRACT_VERSION,
                "shipment_gold_version": EXPECTED_GOLD_VERSION,
                "origin_mapping_version": EXPECTED_ORIGIN_VERSION,
                "variety_eligibility_version": EXPECTED_VARIETY_VERSION,
            },
            "checks": checks,
            "failure_checks": failure_checks,
            "incomplete_item_months": incomplete_item_months,
        }
        write_report(args.report, report)

        if has_error:
            raise RuntimeError(
                "AI 전달용 출하량 데이터 검증에 실패했습니다. "
                f"보고서 확인: {args.report}"
            )

        rows = (
            gold.select(*OUTPUT_COLUMNS)
            .orderBy("shipment_month", "item_code", "region_code")
            .collect()
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("w", encoding="utf-8-sig", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=OUTPUT_COLUMNS)
            writer.writeheader()
            for row in rows:
                values = row.asDict()
                values["shipment_month"] = values["shipment_month"].isoformat()
                writer.writerow(values)

        print("AI 전달용 지역별 월 출하량")
        print("month range:", args.start_month, "~", args.end_month)
        print("month count:", actual_month_count)
        print("row count:", row_count)
        print("incomplete item-month count:", len(incomplete_item_months))
        print("output:", args.output.resolve())
        print("validation report:", args.report.resolve())
        if has_warning:
            print(
                "PASS WITH WARNINGS: 계약상 NaN인 미완전 월·품목을 "
                "명시적으로 포함한 임시 전달 CSV를 생성했습니다."
            )
        else:
            print("PASS: 계약 검증을 통과한 단일 UTF-8 CSV를 생성했습니다.")
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
