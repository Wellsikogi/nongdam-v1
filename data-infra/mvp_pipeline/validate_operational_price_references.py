"""활성 운영 품목의 가격 품종·시장 기준표와 경매 교차코드를 검증한다."""

import argparse
from collections import Counter
from pathlib import Path

from mvp_pipeline.common import clean, configure_utf8_stdio, write_json
from mvp_pipeline.reference_data import (
    DEFAULT_AUCTION_MARKET_MASTER,
    DEFAULT_OPERATIONAL_ITEM_SCOPE,
    load_auction_market_master,
    load_operational_item_scope,
)

DEFAULT_REFERENCE_ROOT = Path("data/mvp/reference/operational_price")
DEFAULT_AUCTION_VARIETIES = Path("data/mvp/reference/auction_variety_eligibility.csv")
DEFAULT_REPORT = Path("data/mvp/quality/operational_price_reference_validation.json")
MAPPING_MODES = {
    "item_level",
    "representative_variety",
    "exact_variety",
    "grouped_exact_variety",
    "price_only_pending_weight",
}


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--operational-items",
        type=Path,
        default=DEFAULT_OPERATIONAL_ITEM_SCOPE,
    )
    parser.add_argument("--reference-root", type=Path, default=DEFAULT_REFERENCE_ROOT)
    parser.add_argument(
        "--auction-varieties", type=Path, default=DEFAULT_AUCTION_VARIETIES
    )
    parser.add_argument(
        "--auction-markets", type=Path, default=DEFAULT_AUCTION_MARKET_MASTER
    )
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    return parser.parse_args()


def read_csv(path):
    import csv

    path = Path(path)
    if not path.exists():
        raise RuntimeError(f"운영 가격 기준표가 없습니다: {path.resolve()}")
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def require_unique(rows, fields, label, errors):
    keys = [tuple(clean(row.get(field)) for field in fields) for row in rows]
    duplicates = sorted(key for key, count in Counter(keys).items() if count > 1)
    if duplicates:
        errors.append(f"{label} 업무키 중복: {duplicates[:10]}")


def split_codes(value):
    return [code.strip() for code in clean(value).split(";") if code.strip()]


