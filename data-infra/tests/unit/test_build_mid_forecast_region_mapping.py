from mvp_pipeline.build_mid_forecast_region_mapping import (
    LAND_TARGETS,
    build_mapping_rows,
    build_report,
    map_temperature_region,
)


def test_temperature_mapping_keeps_agreed_metropolitan_and_province_boundaries():
    assert map_temperature_region("11B10101", "서울") == (1, "seoul_city")
    assert map_temperature_region("11B20201", "인천") == (
        4,
        "incheon_city_or_ganghwa",
    )
    assert map_temperature_region("11B20702", "광주") == (
        8,
        "gyeonggi_city_county",
    )
    assert map_temperature_region("11F20501", "광주") == (
        5,
        "gwangju_metropolitan_city",
    )


def test_sejong_is_chungnam_and_gunwi_is_daegu():
    assert map_temperature_region("11C20404", "세종") == (
        11,
        "chungnam_including_sejong",
    )
    assert map_temperature_region("11H10603", "군위") == (
        3,
        "daegu_including_gunwi",
    )


def test_north_korea_and_ieodo_are_explicitly_excluded():
    assert map_temperature_region("11J20001", "평양") == (
        None,
        "north_korea_out_of_scope",
    )
    assert map_temperature_region("11G00601", "이어도") == (
        None,
        "offshore_non_agricultural_point",
    )


def test_land_mapping_replicates_broad_zones_and_covers_all_regions():
    names = {source_id: source_id for source_id in LAND_TARGETS}
    temperature_examples = {
        "11B10101",
        "11H20201",
        "11H10701",
        "11B20201",
        "11F20501",
        "11C20401",
        "11H20101",
        "11B20701",
        "11D10301",
        "11C10301",
        "11C20404",
        "11F10201",
        "11F20301",
        "11H10101",
        "11H20301",
        "11G00201",
    }
    names.update({source_id: source_id for source_id in temperature_examples})
    rows = build_mapping_rows(temperature_examples, set(LAND_TARGETS), names)
    report = build_report(rows, temperature_examples, set(LAND_TARGETS))

    assert report["status"] == "PASS"
    seoul_zone_targets = {
        int(row["region_code"]) for row in rows if row["source_region_id"] == "11B00000"
    }
    assert seoul_zone_targets == {1, 4, 8}
    assert report["validation_errors"]["duplicate_source_target_count"] == 0
