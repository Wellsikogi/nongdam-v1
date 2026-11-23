from mvp_pipeline.common import write_json
from mvp_pipeline.validate_asos_bronze import validate_asos_bronze

STATIONS = [
    {
        "station_id": "108",
        "station_name": "서울",
    }
]


def write_station(tmp_path, rows, *, total_count=None):
    write_json(
        tmp_path / "station=108.json",
        {
            "metadata": {
                "station_id": "108",
                "start_date": "20230801",
                "end_date": "20230802",
                "total_count": len(rows) if total_count is None else total_count,
            },
            "rows": rows,
        },
    )


def valid_row(weather_date):
    return {
        "stnId": "108",
        "stnNm": "서울",
        "tm": weather_date,
        "avgTa": "25.0",
        "minTa": "20.0",
        "maxTa": "30.0",
        "sumRn": "",
    }


def validate(tmp_path):
    return validate_asos_bronze(
        input_root=tmp_path,
        stations=STATIONS,
        start_date="20230801",
        end_date="20230802",
    )


def test_validate_asos_bronze_passes_complete_data(tmp_path):
    write_station(tmp_path, [valid_row("2023-08-01"), valid_row("2023-08-02")])

    report = validate(tmp_path)

    assert report["status"] == "PASS"
    assert report["total_rows"] == 2
    assert report["duplicate_station_date_count"] == 0


def test_validate_asos_bronze_fails_missing_station_file(tmp_path):
    report = validate(tmp_path)

    assert report["status"] == "FAIL"
    assert report["missing_station_ids"] == ["108"]


def test_validate_asos_bronze_fails_duplicate_date(tmp_path):
    write_station(tmp_path, [valid_row("2023-08-01"), valid_row("2023-08-01")])

    report = validate(tmp_path)

    assert report["status"] == "FAIL"
    assert report["duplicate_station_date_count"] == 1


def test_validate_asos_bronze_fails_invalid_number(tmp_path):
    row = valid_row("2023-08-01")
    row["avgTa"] = "not-a-number"
    write_station(tmp_path, [row, valid_row("2023-08-02")])

    report = validate(tmp_path)

    assert report["status"] == "FAIL"
    assert report["invalid_numeric_value_count"] == 1


def test_validate_asos_bronze_warns_missing_date(tmp_path):
    write_station(tmp_path, [valid_row("2023-08-01")])

    report = validate(tmp_path)

    assert report["status"] == "WARNING"
    assert report["missing_station_date_count"] == 1
