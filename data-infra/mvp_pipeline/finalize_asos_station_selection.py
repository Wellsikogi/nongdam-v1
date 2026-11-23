"""장기 ASOS Bronze 품질로 MVP 고정 관측소 목록을 확정한다."""

import argparse
import csv
import json
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from mvp_pipeline.common import clean, configure_utf8_stdio, parse_number, write_json
from mvp_pipeline.contracts import ASOS_STATION_SELECTION_VERSION, REGIONS

DEFAULT_MAPPING = Path("data/mvp/reference/asos_station_region_mapping.csv")
DEFAULT_BRONZE_ROOT = Path("data/mvp/bronze/weather/asos")
DEFAULT_OUTPUT = Path("data/mvp/reference/asos_station_selection.csv")
DEFAULT_REPORT = Path("data/mvp/quality/asos_station_selection_validation.json")
DEFAULT_MAX_DATE_MISSING_RATE = 0.02
DEFAULT_MAX_TEMPERATURE_MISSING_RATE = 0.02
DEFAULT_MAX_INVALID_TEMPERATURE_ORDER_RATE = 0.001
TEMPERATURE_FIELDS = ("avgTa", "minTa", "maxTa")

OUTPUT_FIELDS = (
    "station_id",
    "station_name",
    "longitude",
    "latitude",
    "region_code",
    "region_name",
    "mapping_version",
    "analysis_start_date",
    "analysis_end_date",
    "expected_date_count",
    "observed_date_count",
    "missing_date_count",
    "date_missing_rate",
    "avg_temp_missing_count",
    "avg_temp_missing_rate",
    "min_temp_missing_count",
    "min_temp_missing_rate",
    "max_temp_missing_count",
    "max_temp_missing_rate",
    "invalid_temperature_order_count",
    "invalid_temperature_order_rate",
    "blank_sum_rn_count",
    "selected_for_mvp",
    "selection_status",
    "selection_reason",
    "selection_version",
)


