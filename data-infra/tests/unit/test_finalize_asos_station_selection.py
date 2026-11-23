from mvp_pipeline.finalize_asos_station_selection import evaluate_station

THRESHOLDS = {
    "max_date_missing_rate": 0.02,
    "max_temperature_missing_rate": 0.02,
    "max_invalid_temperature_order_rate": 0.001,
}


def station_row(**overrides):
    row = {
        "mapping_status": "MAPPED",
        "longitude": "126.9",
        "latitude": "37.5",
        "bronze_file_missing": False,
        "duplicate_date_count": 0,
        "out_of_range_date_count": 0,
        "invalid_numeric_value_count": 0,
        "date_missing_rate": 0.001,
        "avg_temp_missing_rate": 0.01,
        "min_temp_missing_rate": 0.01,
        "max_temp_missing_rate": 0.01,
        "invalid_temperature_order_rate": 0.0009,
    }
    row.update(overrides)
    return row


def test_selects_station_that_meets_mvp_thresholds():
    result = evaluate_station(station_row(), THRESHOLDS)

    assert result == {
        "selected_for_mvp": True,
        "selection_status": "SELECTED",
        "selection_reason": "MEETS_MVP_THRESHOLDS",
    }


def test_requires_review_when_temperature_missing_rate_exceeds_threshold():
    result = evaluate_station(
        station_row(avg_temp_missing_rate=0.0201),
        THRESHOLDS,
    )

    assert result["selected_for_mvp"] is False
    assert result["selection_status"] == "REVIEW_REQUIRED"
    assert "LOW_TEMPERATURE_COVERAGE" in result["selection_reason"]


def test_requires_review_for_structural_quality_problem():
    result = evaluate_station(
        station_row(duplicate_date_count=1, invalid_numeric_value_count=1),
        THRESHOLDS,
    )

    assert result["selected_for_mvp"] is False
    assert "DUPLICATE_DATES" in result["selection_reason"]
    assert "INVALID_NUMERIC_VALUES" in result["selection_reason"]
