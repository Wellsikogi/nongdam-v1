from mvp_pipeline.build_price_silver import (
    deduplicate_exact_rows,
    resolve_price_variety,
)


def test_deduplicate_exact_rows_preserves_first_row():
    first = {"date": "20260801", "price": "3000"}
    second = {"date": "20260801", "price": "4000"}

    rows, removed = deduplicate_exact_rows([first, first.copy(), second])

    assert rows == [first, second]
    assert removed == 1


def test_resolve_price_variety_preserves_gold_exclusion_in_silver():
    key = ("retail", "245", "02")
    exclusion = {
        "canonical_variety_code": "ONION_FRESH_UNRESOLVED",
        "exclusion_reason": "unclear_scope",
    }

    variety, status, reason = resolve_price_variety(key, {}, {key: exclusion})

    assert variety == exclusion
    assert status == "EXCLUDED"
    assert reason == "unclear_scope"
