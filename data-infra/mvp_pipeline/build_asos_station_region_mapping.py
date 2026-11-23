"""ASOS 관측소를 AI 데이터 계약의 16개 지역으로 매핑한다."""

import argparse
import csv
import re
from collections import Counter
from pathlib import Path

from mvp_pipeline.collect_asos_history import load_stations
from mvp_pipeline.common import clean, configure_utf8_stdio, write_json
from mvp_pipeline.contracts import REGIONS

DEFAULT_STATION_RAW = Path("sample_data/station_raw.txt")
DEFAULT_OUTPUT = Path("data/mvp/reference/asos_station_region_mapping.csv")
DEFAULT_REPORT = Path("data/mvp/quality/asos_station_region_mapping_build.json")
MAPPING_VERSION = "mvp_asos_station_region_v1"

# 법정동코드 앞 두 자리는 시·도 구분이다. 강원·전북의 특별자치도 전환 전
# 코드도 함께 지원한다. 세종(36)은 합의한 AI 계약에 따라 충남으로 합친다.
LAW_PREFIX_TO_REGION_CODE = {
    "11": 1,
    "26": 2,
    "27": 3,
    "28": 4,
    "29": 5,
    "30": 6,
    "31": 7,
    "41": 8,
    "42": 9,
    "51": 9,
    "43": 10,
    "36": 11,
    "44": 11,
    "45": 12,
    "52": 12,
    "46": 13,
    "47": 14,
    "48": 15,
    "50": 16,
}

# 최신 지점정보의 전남광주통합특별시 법정동코드는 12로 시작한다.
# 기존 광주광역시 영역은 123으로 시작하고, 나머지 12는 기존 전남이다.
INTEGRATED_GWANGJU_PREFIX = "123"
INTEGRATED_REGION_PREFIX = "12"
GWANGJU_REGION_CODE = 5
JEONNAM_REGION_CODE = 13

LAW_ID_PATTERN = re.compile(r"(?<!\d)(\d{10})(?!\d)")
CSV_FIELDS = (
    "station_id",
    "station_name",
    "longitude",
    "latitude",
    "law_id",
    "station_address",
    "region_code",
    "region_name",
    "mapping_status",
    "mapping_rule",
    "mapping_version",
)


def parse_args():
    parser = argparse.ArgumentParser(description="ASOS 관측소 16개 지역 매핑")
    parser.add_argument("--station-raw", type=Path, default=DEFAULT_STATION_RAW)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    return parser.parse_args()


def extract_law_id(raw_station_line):
    match = LAW_ID_PATTERN.search(clean(raw_station_line))
    return match.group(1) if match else ""


def extract_station_address(raw_station_line):
    _, separator, address = clean(raw_station_line).partition("----")
    if not separator:
        return ""
    return clean(address).removeprefix("(산지)")


def map_law_id(law_id, region_index):
    law_id = clean(law_id)
    if not LAW_ID_PATTERN.fullmatch(law_id):
        return {
            "region_code": "",
            "region_name": "",
            "mapping_status": "MISSING_OR_INVALID_LAW_ID",
            "mapping_rule": "invalid_law_id",
        }

    if law_id.startswith(INTEGRATED_GWANGJU_PREFIX):
        region_code = GWANGJU_REGION_CODE
        mapping_rule = f"integrated_law_prefix:{INTEGRATED_GWANGJU_PREFIX}"
    elif law_id.startswith(INTEGRATED_REGION_PREFIX):
        region_code = JEONNAM_REGION_CODE
        mapping_rule = f"integrated_law_prefix:{INTEGRATED_REGION_PREFIX}"
    else:
        law_prefix = law_id[:2]
        region_code = LAW_PREFIX_TO_REGION_CODE.get(law_prefix)
        mapping_rule = f"law_prefix:{law_prefix}"

    if region_code is None:
        return {
            "region_code": "",
            "region_name": "",
            "mapping_status": "UNMAPPED_LAW_ID",
            "mapping_rule": mapping_rule,
        }

    return {
        "region_code": region_code,
        "region_name": region_index[region_code],
        "mapping_status": "MAPPED",
        "mapping_rule": mapping_rule,
    }


