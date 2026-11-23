"""하루·한 시장의 36종 경매 Bronze Smoke 수집 완전성을 검사한다."""

import argparse
import json
from pathlib import Path

from mvp_pipeline.common import configure_utf8_stdio, write_json
from mvp_pipeline.reference_data import (
    DEFAULT_AUCTION_COLLECTION_SCOPE,
    DEFAULT_OPERATIONAL_ITEM_SCOPE,
    load_auction_collection_scope,
    load_operational_item_scope,
)


def parse_args():
    parser = argparse.ArgumentParser(description="36종 경매 Bronze 하루 Smoke 검증")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--date", required=True)
    parser.add_argument("--market", required=True)
    parser.add_argument(
        "--operational-item-config",
        type=Path,
        default=DEFAULT_OPERATIONAL_ITEM_SCOPE,
    )
    parser.add_argument(
        "--collection-config",
        type=Path,
        default=DEFAULT_AUCTION_COLLECTION_SCOPE,
    )
    parser.add_argument("--report", type=Path)
    return parser.parse_args()


def validate_partition(path, expected_collection, expected_date, expected_market):
    payload = json.loads(path.read_text(encoding="utf-8"))
    metadata = payload.get("metadata") or {}
    rows = payload.get("rows")
    if not isinstance(rows, list):
        raise RuntimeError(f"rows가 배열이 아닙니다: {path}")
    expected = {
        "settlement_date": expected_date,
        "market_code": expected_market,
        "collection_code": expected_collection["collection_code"],
        "auction_lclsf_cd": expected_collection["auction_lclsf_cd"],
        "auction_mclsf_cd": expected_collection["auction_mclsf_cd"],
    }
    actual = {
        "settlement_date": str(metadata.get("settlement_date", "")),
        "market_code": str(metadata.get("market_code", "")),
        "collection_code": str(
            metadata.get("collection_code", metadata.get("item_code", ""))
        ),
        "auction_lclsf_cd": str(metadata.get("auction_lclsf_cd", "")),
        "auction_mclsf_cd": str(metadata.get("auction_mclsf_cd", "")),
    }
    if actual != expected:
        raise RuntimeError(
            f"Bronze 메타데이터가 요청 범위와 다릅니다: {path}, "
            f"expected={expected}, actual={actual}"
        )
    if int(metadata.get("total_count", -1)) != len(rows):
        raise RuntimeError(
            f"Bronze total_count와 rows 수가 다릅니다: {path}, "
            f"metadata={metadata.get('total_count')}, rows={len(rows)}"
        )
    return len(rows), tuple(metadata.get("target_item_codes") or ())


def validate_smoke(root, date, market, items, collections):
    partition_root = (
        Path(root)
        / f"year={date[:4]}"
        / f"month={date[5:7]}"
        / f"date={date}"
        / f"market={market}"
    )
    collection_index = {row["collection_code"]: row for row in collections}
    actual_files = {
        path.stem.removeprefix("item="): path
        for path in partition_root.glob("item=*.json")
    }
    missing = sorted(set(collection_index) - set(actual_files))
    unexpected = sorted(set(actual_files) - set(collection_index))
    if missing or unexpected:
        raise RuntimeError(
            f"경매 Smoke 파티션 파일 범위가 다릅니다: missing={missing}, "
            f"unexpected={unexpected}"
        )

    total_rows = 0
    empty_collections = []
    metadata_target_items = set()
    for collection_code, collection in collection_index.items():
        row_count, target_items = validate_partition(
            actual_files[collection_code], collection, date, market
        )
        total_rows += row_count
        if row_count == 0:
            empty_collections.append(collection_code)
        metadata_target_items.update(target_items)

    expected_items = {row["item_code"] for row in items}
    missing_target_items = sorted(expected_items - metadata_target_items)
    if missing_target_items:
        raise RuntimeError(
            f"Bronze 메타데이터에서 빠진 최종 운영 품목: {missing_target_items}"
        )
    return {
        "status": "PASS",
        "date": date,
        "market_code": market,
        "operational_item_count": len(items),
        "collection_count": len(collections),
        "saved_file_count": len(actual_files),
        "total_row_count": total_rows,
        "nonempty_collection_count": len(collections) - len(empty_collections),
        "empty_collection_count": len(empty_collections),
        "empty_collections": empty_collections,
        "covered_target_item_count": len(metadata_target_items),
    }


def main():
    configure_utf8_stdio()
    args = parse_args()
    items = load_operational_item_scope(args.operational_item_config)
    collections = load_auction_collection_scope(
        args.collection_config,
        item_scope_path=args.operational_item_config,
    )
    report = validate_smoke(
        args.input,
        args.date,
        args.market,
        items,
        collections,
    )
    if args.report:
        write_json(args.report, report)
    print("=" * 60)
    print("36종 경매 하루 Smoke 검증")
    print("date:", report["date"])
    print("market:", report["market_code"])
    print("operational items:", report["operational_item_count"])
    print("collection files:", report["saved_file_count"])
    print("total rows:", report["total_row_count"])
    print("nonempty collections:", report["nonempty_collection_count"])
    print("empty collections:", report["empty_collection_count"])
    print("covered target items:", report["covered_target_item_count"])
    print("PASS: 36종 수집범위의 하루·한 시장 Bronze를 확인했습니다.")


if __name__ == "__main__":
    main()
