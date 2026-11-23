"""중기예보 권역코드를 MVP 고정 16개 지역으로 연결하는 기준표를 만든다."""

import argparse
import csv
from collections import Counter
from pathlib import Path

from mvp_pipeline.common import configure_utf8_stdio, write_json
from mvp_pipeline.contracts import MID_FORECAST_REGION_MAPPING_VERSION, REGIONS

DEFAULT_BRONZE_ROOT = Path("data/mvp/bronze/weather/mid_forecast")
DEFAULT_OUTPUT = Path("data/mvp/reference/mid_forecast_region_mapping.csv")
DEFAULT_REPORT = Path("data/mvp/quality/mid_forecast_region_mapping_build.json")
SOURCE_ENCODING = "euc-kr"

OUTPUT_FIELDS = (
    "source_dataset",
    "source_region_id",
    "source_region_name",
    "region_code",
    "region_name",
    "mapping_status",
    "mapping_reason",
    "aggregation_rule",
    "mid_forecast_region_mapping_version",
)

REGION_NAMES = {int(row["region_code"]): row["region_name"] for row in REGIONS}

# 기상청 중기육상예보는 광역시와 도를 묶어 제공한다. 하나의 원천 권역을
# 여러 프로젝트 지역에 연결하고, 강원처럼 원천 권역이 둘이면 Gold에서 최댓값을 쓴다.
LAND_TARGETS = {
    "11B00000": (1, 4, 8),
    "11C10000": (10,),
    "11C20000": (6, 11),
    "11D10000": (9,),
    "11D20000": (9,),
    "11F10000": (12,),
    "11F20000": (5, 13),
    "11G00000": (16,),
    "11H10000": (3, 14),
    "11H20000": (2, 7, 15),
}

# 현재 예보구역 기준정보에는 없지만 수집 범위의 원문에 남아 있는 코드다.
# 11H10603은 2023년 대구 편입 전 군위 코드이며 고정 현재 권역인 대구로 연결한다.
OBSERVED_REGION_NAME_ALIASES = {"11H10603": "군위"}


