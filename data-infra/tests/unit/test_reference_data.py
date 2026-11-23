import csv

import pytest

from mvp_pipeline.reference_data import (
    load_auction_collection_scope,
    load_auction_market_master,
    load_auction_variety_policy,
    load_item_source_mapping,
    load_operational_item_scope,
)

FIELDS = (
    "item_code",
    "item_name",
    "is_active",
    "price_item_cd",
    "auction_lclsf_cd",
    "auction_mclsf_cd",
)


def test_operational_scope_contains_35_active_training_items():
    rows = load_operational_item_scope()
    by_code = {row["item_code"]: row for row in rows}

    assert len(rows) == 35
    assert "SESAME" not in by_code
    all_rows = load_operational_item_scope(active_only=False)
    assert len(all_rows) == 36
    assert {row["item_code"]: row for row in all_rows}["SESAME"]["is_active"] is False
    assert {"RICE", "BUCKWHEAT", "PERILLA_SEED", "KABOCHA"}.isdisjoint(by_code)
    assert by_code["CABBAGE"]["price_item_codes"] == ("211", "215", "279")
    assert by_code["CABBAGE"]["auction_collection_codes"] == (
        "CABBAGE",
        "CABBAGE_YOUNG",
    )
    assert by_code["STRAWBERRY"]["aggregation_mode"] == "seasonal_only"


def test_auction_collection_scope_deduplicates_shared_api_queries():
    rows = load_auction_collection_scope()
    by_code = {row["collection_code"]: row for row in rows}

    assert len(rows) == 35
    assert "SESAME" not in by_code
    all_rows = load_auction_collection_scope(active_only=False)
    assert len(all_rows) == 36
    assert {row["collection_code"]: row for row in all_rows}["SESAME"][
        "is_active"
    ] is False
    assert by_code["PUMPKIN"]["target_item_codes"] == ("AEHOBAK", "ZUCCHINI")
    assert by_code["GREEN_ONION"]["target_item_codes"] == ("GREEN_ONION",)
    assert by_code["SCALLION"]["target_item_codes"] == ("SCALLION",)
    assert by_code["CABBAGE_YOUNG"]["target_item_codes"] == ("CABBAGE",)


def test_auction_variety_policy_covers_active_collections_and_splits_pumpkin():
    rows = load_auction_variety_policy()
    by_code = {row["collection_code"]: row for row in rows}

    assert len(rows) == 35
    assert "SESAME" not in by_code
    assert len(load_auction_variety_policy(active_only=False)) == 36
    assert by_code["SOYBEAN"]["included_small_class_codes"] == ("18",)
    assert by_code["CABBAGE_YOUNG"]["default_target_item_code"] == "CABBAGE"
    assert by_code["PUMPKIN"]["code_target_overrides"]["01"] == "AEHOBAK"
    assert by_code["PUMPKIN"]["code_target_overrides"]["02"] == "ZUCCHINI"


def write_items(path, rows):
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def test_item_source_mapping_returns_only_active_items(tmp_path):
    path = tmp_path / "items.csv"
    write_items(
        path,
        [
            {
                "item_code": "APPLE",
                "item_name": "사과",
                "is_active": "true",
                "price_item_cd": "411",
                "auction_lclsf_cd": "06",
                "auction_mclsf_cd": "01",
            },
            {
                "item_code": "POTATO",
                "item_name": "감자",
                "is_active": "false",
                "price_item_cd": "152",
                "auction_lclsf_cd": "11",
                "auction_mclsf_cd": "02",
            },
        ],
    )

    assert [row["item_code"] for row in load_item_source_mapping(path)] == ["APPLE"]
    assert len(load_item_source_mapping(path, active_only=False)) == 2


def test_item_source_mapping_rejects_duplicate_source_codes(tmp_path):
    path = tmp_path / "items.csv"
    rows = [
        {
            "item_code": code,
            "item_name": name,
            "is_active": "true",
            "price_item_cd": "411",
            "auction_lclsf_cd": large,
            "auction_mclsf_cd": middle,
        }
        for code, name, large, middle in (
            ("APPLE", "사과", "06", "01"),
            ("PEAR", "배", "07", "01"),
        )
    ]
    write_items(path, rows)

    with pytest.raises(RuntimeError, match="가격 API 품목코드가 중복"):
        load_item_source_mapping(path)


def test_auction_market_master_returns_only_active_rows(tmp_path):
    path = tmp_path / "markets.csv"
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=("market_code", "market_name", "is_active"),
        )
        writer.writeheader()
        writer.writerows(
            [
                {
                    "market_code": "110001",
                    "market_name": "서울가락",
                    "is_active": "true",
                },
                {
                    "market_code": "110008",
                    "market_name": "서울강서",
                    "is_active": "false",
                },
            ]
        )

    assert load_auction_market_master(path) == [
        {
            "market_code": "110001",
            "market_name": "서울가락",
            "is_active": True,
        }
    ]


def test_auction_market_master_rejects_duplicate_codes(tmp_path):
    path = tmp_path / "markets.csv"
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=("market_code", "market_name", "is_active"),
        )
        writer.writeheader()
        writer.writerows(
            [
                {
                    "market_code": "110001",
                    "market_name": "서울가락",
                    "is_active": "true",
                },
                {
                    "market_code": "110001",
                    "market_name": "중복시장",
                    "is_active": "true",
                },
            ]
        )

    with pytest.raises(RuntimeError, match="market_code가 중복"):
        load_auction_market_master(path)
