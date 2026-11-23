import json

from mvp_pipeline.validate_auction_operational_smoke import validate_smoke


def test_smoke_validator_accepts_empty_collection_but_requires_all_files(tmp_path):
    items = [
        {"item_code": "AEHOBAK"},
        {"item_code": "ZUCCHINI"},
    ]
    collections = [
        {
            "collection_code": "PUMPKIN",
            "auction_lclsf_cd": "09",
            "auction_mclsf_cd": "02",
        }
    ]
    date = "2026-09-04"
    market = "110001"
    partition = (
        tmp_path / "year=2026" / "month=09" / f"date={date}" / f"market={market}"
    )
    partition.mkdir(parents=True)
    payload = {
        "metadata": {
            "settlement_date": date,
            "market_code": market,
            "collection_code": "PUMPKIN",
            "target_item_codes": ["AEHOBAK", "ZUCCHINI"],
            "auction_lclsf_cd": "09",
            "auction_mclsf_cd": "02",
            "total_count": 0,
        },
        "rows": [],
    }
    (partition / "item=PUMPKIN.json").write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8"
    )

    report = validate_smoke(tmp_path, date, market, items, collections)

    assert report["status"] == "PASS"
    assert report["operational_item_count"] == 2
    assert report["collection_count"] == 1
    assert report["empty_collection_count"] == 1
    assert report["covered_target_item_count"] == 2