def parse_args():
    parser = argparse.ArgumentParser(description="중기예보 16개 지역 매핑 기준표 생성")
    parser.add_argument("--bronze-root", type=Path, default=DEFAULT_BRONZE_ROOT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    return parser.parse_args()


def parse_region_reference(path):
    if not path.exists():
        raise RuntimeError(f"중기예보 권역 기준 원문이 없습니다: {path.resolve()}")
    names = {}
    for line in path.read_text(encoding=SOURCE_ENCODING).splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(maxsplit=4)
        if len(parts) >= 5:
            names[parts[0]] = parts[4].strip()
    return names


def observed_region_ids(bronze_root, filename):
    region_ids = set()
    for path in bronze_root.glob(f"issue=*/{filename}"):
        for line in path.read_text(encoding=SOURCE_ENCODING).splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                region_ids.add(line.split(",", 1)[0])
    if not region_ids:
        raise RuntimeError(f"중기예보 원문에서 권역코드를 찾지 못했습니다: {filename}")
    return region_ids


def map_temperature_region(source_region_id, source_region_name):
    """중기기온 도시·시군 코드를 고정 16개 권역으로 변환한다."""
    if source_region_id.startswith(("11I", "11J", "11K", "11L")):
        return None, "north_korea_out_of_scope"
    if source_region_id == "11G00601" or source_region_name == "이어도":
        return None, "offshore_non_agricultural_point"
    if source_region_id == "11A00101":
        return 4, "baengnyeong_belongs_to_incheon"
    if source_region_id == "11B10101":
        return 1, "seoul_city"
    if source_region_id in {"11B20101", "11B20201"}:
        return 4, "incheon_city_or_ganghwa"
    if source_region_id.startswith("11B"):
        return 8, "gyeonggi_city_county"
    if source_region_id == "11C20401":
        return 6, "daejeon_city"
    if source_region_id.startswith("11C1"):
        return 10, "chungbuk_city_county"
    if source_region_id.startswith("11C2"):
        return 11, "chungnam_including_sejong"
    if source_region_id.startswith("11D"):
        return 9, "gangwon_city_county"
    if source_region_id.startswith("11E"):
        return 14, "ulleung_dokdo_belongs_to_gyeongbuk"
    if source_region_id == "11F20501":
        return 5, "gwangju_metropolitan_city"
    if source_region_id.startswith(("11F1", "21F1")):
        return 12, "jeonbuk_city_county"
    if source_region_id.startswith(("11F2", "21F2")):
        return 13, "jeonnam_city_county"
    if source_region_id.startswith("11G"):
        return 16, "jeju_city_county"
    if source_region_id in {"11H10701", "11H10603"}:
        return 3, "daegu_including_gunwi"
    if source_region_id == "11H20101":
        return 7, "ulsan_city"
    if source_region_id == "11H20201":
        return 2, "busan_city"
    if source_region_id.startswith("11H1"):
        return 14, "gyeongbuk_city_county"
    if source_region_id.startswith("11H2"):
        return 15, "gyeongnam_city_county"
    return None, "unclassified"


def mapping_row(dataset, source_id, source_name, region_code, reason, rule):
    mapped = region_code is not None
    return {
        "source_dataset": dataset,
        "source_region_id": source_id,
        "source_region_name": source_name,
        "region_code": region_code if mapped else "",
        "region_name": REGION_NAMES[region_code] if mapped else "",
        "mapping_status": "MAPPED" if mapped else "EXCLUDED",
        "mapping_reason": reason,
        "aggregation_rule": rule,
        "mid_forecast_region_mapping_version": MID_FORECAST_REGION_MAPPING_VERSION,
    }


def build_mapping_rows(temperature_ids, land_ids, region_names):
    rows = []
    for source_id in sorted(temperature_ids):
        source_name = region_names.get(
            source_id, OBSERVED_REGION_NAME_ALIASES.get(source_id, "")
        )
        region_code, reason = map_temperature_region(source_id, source_name)
        rows.append(
            mapping_row(
                "mid_temperature",
                source_id,
                source_name,
                region_code,
                reason,
                "region_min=min(source_MIN);region_max=max(source_MAX)",
            )
        )

    for source_id in sorted(land_ids):
        source_name = region_names.get(source_id, "")
        targets = LAND_TARGETS.get(source_id, ())
        if not targets:
            rows.append(
                mapping_row(
                    "mid_land",
                    source_id,
                    source_name,
                    None,
                    "north_korea_or_unclassified_out_of_scope",
                    "excluded",
                )
            )
            continue
        for region_code in targets:
            rows.append(
                mapping_row(
                    "mid_land",
                    source_id,
                    source_name,
                    region_code,
                    "broad_land_zone_replicated_to_project_region",
                    "daily_rain_probability=max(am_pm_and_source_zones)",
                )
            )
    return rows


def build_report(rows, temperature_ids, land_ids):
    expected_regions = set(REGION_NAMES)
    dataset_regions = {
        dataset: {
            int(row["region_code"])
            for row in rows
            if row["source_dataset"] == dataset and row["mapping_status"] == "MAPPED"
        }
        for dataset in ("mid_temperature", "mid_land")
    }
    unclassified = [
        row["source_region_id"]
        for row in rows
        if row["mapping_reason"]
        in {"unclassified", "north_korea_or_unclassified_out_of_scope"}
        and not row["source_region_id"].startswith(("11I", "11J", "11K", "11L"))
    ]
    duplicate_count = len(rows) - len(
        {
            (row["source_dataset"], row["source_region_id"], row["region_code"])
            for row in rows
        }
    )
    errors = {
        "temperature_region_set_mismatch": dataset_regions["mid_temperature"]
        != expected_regions,
        "land_region_set_mismatch": dataset_regions["mid_land"] != expected_regions,
        "unclassified_south_korea_source_ids": unclassified,
        "duplicate_source_target_count": duplicate_count,
    }
    return {
        "status": "FAIL" if any(errors.values()) else "PASS",
        "mid_forecast_region_mapping_version": MID_FORECAST_REGION_MAPPING_VERSION,
        "temperature_source_region_count": len(temperature_ids),
        "land_source_region_count": len(land_ids),
        "mapping_row_count": len(rows),
        "mapped_row_count": sum(row["mapping_status"] == "MAPPED" for row in rows),
        "excluded_row_count": sum(row["mapping_status"] == "EXCLUDED" for row in rows),
        "mapped_target_region_counts": dict(
            sorted(
                Counter(
                    row["region_name"]
                    for row in rows
                    if row["mapping_status"] == "MAPPED"
                ).items()
            )
        ),
        "aggregation_contract": {
            "mid_temperature": "지역 내 시군 MIN의 최솟값과 MAX의 최댓값",
            "mid_land": "오전·오후 및 복수 원천 권역 RN_ST의 일 최댓값",
            "d4_d7_avg_temperature": None,
            "d4_d7_rainfall_mm": None,
        },
        "validation_errors": errors,
    }


def write_mapping_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=OUTPUT_FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def main():
    configure_utf8_stdio()
    args = parse_args()
    reference_path = args.bronze_root / "reference" / "mid_forecast_regions_raw.txt"
    names = parse_region_reference(reference_path)
    temperature_ids = observed_region_ids(args.bronze_root, "mid_temperature_raw.txt")
    land_ids = observed_region_ids(args.bronze_root, "mid_land_raw.txt")
    rows = build_mapping_rows(temperature_ids, land_ids, names)
    report = build_report(rows, temperature_ids, land_ids)
    write_mapping_csv(args.output, rows)
    write_json(args.report, report)

    print("중기예보 16개 지역 매핑")
    print("temperature source regions:", len(temperature_ids))
    print("land source regions:", len(land_ids))
    print("mapping rows:", len(rows))
    print("excluded rows:", report["excluded_row_count"])
    print("output:", args.output.resolve())
    print("validation report:", args.report.resolve())
    if report["status"] != "PASS":
        raise RuntimeError(
            f"중기예보 지역 매핑 검증 실패: {report['validation_errors']}"
        )
    print("PASS: 중기예보 권역을 고정 16개 프로젝트 지역에 연결했습니다.")


if __name__ == "__main__":
    main()