def parse_args():
    parser = argparse.ArgumentParser(description="ASOS MVP 고정 관측소 최종 선정")
    parser.add_argument("--start-date", required=True, help="YYYYMMDD")
    parser.add_argument("--end-date", required=True, help="YYYYMMDD")
    parser.add_argument("--mapping", type=Path, default=DEFAULT_MAPPING)
    parser.add_argument("--bronze-root", type=Path, default=DEFAULT_BRONZE_ROOT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument(
        "--max-date-missing-rate",
        type=float,
        default=DEFAULT_MAX_DATE_MISSING_RATE,
    )
    parser.add_argument(
        "--max-temperature-missing-rate",
        type=float,
        default=DEFAULT_MAX_TEMPERATURE_MISSING_RATE,
    )
    parser.add_argument(
        "--max-invalid-temperature-order-rate",
        type=float,
        default=DEFAULT_MAX_INVALID_TEMPERATURE_ORDER_RATE,
    )
    return parser.parse_args()


def build_expected_dates(start_date, end_date):
    start = datetime.strptime(start_date, "%Y%m%d").date()
    end = datetime.strptime(end_date, "%Y%m%d").date()
    if start > end:
        raise ValueError("start-date는 end-date보다 늦을 수 없습니다.")
    return {
        (start + timedelta(days=offset)).isoformat()
        for offset in range((end - start).days + 1)
    }


def validate_rate(value, name):
    if not 0 <= value <= 1:
        raise ValueError(f"{name}은 0 이상 1 이하여야 합니다: {value}")


def load_mapping(path):
    if not path.exists():
        raise RuntimeError(f"ASOS 관측소 매핑 CSV가 없습니다: {path.resolve()}")
    with path.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    required = {
        "station_id",
        "station_name",
        "longitude",
        "latitude",
        "region_code",
        "region_name",
        "mapping_status",
        "mapping_version",
    }
    header = set(rows[0]) if rows else set()
    missing_columns = sorted(required - header)
    if missing_columns:
        raise RuntimeError(f"관측소 매핑 필수 컬럼이 없습니다: {missing_columns}")
    station_ids = [clean(row["station_id"]) for row in rows]
    if len(station_ids) != len(set(station_ids)):
        raise RuntimeError("관측소 매핑에 중복 station_id가 있습니다.")
    return rows


def calculate_station_metrics(path, expected_dates):
    if not path.exists():
        return {
            "bronze_file_missing": True,
            "observed_date_count": 0,
            "missing_date_count": len(expected_dates),
            "duplicate_date_count": 0,
            "out_of_range_date_count": 0,
            "invalid_numeric_value_count": 0,
            "avg_temp_missing_count": len(expected_dates),
            "min_temp_missing_count": len(expected_dates),
            "max_temp_missing_count": len(expected_dates),
            "invalid_temperature_order_count": 0,
            "blank_sum_rn_count": 0,
        }

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(f"ASOS Bronze JSON을 읽을 수 없습니다: {path}") from error
    rows = payload.get("rows")
    if not isinstance(rows, list):
        raise RuntimeError(f"ASOS Bronze rows가 배열이 아닙니다: {path}")

    seen_dates = set()
    valid_dates = set()
    duplicate_date_count = 0
    out_of_range_date_count = 0
    invalid_numeric_value_count = 0
    missing_counts = Counter()
    invalid_temperature_order_count = 0
    blank_sum_rn_count = 0

    for row in rows:
        weather_date = clean(row.get("tm"))
        if weather_date in seen_dates:
            duplicate_date_count += 1
        seen_dates.add(weather_date)
        if weather_date in expected_dates:
            valid_dates.add(weather_date)
        else:
            out_of_range_date_count += 1

        temperatures = {}
        for source_field in TEMPERATURE_FIELDS:
            value = clean(row.get(source_field))
            if not value:
                missing_counts[source_field] += 1
                continue
            parsed = parse_number(value)
            if parsed is None:
                invalid_numeric_value_count += 1
            else:
                temperatures[source_field] = parsed

        if not clean(row.get("sumRn")):
            blank_sum_rn_count += 1
        elif parse_number(row.get("sumRn")) is None:
            invalid_numeric_value_count += 1

        if len(temperatures) == 3 and not (
            temperatures["minTa"] <= temperatures["avgTa"] <= temperatures["maxTa"]
        ):
            invalid_temperature_order_count += 1

    return {
        "bronze_file_missing": False,
        "observed_date_count": len(valid_dates),
        "missing_date_count": len(expected_dates - valid_dates),
        "duplicate_date_count": duplicate_date_count,
        "out_of_range_date_count": out_of_range_date_count,
        "invalid_numeric_value_count": invalid_numeric_value_count,
        "avg_temp_missing_count": missing_counts["avgTa"],
        "min_temp_missing_count": missing_counts["minTa"],
        "max_temp_missing_count": missing_counts["maxTa"],
        "invalid_temperature_order_count": invalid_temperature_order_count,
        "blank_sum_rn_count": blank_sum_rn_count,
    }


def evaluate_station(row, thresholds):
    reasons = []
    if row["mapping_status"] != "MAPPED":
        reasons.append("UNMAPPED_REGION")
    if parse_number(row["longitude"]) is None or parse_number(row["latitude"]) is None:
        reasons.append("INVALID_COORDINATES")
    if row["bronze_file_missing"]:
        reasons.append("MISSING_BRONZE_FILE")
    if row["duplicate_date_count"]:
        reasons.append("DUPLICATE_DATES")
    if row["out_of_range_date_count"]:
        reasons.append("OUT_OF_RANGE_DATES")
    if row["invalid_numeric_value_count"]:
        reasons.append("INVALID_NUMERIC_VALUES")
    if row["date_missing_rate"] > thresholds["max_date_missing_rate"]:
        reasons.append("LOW_DATE_COVERAGE")
    if any(
        row[field] > thresholds["max_temperature_missing_rate"]
        for field in (
            "avg_temp_missing_rate",
            "min_temp_missing_rate",
            "max_temp_missing_rate",
        )
    ):
        reasons.append("LOW_TEMPERATURE_COVERAGE")
    if (
        row["invalid_temperature_order_rate"]
        > thresholds["max_invalid_temperature_order_rate"]
    ):
        reasons.append("EXCESSIVE_TEMPERATURE_ORDER_ERRORS")

    selected = not reasons
    return {
        "selected_for_mvp": selected,
        "selection_status": "SELECTED" if selected else "REVIEW_REQUIRED",
        "selection_reason": "MEETS_MVP_THRESHOLDS" if selected else "|".join(reasons),
    }


def build_selection_rows(mapping_rows, bronze_root, expected_dates, thresholds):
    expected_count = len(expected_dates)
    start_date = min(expected_dates)
    end_date = max(expected_dates)
    output = []
    for mapping in mapping_rows:
        station_id = clean(mapping["station_id"])
        metrics = calculate_station_metrics(
            Path(bronze_root) / f"station={station_id}.json",
            expected_dates,
        )
        row = {**mapping, **metrics}
        row.update(
            {
                "analysis_start_date": start_date,
                "analysis_end_date": end_date,
                "expected_date_count": expected_count,
                "date_missing_rate": metrics["missing_date_count"] / expected_count,
                "avg_temp_missing_rate": (
                    metrics["avg_temp_missing_count"] / expected_count
                ),
                "min_temp_missing_rate": (
                    metrics["min_temp_missing_count"] / expected_count
                ),
                "max_temp_missing_rate": (
                    metrics["max_temp_missing_count"] / expected_count
                ),
                "invalid_temperature_order_rate": (
                    metrics["invalid_temperature_order_count"] / expected_count
                ),
                "selection_version": ASOS_STATION_SELECTION_VERSION,
            }
        )
        row.update(evaluate_station(row, thresholds))
        output.append(row)
    return sorted(output, key=lambda row: int(row["station_id"]))


def write_selection_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=OUTPUT_FIELDS)
        writer.writeheader()
        for row in rows:
            values = {field: row[field] for field in OUTPUT_FIELDS}
            values["selected_for_mvp"] = str(values["selected_for_mvp"]).lower()
            writer.writerow(values)


