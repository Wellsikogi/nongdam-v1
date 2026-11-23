from mvp_pipeline.build_forecast_grid_mapping import (
    build_grid_rows,
    lat_lon_to_grid,
)


def selected_station(station_id, region_code, region_name, latitude, longitude):
    return {
        "station_id": station_id,
        "station_name": f"관측소-{station_id}",
        "region_code": str(region_code),
        "region_name": region_name,
        "latitude": str(latitude),
        "longitude": str(longitude),
    }


def test_converts_seoul_asos_location_to_verified_forecast_grid():
    assert lat_lon_to_grid(37.57142, 126.9658) == (60, 127)


def test_collapses_same_grid_only_within_same_region():
    stations = [
        selected_station("1", 1, "서울", 37.57142, 126.9658),
        selected_station("2", 1, "서울", 37.57142, 126.9658),
        selected_station("3", 8, "경기", 37.57142, 126.9658),
    ]

    rows = build_grid_rows(stations)

    assert len(rows) == 2
    seoul = next(row for row in rows if row["region_code"] == 1)
    gyeonggi = next(row for row in rows if row["region_code"] == 8)
    assert seoul["source_station_count"] == 2
    assert seoul["source_station_ids"] == "1|2"
    assert (seoul["nx"], seoul["ny"]) == (60, 127)
    assert gyeonggi["source_station_count"] == 1


def test_flat_index_matches_one_based_149_column_grid():
    rows = build_grid_rows([selected_station("108", 1, "서울", 37.57142, 126.9658)])

    assert rows[0]["grid_flat_index"] == (127 - 1) * 149 + (60 - 1)
