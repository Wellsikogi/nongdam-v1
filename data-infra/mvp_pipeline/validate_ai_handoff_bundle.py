"""AI 전달용 6개 계약 CSV를 한 번에 독립 검증한다."""

import argparse
import csv
import hashlib
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from mvp_pipeline.common import configure_utf8_stdio, write_json
from mvp_pipeline.contracts import REGIONS
from mvp_pipeline.reference_data import load_operational_item_scope

START_DATE = "2023-08-01"
END_DATE = "2026-07-31"
EXPECTED_REGIONS = {str(row["region_code"]) for row in REGIONS}
FORECAST_START_DATE = "2023-08-02"
EXPECTED_FORECAST_ISSUE_HOUR_BY_HORIZON = {
    1: 8,
    2: 8,
    3: 23,
    4: 6,
    5: 6,
    6: 6,
    7: 6,
}


@dataclass(frozen=True)
class CsvContract:
    name: str
    filename: str
    fields: tuple[str, ...]
    key_fields: tuple[str, ...]
    expected_rows: int
    date_field: str | None = None
    expected_min_date: str | None = None
    expected_max_date: str | None = None
    item_field: str | None = None
    region_field: str | None = None


def build_contracts(expected_item_count):
    daily_date_count = (
        date.fromisoformat(END_DATE) - date.fromisoformat(START_DATE)
    ).days + 1
    forecast_issue_date_count = (
        date.fromisoformat(END_DATE) - date.fromisoformat(FORECAST_START_DATE)
    ).days + 1
    month_count = 36
    region_count = len(EXPECTED_REGIONS)
    return (
        CsvContract(
            "item_master",
            "item_master.csv",
            ("item_code", "item_name"),
            ("item_code",),
            expected_item_count,
            item_field="item_code",
        ),
        CsvContract(
            "region_master",
            "region_master.csv",
            ("region_code", "region_name"),
            ("region_code",),
            region_count,
            region_field="region_code",
        ),
        CsvContract(
            "price_daily",
            "price_daily_2023_08_2026_07.csv",
            (
                "date",
                "item_code",
                "retail_price_mean",
                "wholesale_price_mean",
                "retail_valid_city_count",
                "retail_available_weight_min",
                "retail_mapped_variety_coverage",
                "retail_low_weight_city_count",
                "retail_price_status",
                "wholesale_available_weight",
                "wholesale_national_mapping_coverage",
                "wholesale_price_status",
                "weight_reference_start",
                "weight_reference_end",
                "price_weight_version",
                "price_weight_mode",
                "weight_history_status",
                "price_gold_version",
            ),
            ("date", "item_code"),
            daily_date_count * expected_item_count,
            "date",
            START_DATE,
            END_DATE,
            "item_code",
        ),
        CsvContract(
            "regional_shipment_monthly",
            "regional_shipment_monthly_2023_08_2026_07.csv",
            (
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
                "data_contract_version",
                "shipment_gold_version",
                "origin_mapping_version",
                "variety_eligibility_version",
            ),
            ("shipment_month", "item_code", "region_code"),
            month_count * expected_item_count * region_count,
            "shipment_month",
            START_DATE,
            "2026-07-01",
            "item_code",
            "region_code",
        ),
        CsvContract(
            "regional_weather_daily",
            "regional_weather_daily_2023_08_2026_07.csv",
            (
                "weather_date",
                "region_code",
                "avg_temp",
                "min_temp",
                "max_temp",
                "rainfall_mean",
                "rainfall_max",
            ),
            ("weather_date", "region_code"),
            daily_date_count * region_count,
            "weather_date",
            START_DATE,
            END_DATE,
            region_field="region_code",
        ),
        CsvContract(
            "regional_weather_forecast",
            "regional_weather_forecast_2023_08_2026_07.csv",
            (
                "forecast_issued_at",
                "forecast_valid_date",
                "region_code",
                "forecast_avg_temp",
                "forecast_min_temp",
                "forecast_max_temp",
                "forecast_rainfall",
                "forecast_rain_probability",
            ),
            ("forecast_issued_at", "forecast_valid_date", "region_code"),
            forecast_issue_date_count * 7 * region_count,
            "forecast_issued_at",
            FORECAST_START_DATE,
            END_DATE,
            region_field="region_code",
        ),
    )


