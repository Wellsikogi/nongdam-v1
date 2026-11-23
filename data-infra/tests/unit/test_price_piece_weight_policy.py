from copy import deepcopy
from pathlib import Path

import pytest

from mvp_pipeline.price_piece_weight_policy import read_policy, validate_policy_rows

POLICY_PATH = (
    Path(__file__).resolve().parents[2]
    / "data/mvp/reference/operational_price/price_piece_weight_policy.csv"
)


def test_operational_piece_weight_policy_is_valid():
    rows = read_policy(POLICY_PATH)

    assert validate_policy_rows(rows)["row_count"] == 29
    assert validate_policy_rows(rows)["applied_row_count"] == 29
    assert {row["item_code"] for row in rows} == {
        "APPLE",
        "PEAR",
        "WATERMELON",
        "CABBAGE",
        "CABBAGE_ROUND",
        "CUCUMBER",
        "AEHOBAK",
        "ZUCCHINI",
        "RADISH",
        "PAPRIKA",
        "MELON",
        "BROCCOLI",
    }
    assert (
        next(row for row in rows if row["item_code"] == "BROCCOLI")["status"]
        == "PROJECT_ESTIMATE"
    )
    baby_cabbage = next(row for row in rows if row["source_item_code"] == "279")
    assert baby_cabbage["status"] == "PROJECT_ESTIMATE"
    assert baby_cabbage["grams_per_unit"] == "700"
    transition_rows = [
        row
        for row in rows
        if row["item_code"] == "WATERMELON"
        and row["valid_from_mmdd"] in {"0616", "1016"}
    ]
    assert len(transition_rows) == 2
    assert all(row["grams_per_unit"] == "8000" for row in transition_rows)


def test_overlapping_weight_period_is_rejected():
    rows = read_policy(POLICY_PATH)
    duplicate = deepcopy(rows[0])
    rows.append(duplicate)

    with pytest.raises(ValueError, match="기간 중복"):
        validate_policy_rows(rows)


def test_unverified_weight_cannot_be_applied_without_source():
    rows = read_policy(POLICY_PATH)
    rows[0]["source"] = ""

    with pytest.raises(ValueError, match="근거"):
        validate_policy_rows(rows)
