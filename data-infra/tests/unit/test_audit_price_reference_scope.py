from mvp_pipeline.audit_price_reference_scope import (
    new_variety_summary,
    serialise_variety_summary,
    update_date_range,
)


def test_serialise_variety_summary_marks_unknown_shared_code_for_review():
    summary = new_variety_summary()
    summary["row_count"] = 2
    summary["valid_price_row_count"] = 1
    summary["item_names"].add("호박")
    summary["variety_names"].add("애호박")
    summary["location_codes"].add("1101")
    summary["location_names"].add("서울")
    update_date_range(summary, "20260802")
    update_date_range(summary, "20260801")

    row = serialise_variety_summary(
        ("retail", "224", "01"),
        summary,
        {"224": {"AEHOBAK", "ZUCCHINI"}},
        {},
    )

    assert row["mapping_status"] == "UNREVIEWED"
    assert row["candidate_item_codes"] == ["AEHOBAK", "ZUCCHINI"]
    assert row["date_count"] == 2
    assert row["first_date"] == "20260801"
    assert row["last_date"] == "20260802"


def test_serialise_variety_summary_uses_reviewed_mapping():
    summary = new_variety_summary()
    current = {
        ("wholesale", "211", "02"): {
            "status": "INCLUDED",
            "item_code": "CABBAGE",
            "canonical_variety_code": "CABBAGE_HIGHLAND",
            "mapping_mode": "exact_variety",
            "reason": "",
        }
    }

    row = serialise_variety_summary(
        ("wholesale", "211", "02"),
        summary,
        {"211": {"CABBAGE"}},
        current,
    )

    assert row["mapping_status"] == "INCLUDED"
    assert row["mapped_item_code"] == "CABBAGE"
    assert row["canonical_variety_code"] == "CABBAGE_HIGHLAND"