def validate(args):
    items = load_operational_item_scope(args.operational_items)
    item_index = {row["item_code"]: row for row in items}
    mappings = read_csv(args.reference_root / "price_variety_mapping.csv")
    exclusions = read_csv(args.reference_root / "price_variety_exclusion.csv")
    cities = read_csv(args.reference_root / "price_city_master.csv")
    markets = read_csv(args.reference_root / "wholesale_market_mapping.csv")
    market_exclusions = read_csv(args.reference_root / "wholesale_market_exclusion.csv")
    auction_varieties = read_csv(args.auction_varieties)
    auction_markets = load_auction_market_master(args.auction_markets)

    errors = []
    reference_key = ("source", "price_item_cd", "price_variety_cd")
    require_unique(mappings, reference_key, "가격 품종 사용", errors)
    require_unique(exclusions, reference_key, "가격 품종 제외", errors)
    require_unique(markets, ("price_market_cd",), "도매시장 사용", errors)
    require_unique(market_exclusions, ("price_market_cd",), "도매시장 제외", errors)

    mapping_keys = {
        tuple(clean(row.get(field)) for field in reference_key) for row in mappings
    }
    exclusion_keys = {
        tuple(clean(row.get(field)) for field in reference_key) for row in exclusions
    }
    overlap = sorted(mapping_keys & exclusion_keys)
    if overlap:
        errors.append(f"가격 품종 사용·제외 중복: {overlap[:10]}")

    eligible_auction = {
        (
            clean(row.get("item_code")),
            clean(row.get("large_class_code")),
            clean(row.get("middle_class_code")),
            clean(row.get("small_class_code")),
        )
        for row in auction_varieties
        if clean(row.get("is_eligible")).lower() == "true"
    }
    pending_rows = []
    modes = Counter()
    covered_sources = set()
    for row in mappings + exclusions:
        source = clean(row.get("source"))
        item_code = clean(row.get("item_code"))
        price_item_code = clean(row.get("price_item_cd"))
        if source not in {"retail", "wholesale"}:
            errors.append(f"지원하지 않는 source: {source}")
        item = item_index.get(item_code)
        if item is None:
            errors.append(f"운영 품목에 없는 가격 item_code: {item_code}")
            continue
        if price_item_code not in item["price_item_codes"]:
            errors.append(f"운영 품목과 가격코드 불일치: {item_code}/{price_item_code}")
        covered_sources.add((item_code, source))

    for row in mappings:
        mode = clean(row.get("mapping_mode"))
        modes[mode] += 1
        if mode not in MAPPING_MODES:
            errors.append(f"지원하지 않는 mapping_mode: {mode}")
            continue
        if mode == "price_only_pending_weight":
            pending_rows.append(
                {
                    "source": clean(row.get("source")),
                    "item_code": clean(row.get("item_code")),
                    "price_variety_cd": clean(row.get("price_variety_cd")),
                    "canonical_variety_code": clean(row.get("canonical_variety_code")),
                }
            )
            continue
        if mode not in {"exact_variety", "grouped_exact_variety"}:
            continue
        small_codes = split_codes(row.get("auction_sclsf_cd"))
        if mode == "exact_variety" and len(small_codes) != 1:
            errors.append(
                "exact_variety 경매 소분류는 하나여야 합니다: "
                f"{row.get('item_code')}/{row.get('canonical_variety_code')}"
            )
        if mode == "grouped_exact_variety" and len(small_codes) < 2:
            errors.append(
                "grouped_exact_variety 경매 소분류는 둘 이상이어야 합니다: "
                f"{row.get('item_code')}/{row.get('canonical_variety_code')}"
            )
        for small_code in small_codes:
            auction_key = (
                clean(row.get("item_code")),
                clean(row.get("auction_lclsf_cd")),
                clean(row.get("auction_mclsf_cd")),
                small_code,
            )
            if auction_key not in eligible_auction:
                errors.append(f"적격 경매 품종에 없는 교차코드: {auction_key}")

    expected_sources = {
        (item_code, source)
        for item_code in item_index
        for source in ("retail", "wholesale")
    }
    missing_sources = sorted(expected_sources - covered_sources)
    if missing_sources:
        errors.append(f"가격 source 기준이 없는 운영 품목: {missing_sources}")

    market_codes = {clean(row.get("price_market_cd")) for row in markets}
    excluded_market_codes = {
        clean(row.get("price_market_cd")) for row in market_exclusions
    }
    market_overlap = sorted(market_codes & excluded_market_codes)
    if market_overlap:
        errors.append(f"도매시장 사용·제외 중복: {market_overlap}")
    city_index = {
        clean(row.get("city_code")): clean(row.get("city_name")) for row in cities
    }
    auction_market_codes = {row["market_code"] for row in auction_markets}
    for row in markets:
        if clean(row.get("auction_market_cd")) not in auction_market_codes:
            errors.append(f"경매시장 기준에 없는 코드: {row.get('auction_market_cd')}")
        if city_index.get(clean(row.get("city_code"))) != clean(row.get("city_name")):
            errors.append(f"가격 도시 기준 불일치: {row.get('price_market_cd')}")
    for row in market_exclusions:
        if not clean(row.get("exclusion_reason")):
            errors.append(f"도매시장 제외 사유 누락: {row.get('price_market_cd')}")

    report = {
        "status": "PASS" if not errors else "FAIL",
        "active_item_count": len(items),
        "covered_item_source_count": len(covered_sources),
        "mapping_row_count": len(mappings),
        "exclusion_row_count": len(exclusions),
        "mapping_mode_count": dict(sorted(modes.items())),
        "pending_weight_crosswalk_count": len(pending_rows),
        "pending_weight_crosswalks": pending_rows,
        "mapped_wholesale_market_count": len(markets),
        "excluded_wholesale_market_count": len(market_exclusions),
        "errors": errors,
    }
    write_json(args.report, report)
    return report


def main():
    configure_utf8_stdio()
    args = parse_args()
    report = validate(args)
    print("운영 가격 기준표 검증 결과")
    print("status:", report["status"])
    print("active items:", report["active_item_count"])
    print("covered item-source pairs:", report["covered_item_source_count"])
    print("included varieties:", report["mapping_row_count"])
    print("excluded varieties:", report["exclusion_row_count"])
    print("mapping modes:", report["mapping_mode_count"])
    print("pending weight crosswalks:", report["pending_weight_crosswalk_count"])
    print("mapped wholesale markets:", report["mapped_wholesale_market_count"])
    print("excluded wholesale markets:", report["excluded_wholesale_market_count"])
    print("report:", args.report.resolve())
    if report["errors"]:
        raise RuntimeError(f"운영 가격 기준표 검증 실패: {report['errors'][:10]}")
    print("PASS: 활성 운영 품목의 가격 품종·시장 기준표를 확인했습니다.")


if __name__ == "__main__":
    main()
