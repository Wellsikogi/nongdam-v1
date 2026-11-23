import pytest

from mvp_pipeline.collect_asos_history import (
    parse_station_rows,
    validate_date_range,
    validate_rows,
)

STATION_RAW = """
# STN header
108 126.96580000 37.57142000 11101 85.67 86.67 1.50 10.00 0.50 108 서울 Seoul 11B10101 1111017800 ---- 서울특별시
159 129.03203000 35.10468000 75101 69.56 70.90 1.50 18.00 1.30 159 부산 Busan 11H20201 2611011600 ---- 부산광역시
"""


def test_parse_station_rows():
    stations = parse_station_rows(STATION_RAW)

    assert stations == [
        {
            "station_id": "108",
            "longitude": "126.96580000",
            "latitude": "37.57142000",
            "station_name": "서울",
            "raw_station_line": STATION_RAW.strip().splitlines()[1],
        },
        {
            "station_id": "159",
            "longitude": "129.03203000",
            "latitude": "35.10468000",
            "station_name": "부산",
            "raw_station_line": STATION_RAW.strip().splitlines()[2],
        },
    ]


def test_parse_station_rows_rejects_duplicate_id():
    duplicate = STATION_RAW + STATION_RAW.strip().splitlines()[1]
    with pytest.raises(RuntimeError, match="중복 지점 ID"):
        parse_station_rows(duplicate)


def test_validate_date_range():
    validate_date_range("20230801", "20260731")
    with pytest.raises(ValueError, match="늦을 수 없습니다"):
        validate_date_range("20260731", "20230801")


def test_validate_rows():
    validate_rows(
        rows=[{"stnId": "108", "tm": "2023-08-01"}],
        station_id="108",
        start_date="20230801",
        end_date="20260731",
    )


def test_validate_rows_rejects_mismatch():
    with pytest.raises(RuntimeError, match="요청 범위와 다른 ASOS 행"):
        validate_rows(
            rows=[{"stnId": "159", "tm": "2023-07-31"}],
            station_id="108",
            start_date="20230801",
            end_date="20260731",
        )
