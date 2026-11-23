import pytest

from dags.publish_reference_data import validate_region_master_rows


def valid_region_rows():
    return [
        {"region_code": str(code), "region_name": f"지역{code}"}
        for code in range(1, 17)
    ]


def test_validate_region_master_rows_accepts_sixteen_regions():
    assert validate_region_master_rows(valid_region_rows()) == 16


def test_validate_region_master_rows_rejects_duplicate_code():
    rows = valid_region_rows()
    rows[-1]["region_code"] = "15"

    with pytest.raises(RuntimeError, match="중복 없이"):
        validate_region_master_rows(rows)


def test_validate_region_master_rows_rejects_empty_name():
    rows = valid_region_rows()
    rows[0]["region_name"] = ""

    with pytest.raises(RuntimeError, match="빈 지역명"):
        validate_region_master_rows(rows)
