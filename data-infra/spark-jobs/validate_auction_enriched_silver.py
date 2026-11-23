"""경매 Enriched Silver의 지역·품종·물량 적격성을 검증한다."""

import argparse
import json
from pathlib import Path

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

ALLOWED_SHIPMENT_STATUSES = {
    "ELIGIBLE",
    "EXCLUDED_IMPORT",
    "EXCLUDED_IMPORT_ORIGIN",
    "EXCLUDED_OTHER",
    "EXCLUDED_OUT_OF_SCOPE",
    "EXCLUDED_PROCESSED",
    "EXCLUDED_QUANTITY_QUALITY",
    "EXCLUDED_UNKNOWN_VARIETY",
    "EXCLUDED_UNMAPPED_ORIGIN",
}

REQUIRED_COLUMNS = {
    "source_row_key",
    "settlement_date",
    "collection_code",
    "item_code",
    "target_item_code",
    "small_class_code",
    "small_class_name",
    "origin_code",
    "origin_name",
    "region_code",
    "region_name",
    "quantity_quality_flag",
    "quantity_is_usable",
    "quantity_recovered",
    "quantity_value_source",
    "shipment_quantity_kg",
    "origin_mapping_status",
    "variety_eligibility_status",
    "variety_is_eligible",
    "shipment_eligibility_status",
    "shipment_eligible",
    "eligible_shipment_quantity_kg",
}


def parse_args():
    parser = argparse.ArgumentParser(description="경매 Enriched Silver 품질 검증")

    parser.add_argument(
        "--input",
        required=True,
        help="Enriched Silver Parquet 경로",
    )

    parser.add_argument(
        "--require-known-varieties",
        action="store_true",
        help="Smoke 검증에서 UNKNOWN_VARIETY가 한 건이라도 있으면 실패",
    )

    parser.add_argument(
        "--expected-rows",
        type=int,
        default=None,
        help="예상 전체 행 개수",
    )

    parser.add_argument(
        "--report",
        type=Path,
        required=True,
        help="검증 결과 JSON 저장 경로",
    )

    return parser.parse_args()


