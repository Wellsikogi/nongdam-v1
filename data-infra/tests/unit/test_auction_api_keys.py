from datetime import date

import pytest

from mvp_pipeline.auction_api_keys import (
    auction_key_slot,
    load_auction_service_keys,
    select_auction_service_key,
)
from mvp_pipeline.collect_auction_month import create_session


def test_loads_list_and_numbered_keys_without_duplicates():
    keys = load_auction_service_keys(
        {
            "AUCTION_PUBLIC_DATA_KEYS": "key-a,key-b",
            "AUCTION_PUBLIC_DATA_KEY_1": "key-b",
            "AUCTION_PUBLIC_DATA_KEY_2": "key-c",
            "PUBLIC_DATA_KEY": "fallback",
        }
    )

    assert keys == ["key-a", "key-b", "key-c"]


def test_falls_back_to_existing_public_data_key():
    assert load_auction_service_keys({"PUBLIC_DATA_KEY": "legacy-key"}) == [
        "legacy-key"
    ]


def test_consecutive_trading_days_use_different_slots_across_sunday():
    trading_days = [
        date(2026, 8, 1),
        date(2026, 8, 3),
        date(2026, 8, 4),
        date(2026, 8, 5),
        date(2026, 8, 6),
        date(2026, 8, 7),
    ]

    assert len({auction_key_slot(day, 6) for day in trading_days}) == 6


def test_selection_returns_expected_slot():
    key, slot = select_auction_service_key("2026-08-03", ["a", "b", "c"])

    assert key in {"a", "b", "c"}
    assert slot == auction_key_slot("2026-08-03", 3)


def test_selection_rejects_empty_key_list():
    with pytest.raises(RuntimeError, match="경매 API 키"):
        select_auction_service_key("2026-08-03", [])


def test_http_429_is_not_retried_with_the_same_key():
    session = create_session()
    retry = session.get_adapter("https://").max_retries

    assert 429 not in retry.status_forcelist
    assert 500 in retry.status_forcelist
