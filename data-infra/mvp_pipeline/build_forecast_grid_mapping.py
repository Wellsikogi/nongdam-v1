"""확정 ASOS 관측소 위치를 기상청 단기예보 고정 격자로 변환한다."""

import argparse
import csv
import math
from collections import Counter, defaultdict
from pathlib import Path

from mvp_pipeline.common import clean, configure_utf8_stdio, parse_number, write_json
from mvp_pipeline.contracts import (
    ASOS_STATION_SELECTION_VERSION,
    FORECAST_GRID_MAPPING_VERSION,
    REGIONS,
)

DEFAULT_INPUT = Path("data/mvp/reference/asos_station_selection.csv")
DEFAULT_OUTPUT = Path("data/mvp/reference/forecast_grid_mapping.csv")
DEFAULT_REPORT = Path("data/mvp/quality/forecast_grid_mapping_build.json")

# 기상청 단기예보 5 km Lambert Conformal Conic 격자 정의
EARTH_RADIUS_KM = 6371.00877
GRID_SIZE_KM = 5.0
STANDARD_LATITUDE_1 = 30.0
STANDARD_LATITUDE_2 = 60.0
ORIGIN_LONGITUDE = 126.0
ORIGIN_LATITUDE = 38.0
ORIGIN_X = 43.0
ORIGIN_Y = 136.0
GRID_WIDTH = 149
GRID_HEIGHT = 253
SEOUL_STATION_ID = "108"
SEOUL_EXPECTED_GRID = (60, 127)

OUTPUT_FIELDS = (
    "region_code",
    "region_name",
    "nx",
    "ny",
    "grid_flat_index",
    "source_station_count",
    "source_station_ids",
    "source_station_names",
    "station_selection_version",
    "forecast_grid_mapping_version",
)


def parse_args():
    parser = argparse.ArgumentParser(description="ASOS 기반 단기예보 고정 격자 생성")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    return parser.parse_args()


def lat_lon_to_grid(latitude, longitude):
    """위·경도를 기상청 단기예보 5 km 격자의 1-based 좌표로 변환한다."""
    latitude = float(latitude)
    longitude = float(longitude)
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise ValueError(f"잘못된 위·경도입니다: lat={latitude}, lon={longitude}")

    degree_to_radian = math.pi / 180.0
    radius = EARTH_RADIUS_KM / GRID_SIZE_KM
    standard_latitude_1 = STANDARD_LATITUDE_1 * degree_to_radian
    standard_latitude_2 = STANDARD_LATITUDE_2 * degree_to_radian
    origin_longitude = ORIGIN_LONGITUDE * degree_to_radian
    origin_latitude = ORIGIN_LATITUDE * degree_to_radian

    cone = math.tan(math.pi * 0.25 + standard_latitude_2 * 0.5) / math.tan(
        math.pi * 0.25 + standard_latitude_1 * 0.5
    )
    cone = math.log(
        math.cos(standard_latitude_1) / math.cos(standard_latitude_2)
    ) / math.log(cone)
    scale = math.tan(math.pi * 0.25 + standard_latitude_1 * 0.5)
    scale = math.pow(scale, cone) * math.cos(standard_latitude_1) / cone
    origin_radius = math.tan(math.pi * 0.25 + origin_latitude * 0.5)
    origin_radius = radius * scale / math.pow(origin_radius, cone)

    point_radius = math.tan(math.pi * 0.25 + latitude * degree_to_radian * 0.5)
    point_radius = radius * scale / math.pow(point_radius, cone)
    theta = longitude * degree_to_radian - origin_longitude
    if theta > math.pi:
        theta -= 2.0 * math.pi
    if theta < -math.pi:
        theta += 2.0 * math.pi
    theta *= cone

    nx = math.floor(point_radius * math.sin(theta) + ORIGIN_X + 0.5)
    ny = math.floor(origin_radius - point_radius * math.cos(theta) + ORIGIN_Y + 0.5)
    return nx, ny


def load_selected_stations(path):
    if not path.exists():
        raise RuntimeError(f"ASOS 최종 선정 CSV가 없습니다: {path.resolve()}")
    with path.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    required = {
        "station_id",
        "station_name",
        "longitude",
        "latitude",
        "region_code",
        "region_name",
        "selected_for_mvp",
        "selection_version",
    }
    header = set(rows[0]) if rows else set()
    missing_columns = sorted(required - header)
    if missing_columns:
        raise RuntimeError(f"ASOS 선정 필수 컬럼이 없습니다: {missing_columns}")
    if len({clean(row["station_id"]) for row in rows}) != len(rows):
        raise RuntimeError("ASOS 선정 CSV에 중복 station_id가 있습니다.")
    if any(clean(row["selected_for_mvp"]).lower() != "true" for row in rows):
        raise RuntimeError("최종 선정되지 않은 관측소가 입력에 포함됐습니다.")
    versions = {clean(row["selection_version"]) for row in rows}
    if versions != {ASOS_STATION_SELECTION_VERSION}:
        raise RuntimeError(
            f"ASOS 관측소 선정 버전이 현재 계약과 다릅니다: {sorted(versions)}"
        )
    return rows


