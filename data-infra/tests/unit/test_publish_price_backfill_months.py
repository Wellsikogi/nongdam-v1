import json

import pytest

from mvp_pipeline.publish_price_backfill_months import (
    expected_date_range,
    inspect_month,
    iter_months,
    validate_month_document,
)


def sample_document():
    return {
        "metadata": {
            "start_date": "20230801",
            "end_date": "20230831",
            "retail_count": 1,
            "wholesale_count": 1,
        },
        "retail_rows": [{"exmn_ymd": "20230802"}],
        "wholesale_rows": [{"exmn_ymd": "20230803"}],
    }


def test_expected_date_range_handles_leap_month():
    assert expected_date_range(2024, 2) == ("20240201", "20240229")


def test_iter_months_crosses_year_boundary():
    assert list(iter_months((2023, 11), (2024, 2))) == [
        (2023, 11),
        (2023, 12),
        (2024, 1),
        (2024, 2),
    ]


def test_validate_month_document_checks_counts_and_dates():
    assert validate_month_document(sample_document(), 2023, 8) == {
        "retail_row_count": 1,
        "wholesale_row_count": 1,
        "total_row_count": 2,
    }


def test_validate_month_document_rejects_out_of_month_row():
    document = sample_document()
    document["retail_rows"][0]["exmn_ymd"] = "20230901"

    with pytest.raises(RuntimeError, match="요청 월 밖"):
        validate_month_document(document, 2023, 8)


def test_inspect_month_reads_utf8_json(tmp_path):
    path = tmp_path / "prices.json"
    path.write_text(json.dumps(sample_document(), ensure_ascii=False), encoding="utf-8")

    result = inspect_month(path, 2023, 8)

    assert result["status"] == "READY"
    assert result["total_row_count"] == 2