def build_mapping_rows(stations):
    region_index = {row["region_code"]: row["region_name"] for row in REGIONS}
    mapping_rows = []
    seen_station_ids = set()

    for station in stations:
        station_id = clean(station.get("station_id"))
        if station_id in seen_station_ids:
            raise RuntimeError(f"중복 ASOS 관측소 ID가 있습니다: {station_id}")
        seen_station_ids.add(station_id)

        raw_station_line = clean(station.get("raw_station_line"))
        law_id = extract_law_id(raw_station_line)
        mapping = map_law_id(law_id, region_index)
        mapping_rows.append(
            {
                "station_id": station_id,
                "station_name": clean(station.get("station_name")),
                "longitude": clean(station.get("longitude")),
                "latitude": clean(station.get("latitude")),
                "law_id": law_id,
                "station_address": extract_station_address(raw_station_line),
                "region_code": mapping["region_code"],
                "region_name": mapping["region_name"],
                "mapping_status": mapping["mapping_status"],
                "mapping_rule": mapping["mapping_rule"],
                "mapping_version": MAPPING_VERSION,
            }
        )

    mapping_rows.sort(key=lambda row: int(row["station_id"]))
    return mapping_rows


def write_mapping_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=CSV_FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def build_report(rows):
    status_counts = Counter(row["mapping_status"] for row in rows)
    region_counts = Counter(
        row["region_name"] for row in rows if row["mapping_status"] == "MAPPED"
    )
    mapped_count = status_counts.get("MAPPED", 0)
    expected_region_names = {row["region_name"] for row in REGIONS}
    found_region_names = set(region_counts)

    return {
        "mapping_version": MAPPING_VERSION,
        "total_station_count": len(rows),
        "mapped_station_count": mapped_count,
        "unmapped_station_count": len(rows) - mapped_count,
        "mapping_coverage": mapped_count / len(rows) if rows else None,
        "status_counts": dict(sorted(status_counts.items())),
        "region_station_counts": dict(sorted(region_counts.items())),
        "missing_contract_regions": sorted(expected_region_names - found_region_names),
        "unmapped_stations": [
            {
                "station_id": row["station_id"],
                "station_name": row["station_name"],
                "law_id": row["law_id"],
                "station_address": row["station_address"],
                "mapping_status": row["mapping_status"],
            }
            for row in rows
            if row["mapping_status"] != "MAPPED"
        ],
    }


def main():
    configure_utf8_stdio()
    args = parse_args()
    stations = load_stations(args.station_raw)
    mapping_rows = build_mapping_rows(stations)
    report = build_report(mapping_rows)

    write_mapping_csv(args.output, mapping_rows)
    write_json(args.report, report)

    print("ASOS 관측소·지역 기준표 생성 결과")
    print("total stations:", report["total_station_count"])
    print("mapped stations:", report["mapped_station_count"])
    print("unmapped stations:", report["unmapped_station_count"])
    print("mapping coverage:", f"{report['mapping_coverage']:.3%}")
    print("region station counts:", report["region_station_counts"])
    print("missing contract regions:", report["missing_contract_regions"])
    print("mapping output:", args.output.resolve())
    print("quality report:", args.report.resolve())

    if report["unmapped_station_count"]:
        raise RuntimeError("지역에 매핑되지 않은 ASOS 관측소가 있습니다.")
    if report["missing_contract_regions"]:
        raise RuntimeError("ASOS 관측소가 없는 계약 지역이 있습니다.")

    print("PASS: ASOS 97개 관측소를 16개 지역에 모두 매핑했습니다.")


if __name__ == "__main__":
    main()
