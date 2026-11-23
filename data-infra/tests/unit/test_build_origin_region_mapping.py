import pytest

from mvp_pipeline.build_origin_region_mapping import (
    build_legacy_postcode_exact_index,
    build_legacy_postcode_prefix_index,
    build_mapping_rows,
    current_postcode_region_code,
    map_observed_origin,
    map_origin_name,
    truncated_legacy_postcode_region_code,
    write_mapping_csv,
)
from mvp_pipeline.contracts import REGIONS

REGION_INDEX = {row["region_code"]: row["region_name"] for row in REGIONS}


@pytest.mark.parametrize(
    ("origin_name", "expected_code", "expected_name"),
    [
        (
            "서울 종로구",
            1,
            "서울",
        ),
        (
            "부산광역시 강서구",
            2,
            "부산",
        ),
        (
            "강원특별자치도 평창군",
            9,
            "강원",
        ),
        (
            "전북특별자치도 장수군",
            12,
            "전북",
        ),
        (
            "제주특별자치도 제주시",
            16,
            "제주",
        ),
    ],
)
def test_map_origin_name_maps_domestic_region(
    origin_name,
    expected_code,
    expected_name,
):
    result = map_origin_name(
        origin_name=origin_name,
        region_index=REGION_INDEX,
    )

    assert result["region_code"] == expected_code
    assert result["region_name"] == expected_name
    assert result["mapping_status"] == "MAPPED"


def test_map_origin_name_maps_sejong_to_chungnam():
    result = map_origin_name(
        origin_name="세종시 세종시",
        region_index=REGION_INDEX,
    )

    assert result["region_code"] == 11
    assert result["region_name"] == "충남"
    assert result["mapping_status"] == "MAPPED"


def test_gwangju_city_and_gyeonggi_gwangju_are_separate():
    gwangju_city = map_origin_name(
        origin_name="광주광역시 북구",
        region_index=REGION_INDEX,
    )

    gyeonggi_gwangju = map_origin_name(
        origin_name="경기 광주시",
        region_index=REGION_INDEX,
    )

    assert gwangju_city["region_code"] == 5
    assert gwangju_city["region_name"] == "광주"

    assert gyeonggi_gwangju["region_code"] == 8
    assert gyeonggi_gwangju["region_name"] == "경기"


def test_map_origin_name_classifies_foreign_country():
    result = map_origin_name(
        origin_name="중국 산동성",
        region_index=REGION_INDEX,
    )

    assert result["region_code"] == ""
    assert result["region_name"] == ""
    assert result["mapping_status"] == "EXCLUDED_FOREIGN"


def test_map_origin_name_marks_missing_name():
    result = map_origin_name(
        origin_name="",
        region_index=REGION_INDEX,
    )

    assert result["region_code"] == ""
    assert result["region_name"] == ""
    assert result["mapping_status"] == "MISSING_ORIGIN_NAME"


def test_build_mapping_rows_creates_sorted_rows():
    source_rows = [
        {
            "plor_cd": "200000",
            "plor_nm": "강원 강릉시",
        },
        {
            "plor_cd": "100000",
            "plor_nm": "서울특별시 서울 중구",
        },
    ]

    result = build_mapping_rows(source_rows)

    assert [row["origin_code"] for row in result] == [
        "100000",
        "200000",
    ]

    assert result[0]["region_name"] == "서울"
    assert result[1]["region_name"] == "강원"


def test_build_mapping_rows_rejects_duplicate_code():
    source_rows = [
        {
            "plor_cd": "100000",
            "plor_nm": "서울 중구",
        },
        {
            "plor_cd": "100000",
            "plor_nm": "서울 종로구",
        },
    ]

    with pytest.raises(
        RuntimeError,
        match="중복된 산지코드",
    ):
        build_mapping_rows(source_rows)


