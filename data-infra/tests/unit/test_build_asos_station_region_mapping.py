import pytest

from mvp_pipeline.build_asos_station_region_mapping import (
    build_mapping_rows,
    extract_law_id,
    extract_station_address,
    map_law_id,
)
from mvp_pipeline.contracts import REGIONS

REGION_INDEX = {row["region_code"]: row["region_name"] for row in REGIONS}


@pytest.mark.parametrize(
    ("law_id", "expected_code", "expected_name"),
    [
        ("1111017800", 1, "서울"),
        ("3611010800", 11, "충남"),
        ("5111025024", 9, "강원"),
        ("5213010300", 12, "전북"),
        ("5011010700", 16, "제주"),
    ],
)
def test_map_law_id_maps_region(law_id, expected_code, expected_name):
    result = map_law_id(law_id, REGION_INDEX)

    assert result["region_code"] == expected_code
    assert result["region_name"] == expected_name
    assert result["mapping_status"] == "MAPPED"


def test_integrated_gwangju_and_jeonnam_remain_separate_contract_regions():
    former_gwangju = map_law_id("1230010900", REGION_INDEX)
    former_jeonnam = map_law_id("1211010300", REGION_INDEX)

    assert former_gwangju["region_code"] == 5
    assert former_gwangju["region_name"] == "광주"
    assert former_jeonnam["region_code"] == 13
    assert former_jeonnam["region_name"] == "전남"


def test_extracts_law_id_and_address_when_english_name_has_space():
    raw_line = (
        "259 126.0 34.0 1 1 1 1 1 1 259 강진군 Gangjin Gun "
        "11F20303 1277025021 ---- 전남광주통합특별시 강진군 군동면"
    )

    assert extract_law_id(raw_line) == "1277025021"
    assert extract_station_address(raw_line) == "전남광주통합특별시 강진군 군동면"


def test_build_mapping_rows_creates_sorted_rows():
    stations = [
        {
            "station_id": "239",
            "station_name": "세종",
            "longitude": "127.0",
            "latitude": "36.0",
            "raw_station_line": "239 x 3611010800 ---- 세종특별자치시 새롬동",
        },
        {
            "station_id": "108",
            "station_name": "서울",
            "longitude": "126.9",
            "latitude": "37.5",
            "raw_station_line": "108 x 1111017800 ---- 서울특별시 종로구",
        },
    ]

    rows = build_mapping_rows(stations)

    assert [row["station_id"] for row in rows] == ["108", "239"]
    assert rows[0]["region_name"] == "서울"
    assert rows[1]["region_name"] == "충남"


def test_build_mapping_rows_rejects_duplicate_station_id():
    station = {
        "station_id": "108",
        "station_name": "서울",
        "longitude": "126.9",
        "latitude": "37.5",
        "raw_station_line": "108 x 1111017800 ---- 서울특별시 종로구",
    }

    with pytest.raises(RuntimeError, match="중복 ASOS 관측소 ID"):
        build_mapping_rows([station, station])