def parse_args():
    parser = argparse.ArgumentParser(description="AI 전달용 6개 CSV 최종 계약검사")
    parser.add_argument("--input", type=Path, default=Path("data/mvp/handoff"))
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("data/mvp/quality/ai_handoff_bundle_validation.json"),
    )
    parser.add_argument(
        "--operational-items",
        type=Path,
        default=Path("config/operational_item_scope.csv"),
        help="활성 운영 품목 기준 CSV",
    )
    return parser.parse_args()


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_csv(path: Path, contract: CsvContract, expected_items):
    errors = []
    keys = set()
    duplicate_key_count = 0
    items = set()
    regions = set()
    dates = []
    null_counts = {field: 0 for field in contract.fields}
    forecast_horizons = defaultdict(set)
    forecast_checks = {
        "invalid_snapshot_hour_count": 0,
        "invalid_horizon_count": 0,
        "out_of_order_count": 0,
        "missing_d1_to_d7_min_max_count": 0,
        "missing_d1_to_d3_rainfall_count": 0,
        "missing_d4_to_d7_rain_probability_count": 0,
        "unexpected_d4_to_d7_avg_or_rainfall_count": 0,
    }
    previous_forecast_sort_key = None
    semantic_checks = defaultdict(int)

    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        actual_fields = tuple(reader.fieldnames or ())
        if actual_fields != contract.fields:
            errors.append(
                {
                    "check": "header",
                    "expected": contract.fields,
                    "actual": actual_fields,
                }
            )
        for row in reader:
            key = tuple(row.get(field, "") for field in contract.key_fields)
            if key in keys:
                duplicate_key_count += 1
            keys.add(key)
            for field in contract.fields:
                if row.get(field, "") == "":
                    null_counts[field] += 1
            if contract.item_field:
                items.add(row.get(contract.item_field, ""))
            if contract.region_field:
                regions.add(row.get(contract.region_field, ""))
            if contract.date_field:
                dates.append(row.get(contract.date_field, "")[:10])
            if contract.name == "regional_weather_forecast":
                snapshot_at = datetime.fromisoformat(row["forecast_issued_at"])
                valid_date = date.fromisoformat(row["forecast_valid_date"])
                region_code = int(row["region_code"])
                issue_date = snapshot_at.date()
                sort_key = (issue_date, valid_date, region_code)
                if (
                    previous_forecast_sort_key is not None
                    and sort_key < previous_forecast_sort_key
                ):
                    forecast_checks["out_of_order_count"] += 1
                previous_forecast_sort_key = sort_key
                horizon = (valid_date - issue_date).days
                if horizon not in range(1, 8):
                    forecast_checks["invalid_horizon_count"] += 1
                elif (
                    snapshot_at.hour != EXPECTED_FORECAST_ISSUE_HOUR_BY_HORIZON[horizon]
                ):
                    forecast_checks["invalid_snapshot_hour_count"] += 1
                forecast_horizons[(issue_date, region_code)].add(horizon)
                if horizon in range(1, 8) and (
                    row["forecast_min_temp"] == "" or row["forecast_max_temp"] == ""
                ):
                    forecast_checks["missing_d1_to_d7_min_max_count"] += 1
                if horizon in range(1, 4) and row["forecast_rainfall"] == "":
                    forecast_checks["missing_d1_to_d3_rainfall_count"] += 1
                if horizon in range(4, 8) and row["forecast_rain_probability"] == "":
                    forecast_checks["missing_d4_to_d7_rain_probability_count"] += 1
                if horizon in range(4, 8) and (
                    row["forecast_avg_temp"] != "" or row["forecast_rainfall"] != ""
                ):
                    forecast_checks["unexpected_d4_to_d7_avg_or_rainfall_count"] += 1
            elif contract.name == "price_daily":
                retail_complete = row["retail_price_status"] == "COMPLETE"
                wholesale_complete = row["wholesale_price_status"] == "COMPLETE"
                if retail_complete != (row["retail_price_mean"] != ""):
                    semantic_checks["retail_status_value_mismatch_count"] += 1
                if wholesale_complete != (row["wholesale_price_mean"] != ""):
                    semantic_checks["wholesale_status_value_mismatch_count"] += 1
                if any(
                    "EQUAL_WEIGHT" in value
                    for value in (
                        row["retail_price_status"],
                        row["wholesale_price_status"],
                        row["price_weight_mode"],
                    )
                ):
                    semantic_checks["equal_weight_fallback_count"] += 1
                if row["weight_reference_end"]:
                    reference_end = date.fromisoformat(row["weight_reference_end"])
                    price_date = date.fromisoformat(row["date"])
                    if reference_end.year >= price_date.year:
                        semantic_checks["future_or_same_year_weight_count"] += 1
            elif contract.name == "regional_shipment_monthly":
                complete = row["shipment_data_status"] in {
                    "COMPLETE",
                    "USABLE_PARTIAL_MAPPING",
                    "USABLE_PARTIAL_QUANTITY",
                    "USABLE_REPORTED_TOTAL",
                }
                has_quantity = row["shipment_qty_kg"] != ""
                has_share = row["shipment_share"] != ""
                if complete and not has_quantity:
                    semantic_checks["complete_quantity_missing_count"] += 1
                if not complete and (has_quantity or has_share):
                    semantic_checks["incomplete_value_present_count"] += 1

    row_count = len(keys) + duplicate_key_count
    if row_count != contract.expected_rows:
        errors.append(
            {
                "check": "row_count",
                "expected": contract.expected_rows,
                "actual": row_count,
            }
        )
    if duplicate_key_count:
        errors.append({"check": "duplicate_key", "actual": duplicate_key_count})
    if contract.item_field and items != expected_items:
        errors.append(
            {
                "check": "item_codes",
                "expected": sorted(expected_items),
                "actual": sorted(items),
            }
        )
    if contract.region_field and regions != EXPECTED_REGIONS:
        errors.append(
            {
                "check": "region_codes",
                "expected": sorted(EXPECTED_REGIONS, key=int),
                "actual": sorted(regions, key=lambda value: int(value or 0)),
            }
        )
    min_date = min(dates) if dates else None
    max_date = max(dates) if dates else None
    if contract.expected_min_date and min_date != contract.expected_min_date:
        errors.append(
            {
                "check": "min_date",
                "expected": contract.expected_min_date,
                "actual": min_date,
            }
        )
    if contract.expected_max_date and max_date != contract.expected_max_date:
        errors.append(
            {
                "check": "max_date",
                "expected": contract.expected_max_date,
                "actual": max_date,
            }
        )
    if contract.name == "regional_weather_forecast":
        forecast_checks["incomplete_snapshot_region_count"] = sum(
            horizons != set(range(1, 8)) for horizons in forecast_horizons.values()
        )
        for check, count in forecast_checks.items():
            if count:
                errors.append({"check": check, "actual": count})
    for check, count in semantic_checks.items():
        if count:
            errors.append({"check": check, "actual": count})

    return {
        "status": "PASS" if not errors else "FAIL",
        "path": path.as_posix(),
        "row_count": row_count,
        "duplicate_key_count": duplicate_key_count,
        "min_date": min_date,
        "max_date": max_date,
        "null_counts": null_counts,
        "forecast_checks": (
            forecast_checks if contract.name == "regional_weather_forecast" else None
        ),
        "semantic_checks": dict(semantic_checks),
        "file_size_bytes": path.stat().st_size,
        "sha256": file_sha256(path),
        "errors": errors,
    }


