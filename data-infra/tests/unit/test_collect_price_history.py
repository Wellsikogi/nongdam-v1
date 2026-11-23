from datetime import date

import pytest

from mvp_pipeline.collect_price_history import (
    iter_months,
    month_date_range,
    parse_month,
    validate_rows,
)


def test_parse_month():
    assert parse_month("2023-08") == date(2023, 8, 1)


@pytest.mark.parametrize("value", ["202308", "2023-8", "23-08", "2023-13"])
def test_parse_month_rejects_invalid_value(value):
    with pytest.raises(ValueError, match="잘못된 월 형식"):
        parse_month(value)


def test_iter_months_crosses_year_boundary():
    assert list(iter_months(date(2023, 11, 1), date(2024, 2, 1))) == [
        date(2023, 11, 1),
        date(2023, 12, 1),
        date(2024, 1, 1),
        date(2024, 2, 1),
    ]


def test_month_date_range_handles_leap_year():
    assert month_date_range(date(2024, 2, 1)) == ("20240201", "20240229")


def test_validate_rows_accepts_requested_month():
    validate_rows(
        rows=[{"exmn_ymd": "20240201"}, {"exmn_ymd": "20240229"}],
        start_date="20240201",
        end_date="20240229",
        source="retail",
    )


def test_validate_rows_rejects_outside_date():
    with pytest.raises(RuntimeError, match="요청 월과 다른 가격 행"):
        validate_rows(
            rows=[{"exmn_ymd": "20240301"}],
            start_date="20240201",
            end_date="20240229",
            source="wholesale",
        )