def max_station(rows, field):
    row = max(rows, key=lambda value: value[field])
    return {
        "station_id": row["station_id"],
        "station_name": row["station_name"],
        field: row[field],
    }


def build_report(rows, thresholds):
    selected = [row for row in rows if row["selected_for_mvp"]]
    review = [row for row in rows if not row["selected_for_mvp"]]
    expected_regions = {str(row["region_code"]) for row in REGIONS}
    selected_regions = {clean(row["region_code"]) for row in selected}
    region_counts = Counter(row["region_name"] for row in selected)
    status = (
        "PASS"
        if len(selected) == len(rows) and selected_regions == expected_regions
        else "FAIL"
    )
    return {
        "status": status,
        "selection_version": ASOS_STATION_SELECTION_VERSION,
        "thresholds": thresholds,
        "total_station_count": len(rows),
        "selected_station_count": len(selected),
        "review_required_station_count": len(review),
        "selected_region_count": len(selected_regions),
        "missing_contract_regions": sorted(expected_regions - selected_regions),
        "selected_region_station_counts": dict(sorted(region_counts.items())),
        "worst_observed_rates": {
            field: max_station(rows, field)
            for field in (
                "date_missing_rate",
                "avg_temp_missing_rate",
                "min_temp_missing_rate",
                "max_temp_missing_rate",
                "invalid_temperature_order_rate",
            )
        },
        "rainfall_blank_policy": (
            "sumRn 공란은 기존 계약대로 0mm 건조 또는 미량강수로 분류하며 "
            "관측소 탈락 기준으로 사용하지 않음"
        ),
        "review_required_stations": [
            {
                "station_id": row["station_id"],
                "station_name": row["station_name"],
                "region_name": row["region_name"],
                "selection_reason": row["selection_reason"],
            }
            for row in review
        ],
    }


def main():
    configure_utf8_stdio()
    args = parse_args()
    thresholds = {
        "max_date_missing_rate": args.max_date_missing_rate,
        "max_temperature_missing_rate": args.max_temperature_missing_rate,
        "max_invalid_temperature_order_rate": (args.max_invalid_temperature_order_rate),
    }
    for name, value in thresholds.items():
        validate_rate(value, name)

    expected_dates = build_expected_dates(args.start_date, args.end_date)
    mapping_rows = load_mapping(args.mapping)
    rows = build_selection_rows(
        mapping_rows,
        args.bronze_root,
        expected_dates,
        thresholds,
    )
    report = build_report(rows, thresholds)
    write_selection_csv(args.output, rows)
    write_json(args.report, report)

    print("ASOS MVP 고정 관측소 선정")
    print("analysis period:", min(expected_dates), "~", max(expected_dates))
    print("stations:", report["selected_station_count"], "/", len(rows))
    print("regions:", report["selected_region_count"], "/", len(REGIONS))
    print("review required:", report["review_required_station_count"])
    print("selection output:", args.output.resolve())
    print("validation report:", args.report.resolve())
    if report["status"] != "PASS":
        raise RuntimeError("ASOS MVP 고정 관측소 선정 기준을 통과하지 못했습니다.")
    print("PASS: 장기 운영·결측률 기준으로 ASOS 고정 관측소를 확정했습니다.")


if __name__ == "__main__":
    main()