def build_grid_rows(stations):
    groups = defaultdict(list)
    for station in stations:
        latitude = parse_number(station.get("latitude"))
        longitude = parse_number(station.get("longitude"))
        if latitude is None or longitude is None:
            raise RuntimeError(
                f"관측소 위·경도가 없습니다: station_id={station['station_id']}"
            )
        nx, ny = lat_lon_to_grid(latitude, longitude)
        if not 1 <= nx <= GRID_WIDTH or not 1 <= ny <= GRID_HEIGHT:
            raise RuntimeError(
                "단기예보 격자 범위를 벗어났습니다: "
                f"station_id={station['station_id']}, nx={nx}, ny={ny}"
            )
        key = (
            int(station["region_code"]),
            clean(station["region_name"]),
            nx,
            ny,
        )
        groups[key].append(station)

    output = []
    for (region_code, region_name, nx, ny), source_stations in groups.items():
        source_stations.sort(key=lambda row: int(row["station_id"]))
        output.append(
            {
                "region_code": region_code,
                "region_name": region_name,
                "nx": nx,
                "ny": ny,
                "grid_flat_index": (ny - 1) * GRID_WIDTH + (nx - 1),
                "source_station_count": len(source_stations),
                "source_station_ids": "|".join(
                    clean(row["station_id"]) for row in source_stations
                ),
                "source_station_names": "|".join(
                    clean(row["station_name"]) for row in source_stations
                ),
                "station_selection_version": ASOS_STATION_SELECTION_VERSION,
                "forecast_grid_mapping_version": FORECAST_GRID_MAPPING_VERSION,
            }
        )
    return sorted(
        output,
        key=lambda row: (row["region_code"], row["nx"], row["ny"]),
    )


def write_grid_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=OUTPUT_FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def build_report(stations, grid_rows):
    expected_regions = {int(row["region_code"]) for row in REGIONS}
    actual_regions = {row["region_code"] for row in grid_rows}
    duplicate_region_grid_count = len(grid_rows) - len(
        {(row["region_code"], row["nx"], row["ny"]) for row in grid_rows}
    )
    source_station_count = sum(row["source_station_count"] for row in grid_rows)
    seoul_grid = None
    for row in grid_rows:
        if SEOUL_STATION_ID in row["source_station_ids"].split("|"):
            seoul_grid = (row["nx"], row["ny"])
            break
    errors = {
        "source_station_count_mismatch": source_station_count != len(stations),
        "region_set_mismatch": actual_regions != expected_regions,
        "duplicate_region_grid_count": duplicate_region_grid_count,
        "seoul_anchor_mismatch": seoul_grid != SEOUL_EXPECTED_GRID,
    }
    return {
        "status": "FAIL" if any(errors.values()) else "PASS",
        "station_selection_version": ASOS_STATION_SELECTION_VERSION,
        "forecast_grid_mapping_version": FORECAST_GRID_MAPPING_VERSION,
        "grid_specification": {
            "projection": "Lambert Conformal Conic",
            "grid_size_km": GRID_SIZE_KM,
            "grid_width": GRID_WIDTH,
            "grid_height": GRID_HEIGHT,
            "coordinate_base": 1,
        },
        "selected_station_count": len(stations),
        "mapped_source_station_count": source_station_count,
        "region_count": len(actual_regions),
        "region_grid_count": len(grid_rows),
        "global_unique_grid_count": len({(row["nx"], row["ny"]) for row in grid_rows}),
        "collapsed_station_count": len(stations) - len(grid_rows),
        "region_grid_counts": dict(
            sorted(Counter(row["region_name"] for row in grid_rows).items())
        ),
        "seoul_anchor": {
            "station_id": SEOUL_STATION_ID,
            "expected_nx": SEOUL_EXPECTED_GRID[0],
            "expected_ny": SEOUL_EXPECTED_GRID[1],
            "actual_nx": seoul_grid[0] if seoul_grid else None,
            "actual_ny": seoul_grid[1] if seoul_grid else None,
        },
        "validation_errors": errors,
    }


def main():
    configure_utf8_stdio()
    args = parse_args()
    stations = load_selected_stations(args.input)
    grid_rows = build_grid_rows(stations)
    report = build_report(stations, grid_rows)
    write_grid_csv(args.output, grid_rows)
    write_json(args.report, report)

    print("단기예보 고정 격자 매핑")
    print("selected stations:", len(stations))
    print("region grids:", len(grid_rows))
    print("collapsed stations:", report["collapsed_station_count"])
    print("regions:", report["region_count"])
    print("output:", args.output.resolve())
    print("validation report:", args.report.resolve())
    if report["status"] != "PASS":
        raise RuntimeError("단기예보 고정 격자 매핑 검증에 실패했습니다.")
    print("PASS: 확정 ASOS 관측소를 지역별 단기예보 고정 격자로 변환했습니다.")


if __name__ == "__main__":
    main()
