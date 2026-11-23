import csv

import pytest

from mvp_pipeline.collect_asos_history import load_selected_stations


def write_selection(path, rows):
    fields = (
        "station_id",
        "station_name",
        "longitude",
        "latitude",
        "selected_for_mvp",
    )
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def test_load_selected_stations_filters_inactive_rows(tmp_path):
    path = tmp_path / "selection.csv"
    write_selection(
        path,
        [
            {
                "station_id": "108",
                "station_name": "서울",
                "longitude": "126.97",
                "latitude": "37.57",
                "selected_for_mvp": "true",
            },
            {
                "station_id": "999",
                "station_name": "제외",
                "longitude": "127.00",
                "latitude": "38.00",
                "selected_for_mvp": "false",
            },
        ],
    )

    assert [row["station_id"] for row in load_selected_stations(path)] == ["108"]


def test_load_selected_stations_rejects_duplicate_station_id(tmp_path):
    path = tmp_path / "selection.csv"
    row = {
        "station_id": "108",
        "station_name": "서울",
        "longitude": "126.97",
        "latitude": "37.57",
        "selected_for_mvp": "true",
    }
    write_selection(path, [row, row])

    with pytest.raises(RuntimeError, match="중복 station_id"):
        load_selected_stations(path)
