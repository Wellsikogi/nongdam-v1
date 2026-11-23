from mvp_pipeline.build_auction_variety_eligibility import (
    build_eligibility_rows,
    classify_standard_variety,
)


def make_policy(
    collection_code,
    *,
    mode="all_domestic_fresh",
    target="",
    included=(),
    excluded=(),
    processed=(),
    overrides=None,
    observed=(),
):
    return {
        "collection_code": collection_code,
        "policy_mode": mode,
        "default_target_item_code": target,
        "included_small_class_codes": tuple(included),
        "excluded_small_class_codes": tuple(excluded),
        "processed_small_class_codes": tuple(processed),
        "code_target_overrides": overrides or {},
        "source_observed_include_codes": tuple(observed),
        "policy_note": "test",
    }


def make_good(large, middle, small, name):
    return {
        "gds_lclsf_cd": large,
        "gds_lclsf_nm": "대분류",
        "gds_mclsf_cd": middle,
        "gds_mclsf_nm": "중분류",
        "gds_sclsf_cd": small,
        "gds_sclsf_nm": name,
    }


def test_import_is_detected_by_name_not_by_code_number():
    policy = make_policy("TOMATO", target="TOMATO")

    domestic = classify_standard_variety(policy, "98", "티와이토마시아")
    imported = classify_standard_variety(policy, "98", "토마토(수입)")

    assert domestic[1:3] == ("ELIGIBLE", True)
    assert imported[1:3] == ("EXCLUDED_IMPORT", False)


def test_processed_and_explicit_scope_rules_are_preserved():
    cabbage = make_policy(
        "CABBAGE",
        target="CABBAGE",
        processed=("09", "11"),
    )
    apple = make_policy(
        "APPLE",
        mode="include_only",
        target="APPLE",
        included=("03", "04", "17"),
    )

    assert classify_standard_variety(cabbage, "11", "절임배추")[1:3] == (
        "EXCLUDED_PROCESSED",
        False,
    )
    assert classify_standard_variety(apple, "17", "홍로")[1:3] == (
        "ELIGIBLE",
        True,
    )
    assert classify_standard_variety(apple, "29", "감홍")[1:3] == (
        "EXCLUDED_OUT_OF_SCOPE",
        False,
    )


def test_collection_can_merge_or_split_into_operational_items():
    items = [
        {"item_code": "CABBAGE", "item_name": "배추"},
        {"item_code": "AEHOBAK", "item_name": "애호박"},
        {"item_code": "ZUCCHINI", "item_name": "쥬키니"},
    ]
    collections = [
        {
            "collection_code": "CABBAGE_YOUNG",
            "collection_name": "얼갈이·알배기배추",
            "auction_lclsf_cd": "10",
            "auction_mclsf_cd": "02",
        },
        {
            "collection_code": "PUMPKIN",
            "collection_name": "호박",
            "auction_lclsf_cd": "09",
            "auction_mclsf_cd": "02",
        },
    ]
    policies = [
        make_policy(
            "CABBAGE_YOUNG",
            mode="include_only",
            target="CABBAGE",
            included=("01", "03"),
        ),
        make_policy(
            "PUMPKIN",
            mode="include_only",
            overrides={"01": "AEHOBAK", "02": "ZUCCHINI"},
        ),
    ]
    goods = [
        make_good("10", "02", "01", "얼갈이배추(일반)"),
        make_good("09", "02", "01", "애호박"),
        make_good("09", "02", "02", "쥬키니호박"),
        make_good("09", "02", "05", "단호박"),
    ]

    rows = build_eligibility_rows(goods, collections, policies, items)
    index = {(row["collection_code"], row["small_class_code"]): row for row in rows}

    assert index[("CABBAGE_YOUNG", "01")]["item_code"] == "CABBAGE"
    assert index[("PUMPKIN", "01")]["item_code"] == "AEHOBAK"
    assert index[("PUMPKIN", "02")]["item_code"] == "ZUCCHINI"
    assert index[("PUMPKIN", "05")]["is_eligible"] == "false"


def test_source_observed_item_level_code_is_added():
    items = [{"item_code": "ONION", "item_name": "양파"}]
    collections = [
        {
            "collection_code": "ONION",
            "collection_name": "양파",
            "auction_lclsf_cd": "12",
            "auction_mclsf_cd": "01",
        }
    ]
    policies = [make_policy("ONION", target="ONION", observed=("00",))]
    goods = [make_good("12", "01", "01", "양파(일반)")]

    rows = build_eligibility_rows(goods, collections, policies, items)
    observed = next(row for row in rows if row["small_class_code"] == "00")

    assert observed["is_eligible"] == "true"
    assert observed["eligibility_rule"] == "source_observed_item_level"
