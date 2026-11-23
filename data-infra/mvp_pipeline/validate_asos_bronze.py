"""저장된 ASOS Bronze JSON 전체의 구조와 수집 범위를 검증한다."""

import argparse
import json
import math
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from mvp_pipeline.collect_asos_history import load_stations
from mvp_pipeline.common import clean, configure_utf8_stdio, write_json

DEFAULT_INPUT_ROOT = Path("data/mvp/bronze/weather/asos")
DEFAULT_STATION_RAW = Path("sample_data/station_raw.txt")
DEFAULT_REPORT_OUTPUT = Path("data/mvp/quality/asos_bronze_validation.json")
NUMERIC_FIELDS = ("avgTa", "minTa", "maxTa", "sumRn")
REQUIRED_FIELDS = ("stnId", "stnNm", "tm")
MAX_SAMPLES = 20


def parse_args():
    parser = argparse.ArgumentParser(description="ASOS Bronze 전체 파일 검증")
    parser.add_argument("--start-date", required=True, help="YYYYMMDD")
    parser.add_argument("--end-date", required=True, help="YYYYMMDD")
    parser.add_argument("--station-raw", type=Path, default=DEFAULT_STATION_RAW)
    parser.add_argument("--input-root", type=Path, default=DEFAULT_INPUT_ROOT)
    parser.add_argument(
        "--report-output",
        type=Path,
        default=DEFAULT_REPORT_OUTPUT,
    )
    return parser.parse_args()


def build_expected_dates(start_date, end_date):
    start = datetime.strptime(start_date, "%Y%m%d").date()
    end = datetime.strptime(end_date, "%Y%m%d").date()
    if start > end:
        raise ValueError("start-date는 end-date보다 늦을 수 없습니다.")

    dates = set()
    current = start
    while current <= end:
        dates.add(current.isoformat())
        current += timedelta(days=1)
    return dates


def is_valid_number(value):
    text = clean(value).replace(",", "")
    if text in {"", "-", "null", "None"}:
        return True
    try:
        return math.isfinite(float(text))
    except ValueError:
        return False


def add_sample(samples, value):
    if len(samples) < MAX_SAMPLES:
        samples.append(value)