def write_report(path, report):
    """검증 보고서를 UTF-8 JSON으로 저장한다."""

    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    path.write_text(
        json.dumps(
            report,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def main():
    args = parse_args()

    spark = (
        SparkSession.builder.appName("validate-auction-enriched-silver")
        .config(
            "spark.sql.session.timeZone",
            "Asia/Seoul",
        )
        .getOrCreate()
    )

    spark.sparkContext.setLogLevel("WARN")

    try:
        enriched = spark.read.parquet(args.input).cache()

        missing_columns = sorted(REQUIRED_COLUMNS - set(enriched.columns))

        if missing_columns:
            raise RuntimeError(f"필수 컬럼이 없습니다: {missing_columns}")

        row_count = enriched.count()

        duplicate_source_key_count = (
            enriched.groupBy("source_row_key")
            .count()
            .filter(F.col("count") > 1)
            .count()
        )

        null_shipment_eligible_count = enriched.filter(
            F.col("shipment_eligible").isNull()
        ).count()

        invalid_status_count = enriched.filter(
            F.col("shipment_eligibility_status").isNull()
            | ~F.col("shipment_eligibility_status").isin(*ALLOWED_SHIPMENT_STATUSES)
        ).count()

        eligible_flag = F.coalesce(
            F.col("shipment_eligible"),
            F.lit(False),
        )

        invalid_eligible_row_count = enriched.filter(
            eligible_flag
            & (
                (F.col("shipment_eligibility_status") != F.lit("ELIGIBLE"))
                | ~F.coalesce(F.col("quantity_is_usable"), F.lit(False))
                | (F.col("origin_mapping_status") != F.lit("MAPPED"))
                | (
                    F.coalesce(
                        F.col("variety_is_eligible"),
                        F.lit(False),
                    )
                    != F.lit(True)
                )
                | F.col("region_code").isNull()
                | F.col("region_name").isNull()
                | F.col("item_code").isNull()
                | F.col("eligible_shipment_quantity_kg").isNull()
            )
        ).count()

        invalid_excluded_row_count = enriched.filter(
            ~eligible_flag & F.col("eligible_shipment_quantity_kg").isNotNull()
        ).count()

        eligibility_flag_mismatch_count = enriched.filter(
            (F.col("shipment_eligibility_status") == F.lit("ELIGIBLE")) != eligible_flag
        ).count()

        eligible_quantity_mismatch_count = enriched.filter(
            eligible_flag
            & (
                F.abs(
                    F.col("eligible_shipment_quantity_kg")
                    - F.col("shipment_quantity_kg")
                )
                > F.lit(0.001)
            )
        ).count()

        eligible_row_count = enriched.filter(eligible_flag).count()
        recovered_quantity_row_count = enriched.filter(
            F.coalesce(F.col("quantity_recovered"), F.lit(False))
        ).count()

        unknown_variety_count = enriched.filter(
            F.col("variety_eligibility_status") == F.lit("UNKNOWN_VARIETY")
        ).count()

        unknown_variety_summary = (
            enriched.filter(
                F.col("variety_eligibility_status") == F.lit("UNKNOWN_VARIETY")
            )
            .groupBy(
                "collection_code",
                "large_class_code",
                "middle_class_code",
                "small_class_code",
                "small_class_name",
            )
            .agg(
                F.count("*").alias("row_count"),
                F.sum("shipment_quantity_kg").alias("shipment_quantity_kg"),
            )
            .orderBy(F.desc("row_count"), "collection_code", "small_class_code")
            .limit(100)
            .collect()
        )

        eligible_item_count = (
            enriched.filter(eligible_flag).select("item_code").distinct().count()
        )

        excluded_row_count = row_count - eligible_row_count

        status_summary = (
            enriched.groupBy("shipment_eligibility_status")
            .agg(
                F.count("*").alias("row_count"),
                F.sum("shipment_quantity_kg").alias("source_shipment_quantity_kg"),
                F.sum("eligible_shipment_quantity_kg").alias(
                    "eligible_shipment_quantity_kg"
                ),
            )
            .orderBy("shipment_eligibility_status")
            .collect()
        )

        item_summary = (
            enriched.groupBy(
                "item_code",
                "item_name",
            )
            .agg(
                F.count("*").alias("total_row_count"),
                F.sum(
                    F.when(
                        F.col("shipment_eligible"),
                        F.lit(1),
                    ).otherwise(F.lit(0))
                ).alias("eligible_row_count"),
                F.sum("eligible_shipment_quantity_kg").alias(
                    "eligible_shipment_quantity_kg"
                ),
            )
            .orderBy("item_code")
            .collect()
        )

        unresolved_origin_summary = (
            enriched.filter(
                F.col("shipment_eligibility_status")
                == F.lit("EXCLUDED_UNMAPPED_ORIGIN")
            )
            .groupBy("item_code", "origin_code", "origin_name")
            .agg(
                F.count("*").alias("row_count"),
                F.sum("shipment_quantity_kg").alias("shipment_quantity_kg"),
            )
            .orderBy(F.desc("shipment_quantity_kg"), "item_code", "origin_code")
            .limit(100)
            .collect()
        )

        status_counts = {
            row["shipment_eligibility_status"]: row["row_count"]
            for row in status_summary
        }

        status_quantities = {
            row["shipment_eligibility_status"]: (
                str(row["source_shipment_quantity_kg"])
                if row["source_shipment_quantity_kg"] is not None
                else None
            )
            for row in status_summary
        }

        item_results = [
            {
                "item_code": row["item_code"],
                "item_name": row["item_name"],
                "total_row_count": row["total_row_count"],
                "eligible_row_count": row["eligible_row_count"],
                "eligible_shipment_quantity_kg": (
                    str(row["eligible_shipment_quantity_kg"])
                    if row["eligible_shipment_quantity_kg"] is not None
                    else None
                ),
            }
            for row in item_summary
        ]

        unresolved_origin_results = [
            {
                "item_code": row["item_code"],
                "origin_code": row["origin_code"],
                "origin_name": row["origin_name"],
                "row_count": row["row_count"],
                "shipment_quantity_kg": str(row["shipment_quantity_kg"]),
            }
            for row in unresolved_origin_summary
        ]

        unknown_variety_results = [
            {
                "collection_code": row["collection_code"],
                "large_class_code": row["large_class_code"],
                "middle_class_code": row["middle_class_code"],
                "small_class_code": row["small_class_code"],
                "small_class_name": row["small_class_name"],
                "row_count": row["row_count"],
                "shipment_quantity_kg": (
                    str(row["shipment_quantity_kg"])
                    if row["shipment_quantity_kg"] is not None
                    else None
                ),
            }
            for row in unknown_variety_summary
        ]

        expected_row_count_mismatch = (
            args.expected_rows is not None and row_count != args.expected_rows
        )

        validation_errors = {
            "expected_row_count_mismatch": (expected_row_count_mismatch),
            "duplicate_source_key_count": (duplicate_source_key_count),
            "null_shipment_eligible_count": (null_shipment_eligible_count),
            "invalid_status_count": invalid_status_count,
            "invalid_eligible_row_count": (invalid_eligible_row_count),
            "invalid_excluded_row_count": (invalid_excluded_row_count),
            "eligibility_flag_mismatch_count": (eligibility_flag_mismatch_count),
            "eligible_quantity_mismatch_count": (eligible_quantity_mismatch_count),
            "unknown_variety_count": (
                unknown_variety_count if args.require_known_varieties else 0
            ),
        }

        report = {
            "input": args.input,
            "expected_row_count": args.expected_rows,
            "row_count": row_count,
            "eligible_row_count": eligible_row_count,
            "eligible_item_count": eligible_item_count,
            "recovered_quantity_row_count": recovered_quantity_row_count,
            "unknown_variety_count": unknown_variety_count,
            "excluded_row_count": excluded_row_count,
            "eligible_row_ratio": (
                eligible_row_count / row_count if row_count else None
            ),
            "status_counts": status_counts,
            "status_source_quantities_kg": (status_quantities),
            "item_results": item_results,
            "unknown_variety_results": unknown_variety_results,
            "unresolved_origin_results": unresolved_origin_results,
            "validation_warnings": {
                "unknown_variety_count": unknown_variety_count,
            },
            "validation_errors": validation_errors,
        }

        write_report(
            path=args.report,
            report=report,
        )

        print("=" * 60)
        print("Auction Enriched Silver Validation")
        print("row count:", row_count)
        print("expected row count:", args.expected_rows)
        print("eligible rows:", eligible_row_count)
        print("eligible item count:", eligible_item_count)
        print("recovered quantity rows:", recovered_quantity_row_count)
        print("unknown variety rows:", unknown_variety_count)
        print("excluded rows:", excluded_row_count)
        print(
            "eligible row ratio:",
            f"{report['eligible_row_ratio']:.3%}",
        )
        print(
            "duplicate source keys:",
            duplicate_source_key_count,
        )

        print()
        print("Shipment eligibility summary")
        for row in status_summary:
            print(
                row["shipment_eligibility_status"],
                "rows=",
                row["row_count"],
                "source kg=",
                row["source_shipment_quantity_kg"],
                "eligible kg=",
                row["eligible_shipment_quantity_kg"],
            )

        print()
        print("Eligible shipment by item")
        for row in item_results:
            print(
                row["item_code"],
                "total rows=",
                row["total_row_count"],
                "eligible rows=",
                row["eligible_row_count"],
                "eligible kg=",
                row["eligible_shipment_quantity_kg"],
            )

        print()
        print("Excluded row samples")
        (
            enriched.filter(~eligible_flag)
            .select(
                "item_code",
                "small_class_code",
                "small_class_name",
                "origin_code",
                "origin_name",
                "shipment_quantity_kg",
                "origin_mapping_status",
                "variety_eligibility_status",
                "shipment_eligibility_status",
            )
            .orderBy(
                "shipment_eligibility_status",
                "item_code",
            )
            .show(
                30,
                truncate=False,
            )
        )

        print("validation report:", args.report.resolve())

        failed_checks = [key for key, value in validation_errors.items() if value]

        if failed_checks:
            raise RuntimeError(f"검증 실패 항목이 있습니다: {failed_checks}")

        print("PASS: 경매 Enriched Silver의 지역·품종·물량 적격성을 확인했습니다.")

    finally:
        spark.stop()


if __name__ == "__main__":
    main()