def main():
    configure_utf8_stdio()
    args = parse_args()
    expected_items = {
        row["item_code"] for row in load_operational_item_scope(args.operational_items)
    }
    contracts = build_contracts(len(expected_items))
    datasets = {}
    missing_files = []
    for contract in contracts:
        path = args.input / contract.filename
        if not path.exists():
            missing_files.append(path.as_posix())
            continue
        datasets[contract.name] = validate_csv(path, contract, expected_items)

    status = (
        "PASS"
        if not missing_files
        and len(datasets) == len(contracts)
        and all(result["status"] == "PASS" for result in datasets.values())
        else "FAIL"
    )
    report = {
        "status": status,
        "contract_period": {"start": START_DATE, "end": END_DATE},
        "expected_dataset_count": len(contracts),
        "expected_item_count": len(expected_items),
        "expected_item_codes": sorted(expected_items),
        "validated_dataset_count": len(datasets),
        "missing_files": missing_files,
        "datasets": datasets,
    }
    write_json(args.report, report)

    print("AI 전달용 6개 데이터셋 최종 계약검사")
    print("status:", status)
    for name, result in datasets.items():
        print(f"{name}: {result['status']}, rows={result['row_count']}")
    print("report:", args.report.resolve())
    if status != "PASS":
        raise RuntimeError("AI 전달용 계약 데이터셋 최종검사에 실패했습니다.")
    print("PASS: 6개 계약 CSV의 헤더·행 수·키·범위·코드를 확인했습니다.")


if __name__ == "__main__":
    main()
