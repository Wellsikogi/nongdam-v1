import csv

from mvp_pipeline.validate_operational_price_references import (
    require_unique,
    split_codes,
)


def test_split_codes_supports_grouped_auction_varieties():
    assert split_codes("22;32;42") == ["22", "32", "42"]


def test_require_unique_reports_duplicate_business_key():
    rows = [
        {"source": "retail", "item": "141", "variety": "01"},
        {"source": "retail", "item": "141", "variety": "01"},
    ]
    errors = []

    require_unique(rows, ("source", "item", "variety"), "test", errors)

    assert errors and "업무키 중복" in errors[0]


def test_operational_reference_csv_is_utf8_and_has_no_duplicate_keys():
    path = "data/mvp/reference/operational_price/price_variety_mapping.csv"
    with open(path, encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    keys = {
        (row["source"], row["price_item_cd"], row["price_variety_cd"]) for row in rows
    }

    assert len(rows) == 99
    assert len(keys) == len(rows)
    assert not any(row["item_code"] == "SESAME" for row in rows)
    potato = [row for row in rows if row["item_code"] == "POTATO"]
    assert {
        (row["source"], row["price_variety_cd"], row["mapping_mode"]) for row in potato
    } == {
        ("retail", "01", "representative_variety"),
        ("wholesale", "01", "representative_variety"),
    }


def test_rare_shinano_gold_is_explicitly_excluded_from_wholesale_price():
    path = "data/mvp/reference/operational_price/price_variety_exclusion.csv"
    with open(path, encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))

    excluded = [
        row
        for row in rows
        if (row["source"], row["price_item_cd"], row["price_variety_cd"])
        == ("wholesale", "411", "08")
    ]
    assert len(excluded) == 1
    assert excluded[0]["item_code"] == "APPLE"
    assert excluded[0]["mapping_mode"] == "excluded_out_of_scope"
    assert excluded[0]["exclusion_reason"]
