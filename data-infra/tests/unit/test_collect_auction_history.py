import csv
import json
from datetime import date
from types import SimpleNamespace

import pytest
import requests

from mvp_pipeline.collect_auction_history import (
    AuctionApiError,
    iter_month_ranges,
    load_markets,
    parse_iso_date,
    select_items,
    transient_error_category,
    validate_rows,
)


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (AuctionApiError(429), "RATE_LIMIT"),
        (AuctionApiError(503), "NETWORK_OR_5XX"),
        (requests.ConnectionError("timeout"), "NETWORK_OR_5XX"),
        (AuctionApiError(403), None),
    ],
)
def test_transient_error_category(error, expected):
    assert transient_error_category(error) == expected


def test_parse_iso_date():
    result = parse_iso_date("2026-08-25")

    assert result == date(2026, 8, 25)


def test_parse_iso_date_rejects_wrong_format():
    with pytest.raises(ValueError):
        parse_iso_date("20260825")


def test_iter_month_ranges_splits_period_by_month():
    result = list(
        iter_month_ranges(
            date(2026, 1, 20),
            date(2026, 3, 5),
        )
    )

    assert result == [
        (
            date(2026, 1, 20),
            date(2026, 1, 31),
        ),
        (
            date(2026, 2, 1),
            date(2026, 2, 28),
        ),
        (
            date(2026, 3, 1),
            date(2026, 3, 5),
        ),
    ]


def test_select_items_returns_all_configured_active_items():
    args = SimpleNamespace(
        items=None,
    )

    configured_items = [
        {"collection_code": "CABBAGE"},
        {"collection_code": "ONION"},
        {"collection_code": "APPLE"},
        {"collection_code": "STRAWBERRY"},
    ]

    result = select_items(args, configured_items)

    assert set(result) == {
        "CABBAGE",
        "ONION",
        "APPLE",
        "STRAWBERRY",
    }


def test_select_items_rejects_unknown_item():
    args = SimpleNamespace(
        items=["RICE"],
    )

    with pytest.raises(
        ValueError,
        match="활성 경매 수집 기준에 없는 분류코드",
    ):
        select_items(args, [{"collection_code": "CABBAGE"}])


def test_load_markets_reads_33_markets(tmp_path):
    market_rows = [
        {
            "whsl_mrkt_cd": f"{index:06d}",
            "whsl_mrkt_nm": f"테스트시장{index}",
        }
        for index in range(1, 34)
    ]

    source_path = tmp_path / "standard_codes.json"

    source_path.write_text(
        json.dumps(
            {"wholesaleMarkets": (market_rows)},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result = load_markets(source_path)

    assert len(result) == 33
    assert result["000001"] == {
        "market_code": "000001",
        "market_name": "테스트시장1",
    }


def test_load_markets_reads_versioned_csv(tmp_path):
    source_path = tmp_path / "auction_market_master.csv"
    with source_path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=("market_code", "market_name", "is_active"),
        )
        writer.writeheader()
        for index in range(1, 34):
            writer.writerow(
                {
                    "market_code": f"{index:06d}",
                    "market_name": f"테스트시장{index}",
                    "is_active": "true",
                }
            )

    result = load_markets(source_path)

    assert len(result) == 33
    assert result["000001"]["market_name"] == "테스트시장1"


def test_load_markets_rejects_wrong_market_count(
    tmp_path,
):
    source_path = tmp_path / "standard_codes.json"

    source_path.write_text(
        json.dumps(
            {
                "wholesaleMarkets": [
                    {
                        "whsl_mrkt_cd": "110001",
                        "whsl_mrkt_nm": "서울가락",
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    with pytest.raises(
        RuntimeError,
        match="33개가 아닙니다",
    ):
        load_markets(source_path)


def test_validate_rows_accepts_matching_row():
    item = {
        "auction_lclsf_cd": "10",
        "auction_mclsf_cd": "01",
    }

    rows = [
        {
            "trd_clcln_ymd": "2026-08-25",
            "whsl_mrkt_cd": "110001",
            "gds_lclsf_cd": "10",
            "gds_mclsf_cd": "01",
        }
    ]

    validate_rows(
        rows=rows,
        request_start=date(2026, 8, 24),
        request_end=date(2026, 8, 25),
        market_code="110001",
        item=item,
    )


def test_validate_rows_rejects_wrong_market():
    item = {
        "auction_lclsf_cd": "10",
        "auction_mclsf_cd": "01",
    }

    rows = [
        {
            "trd_clcln_ymd": "2026-08-25",
            "whsl_mrkt_cd": "210001",
            "gds_lclsf_cd": "10",
            "gds_mclsf_cd": "01",
        }
    ]

    with pytest.raises(
        RuntimeError,
        match="요청 범위와 다른 경매 행",
    ):
        validate_rows(
            rows=rows,
            request_start=date(
                2026,
                8,
                24,
            ),
            request_end=date(
                2026,
                8,
                25,
            ),
            market_code="110001",
            item=item,
        )