def validate_asos_bronze(input_root, stations, start_date, end_date):
    input_root = Path(input_root)
    expected_dates = build_expected_dates(start_date, end_date)
    expected_station_ids = {station["station_id"] for station in stations}
    files_by_station = {
        path.stem.removeprefix("station="): path
        for path in input_root.glob("station=*.json")
    }
    found_station_ids = set(files_by_station)

    missing_station_ids = sorted(expected_station_ids - found_station_ids)
    extra_station_ids = sorted(found_station_ids - expected_station_ids)
    structural_errors = []
    duplicate_key_samples = []
    invalid_numeric_samples = []
    invalid_temperature_samples = []
    missing_date_samples = []
    feature_missing_counts = Counter()
    station_coverage = []
    total_rows = 0
    duplicate_key_count = 0
    invalid_numeric_count = 0
    invalid_temperature_count = 0
    missing_required_field_count = 0
    missing_date_count = 0
    empty_station_count = 0

    for station in stations:
        station_id = station["station_id"]
        path = files_by_station.get(station_id)
        if path is None:
            continue

        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            structural_errors.append(
                {"station_id": station_id, "problem": f"JSON_READ_ERROR: {error}"}
            )
            continue

        metadata = payload.get("metadata") or {}
        rows = payload.get("rows")
        if not isinstance(rows, list):
            structural_errors.append(
                {"station_id": station_id, "problem": "rows가 배열이 아닙니다."}
            )
            continue

        metadata_checks = {
            "station_id": station_id,
            "start_date": start_date,
            "end_date": end_date,
        }
        for key, expected_value in metadata_checks.items():
            if clean(metadata.get(key)) != expected_value:
                structural_errors.append(
                    {
                        "station_id": station_id,
                        "problem": f"metadata.{key} 불일치",
                        "expected": expected_value,
                        "actual": clean(metadata.get(key)),
                    }
                )

        try:
            metadata_total_count = int(metadata.get("total_count"))
        except (TypeError, ValueError):
            metadata_total_count = -1
        if metadata_total_count != len(rows):
            structural_errors.append(
                {
                    "station_id": station_id,
                    "problem": "metadata.total_count와 rows 건수 불일치",
                    "expected": metadata_total_count,
                    "actual": len(rows),
                }
            )

        total_rows += len(rows)
        if not rows:
            empty_station_count += 1

        seen_dates = set()
        valid_dates = set()

        for row_index, row in enumerate(rows):
            missing_required = [
                field for field in REQUIRED_FIELDS if not clean(row.get(field))
            ]
            if missing_required:
                missing_required_field_count += 1
                add_sample(
                    structural_errors,
                    {
                        "station_id": station_id,
                        "row_index": row_index,
                        "problem": "필수 필드 누락",
                        "fields": missing_required,
                    },
                )

            row_station_id = clean(row.get("stnId"))
            if row_station_id and row_station_id != station_id:
                structural_errors.append(
                    {
                        "station_id": station_id,
                        "row_index": row_index,
                        "problem": "행의 stnId 불일치",
                        "actual": row_station_id,
                    }
                )

            weather_date = clean(row.get("tm"))
            try:
                normalized_date = datetime.strptime(weather_date, "%Y-%m-%d").date()
                normalized_date_text = normalized_date.isoformat()
            except ValueError:
                normalized_date_text = ""
                structural_errors.append(
                    {
                        "station_id": station_id,
                        "row_index": row_index,
                        "problem": "날짜 형식 오류",
                        "actual": weather_date,
                    }
                )

            if normalized_date_text:
                if normalized_date_text not in expected_dates:
                    structural_errors.append(
                        {
                            "station_id": station_id,
                            "row_index": row_index,
                            "problem": "요청 기간 밖의 날짜",
                            "actual": normalized_date_text,
                        }
                    )
                else:
                    valid_dates.add(normalized_date_text)

                if normalized_date_text in seen_dates:
                    duplicate_key_count += 1
                    add_sample(
                        duplicate_key_samples,
                        {
                            "station_id": station_id,
                            "weather_date": normalized_date_text,
                        },
                    )
                seen_dates.add(normalized_date_text)

            for field in NUMERIC_FIELDS:
                value = row.get(field)
                if not clean(value):
                    feature_missing_counts[field] += 1
                elif not is_valid_number(value):
                    invalid_numeric_count += 1
                    add_sample(
                        invalid_numeric_samples,
                        {
                            "station_id": station_id,
                            "weather_date": weather_date,
                            "field": field,
                            "value": value,
                        },
                    )

            temperature_values = {
                field: float(clean(row.get(field)))
                for field in ("minTa", "avgTa", "maxTa")
                if clean(row.get(field)) and is_valid_number(row.get(field))
            }
            if len(temperature_values) == 3 and not (
                temperature_values["minTa"]
                <= temperature_values["avgTa"]
                <= temperature_values["maxTa"]
            ):
                invalid_temperature_count += 1
                add_sample(
                    invalid_temperature_samples,
                    {
                        "station_id": station_id,
                        "weather_date": weather_date,
                        **temperature_values,
                    },
                )

        missing_dates = sorted(expected_dates - valid_dates)
        missing_date_count += len(missing_dates)
        if missing_dates:
            add_sample(
                missing_date_samples,
                {
                    "station_id": station_id,
                    "missing_date_count": len(missing_dates),
                    "sample_dates": missing_dates[:10],
                },
            )

        station_coverage.append(
            {
                "station_id": station_id,
                "station_name": station["station_name"],
                "row_count": len(rows),
                "observed_date_count": len(valid_dates),
                "missing_date_count": len(missing_dates),
            }
        )

    failure_count = (
        len(missing_station_ids)
        + len(extra_station_ids)
        + len(structural_errors)
        + duplicate_key_count
        + invalid_numeric_count
        + missing_required_field_count
    )
    warning_count = missing_date_count + invalid_temperature_count + empty_station_count
    if failure_count:
        status = "FAIL"
    elif warning_count:
        status = "WARNING"
    else:
        status = "PASS"

    return {
        "status": status,
        "requested_start_date": start_date,
        "requested_end_date": end_date,
        "expected_date_count_per_station": len(expected_dates),
        "expected_station_count": len(expected_station_ids),
        "found_station_count": len(found_station_ids),
        "validated_station_count": len(station_coverage),
        "missing_station_ids": missing_station_ids,
        "extra_station_ids": extra_station_ids,
        "empty_station_count": empty_station_count,
        "total_rows": total_rows,
        "duplicate_station_date_count": duplicate_key_count,
        "missing_required_field_row_count": missing_required_field_count,
        "invalid_numeric_value_count": invalid_numeric_count,
        "invalid_temperature_order_count": invalid_temperature_count,
        "missing_station_date_count": missing_date_count,
        "feature_missing_counts": dict(feature_missing_counts),
        "failure_count": failure_count,
        "warning_count": warning_count,
        "samples": {
            "structural_errors": structural_errors[:MAX_SAMPLES],
            "duplicate_station_dates": duplicate_key_samples,
            "invalid_numeric_values": invalid_numeric_samples,
            "invalid_temperature_order": invalid_temperature_samples,
            "missing_station_dates": missing_date_samples,
        },
        "station_coverage": station_coverage,
    }


def print_summary(report):
    print("ASOS Bronze 전체 검증")
    print("status:", report["status"])
    print(
        "stations:",
        f"{report['validated_station_count']}/{report['expected_station_count']}",
    )
    print("total rows:", report["total_rows"])
    print("missing station files:", report["missing_station_ids"])
    print("extra station files:", report["extra_station_ids"])
    print("empty stations:", report["empty_station_count"])
    print("duplicate station-date keys:", report["duplicate_station_date_count"])
    print("missing required-field rows:", report["missing_required_field_row_count"])
    print("invalid numeric values:", report["invalid_numeric_value_count"])
    print("invalid temperature order:", report["invalid_temperature_order_count"])
    print("missing station-date pairs:", report["missing_station_date_count"])
    print("feature missing counts:", report["feature_missing_counts"])


def main():
    configure_utf8_stdio()
    args = parse_args()
    stations = load_stations(args.station_raw)
    report = validate_asos_bronze(
        input_root=args.input_root,
        stations=stations,
        start_date=args.start_date,
        end_date=args.end_date,
    )
    write_json(args.report_output, report)
    print_summary(report)
    print("validation report:", args.report_output.resolve())

    if report["status"] == "FAIL":
        raise RuntimeError("ASOS Bronze 전체 검증에 실패했습니다.")

    print("PASS: ASOS Bronze의 파일·기간·중복·필수 필드를 확인했습니다.")
    if report["status"] == "WARNING":
        print("WARNING: 일부 지점·날짜 결측 또는 기온 논리 경고가 있습니다.")


if __name__ == "__main__":
    main()
