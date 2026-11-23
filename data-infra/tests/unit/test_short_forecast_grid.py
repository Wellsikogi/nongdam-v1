import pytest

from mvp_pipeline.collect_short_forecast_grid_history import EXPECTED_VALUE_COUNT
from mvp_pipeline.short_forecast_grid import extract_selected_grid_values


def grid_bytes(overrides=None):
    values = [b"0"] * EXPECTED_VALUE_COUNT
    for index, value in (overrides or {}).items():
        values[index] = str(value).encode()
    return b"\n".join(values)


def test_extracts_only_requested_grid_indices_in_requested_sorted_order():
    content = grid_bytes({0: 1.5, 18833: 27, EXPECTED_VALUE_COUNT - 1: 9})

    values = extract_selected_grid_values(
        content, [EXPECTED_VALUE_COUNT - 1, 18833, 0], "TMP"
    )

    assert values == [1.5, 27.0, 9.0]


def test_converts_variable_missing_marker_to_none():
    content = grid_bytes({10: -50, 20: -99})

    assert extract_selected_grid_values(content, [10, 20], "TMP") == [None, None]
    assert extract_selected_grid_values(content, [10, 20], "PCP") == [-50.0, None]


def test_treats_kma_all_zero_temperature_grid_as_unavailable():
    content = grid_bytes()

    assert extract_selected_grid_values(content, [10, 20, 30], "TMP") == [
        None,
        None,
        None,
    ]
    assert extract_selected_grid_values(content, [10, 20, 30], "PCP") == [
        0.0,
        0.0,
        0.0,
    ]


def test_rejects_grid_with_wrong_value_count():
    with pytest.raises(ValueError, match="격자 개수"):
        extract_selected_grid_values(b"1 2 3", [0, 1], "TMP")