@pytest.mark.parametrize(
    ("postcode", "expected_region_code"),
    [
        ("03000", 1),
        ("30100", 11),
        ("50100", 15),
        ("61100", 5),
        ("63100", 16),
        ("056999", 12),
    ],
)
def test_current_postcode_region_code(postcode, expected_region_code):
    assert current_postcode_region_code(postcode) == expected_region_code


def test_observed_legacy_postcode_uses_unambiguous_standard_prefix():
    standard_rows = build_mapping_rows(
        [
            {"plor_cd": "561201", "plor_nm": "전북 전주시"},
            {"plor_cd": "561202", "plor_nm": "전북 전주시"},
        ]
    )
    prefix_index = build_legacy_postcode_prefix_index(standard_rows)

    result = map_observed_origin(
        origin_code="561300",
        origin_name="",
        region_index=REGION_INDEX,
        legacy_postcode_prefix_index=prefix_index,
    )

    assert result["region_code"] == 12
    assert result["mapping_rule"] == "legacy_postcode_prefix:561"


def test_observed_foreign_code_is_not_marked_as_mapping_failure():
    result = map_observed_origin(
        origin_code="800CHN",
        origin_name="중국",
        region_index=REGION_INDEX,
        legacy_postcode_prefix_index={},
    )

    assert result["mapping_status"] == "EXCLUDED_FOREIGN"


def test_truncated_legacy_postcode_requires_exact_trailing_zero_candidate():
    exact_index = {"770800": 14}

    assert truncated_legacy_postcode_region_code("77080", exact_index) == (
        14,
        "770800",
    )
    assert truncated_legacy_postcode_region_code("51281", exact_index) == (
        None,
        None,
    )


def test_build_mapping_rows_repairs_missing_trailing_zero_code():
    result = build_mapping_rows(
        [
            {"plor_cd": "77080", "plor_nm": ""},
            {"plor_cd": "770800", "plor_nm": "경북 영천시 금호읍"},
        ]
    )

    repaired = next(row for row in result if row["origin_code"] == "77080")
    exact_index = build_legacy_postcode_exact_index(result)

    assert repaired["region_code"] == 14
    assert repaired["mapping_status"] == "MAPPED"
    assert repaired["mapping_rule"] == ("legacy_postcode_trailing_zero_repair:770800")
    assert exact_index["770800"] == 14


def test_build_mapping_rows_applies_only_verified_current_postcode_override():
    result = build_mapping_rows(
        [
            {"plor_cd": "623820", "plor_nm": ""},
            {"plor_cd": "512812", "plor_nm": ""},
        ]
    )

    repaired = next(row for row in result if row["origin_code"] == "623820")
    unresolved = next(row for row in result if row["origin_code"] == "512812")

    assert repaired["region_code"] == 5
    assert repaired["mapping_status"] == "MAPPED"
    assert repaired["mapping_rule"] == ("verified_current_postcode_right_padding:62382")
    assert unresolved["mapping_status"] == "MISSING_ORIGIN_NAME"


def test_build_mapping_rows_adds_observed_missing_codes():
    result = build_mapping_rows(
        [{"plor_cd": "561201", "plor_nm": "전북 전주시"}],
        observed_rows=[
            {
                "origin_code": "561300",
                "origin_name": "",
                "row_count": "10",
            }
        ],
    )

    row = next(row for row in result if row["origin_code"] == "561300")
    assert row["region_code"] == 12


def test_standard_800_code_is_classified_as_foreign_even_for_new_country():
    result = build_mapping_rows(
        [{"plor_cd": "800PH", "plor_nm": "필리핀"}],
    )

    assert result[0]["mapping_status"] == "EXCLUDED_FOREIGN"


def test_write_mapping_csv_replaces_completed_temporary_file(tmp_path):
    output = tmp_path / "origin_mapping.csv"
    rows = build_mapping_rows([{"plor_cd": "770800", "plor_nm": "경북 영천시 금호읍"}])

    write_mapping_csv(output, rows)

    assert output.exists()
    assert "경북 영천시 금호읍" in output.read_text(encoding="utf-8-sig")
    assert not output.with_suffix(".csv.tmp").exists()
