"""가격 Bronze와 운영 36종 기준표 사이의 매핑 공백을 점검한다."""

import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

from mvp_pipeline.common import clean, configure_utf8_stdio, write_json
from mvp_pipeline.reference_data import (
    DEFAULT_OPERATIONAL_ITEM_SCOPE,
    load_operational_item_scope,
)

DEFAULT_REFERENCE_ROOT = Path("data/mvp/reference/operational_price")


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input-root",
        type=Path,
        default=Path("data/mvp/bronze/prices"),
    )
    parser.add_argument(
        "--operational-item-config",
        type=Path,
        default=DEFAULT_OPERATIONAL_ITEM_SCOPE,
    )
    parser.add_argument(
        "--reference-root",
        type=Path,
        default=DEFAULT_REFERENCE_ROOT,
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/mvp/quality/price_reference_scope_audit.json"),
    )
    return parser.parse_args()


def read_csv(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def reference_index(rows, status):
    return {
        (
            clean(row.get("source")),
            clean(row.get("price_item_cd")),
            clean(row.get("price_variety_cd")),
        ): {
            "status": status,
            "item_code": clean(row.get("item_code")),
            "canonical_variety_code": clean(row.get("canonical_variety_code")),
            "mapping_mode": clean(row.get("mapping_mode")),
            "reason": clean(row.get("exclusion_reason")),
        }
        for row in rows
    }


def update_date_range(summary, value):
    value = clean(value)
    if not value:
        return
    summary["dates"].add(value)
    if not summary["first_date"] or value < summary["first_date"]:
        summary["first_date"] = value
    if not summary["last_date"] or value > summary["last_date"]:
        summary["last_date"] = value


def new_variety_summary():
    return {
        "row_count": 0,
        "valid_price_row_count": 0,
        "target_location_row_count": 0,
        "dates": set(),
        "first_date": "",
        "last_date": "",
        "item_names": set(),
        "variety_names": set(),
        "location_codes": set(),
        "location_names": set(),
    }


def new_market_summary():
    return {
        "row_count": 0,
        "dates": set(),
        "first_date": "",
        "last_date": "",
        "market_names": set(),
        "city_codes": set(),
        "city_names": set(),
        "item_codes": set(),
    }


def serialise_variety_summary(key, summary, candidates, current_reference):
    source, price_item_cd, price_variety_cd = key
    reference = current_reference.get(key)
    return {
        "source": source,
        "price_item_cd": price_item_cd,
        "source_item_names": sorted(summary["item_names"]),
        "price_variety_cd": price_variety_cd,
        "source_variety_names": sorted(summary["variety_names"]),
        "candidate_item_codes": sorted(candidates[price_item_cd]),
        "mapping_status": reference["status"] if reference else "UNREVIEWED",
        "mapped_item_code": reference["item_code"] if reference else "",
        "canonical_variety_code": (
            reference["canonical_variety_code"] if reference else ""
        ),
        "mapping_mode": reference["mapping_mode"] if reference else "",
        "exclusion_reason": reference["reason"] if reference else "",
        "row_count": summary["row_count"],
        "valid_price_row_count": summary["valid_price_row_count"],
        "target_location_row_count": summary["target_location_row_count"],
        "date_count": len(summary["dates"]),
        "first_date": summary["first_date"],
        "last_date": summary["last_date"],
        "location_codes": sorted(summary["location_codes"]),
        "location_names": sorted(summary["location_names"]),
    }


def audit(args):
    items = load_operational_item_scope(args.operational_item_config)
    candidates = defaultdict(set)
    for item in items:
        for price_item_cd in item["price_item_codes"]:
            candidates[price_item_cd].add(item["item_code"])

    mapping_rows = read_csv(args.reference_root / "price_variety_mapping.csv")
    exclusion_rows = read_csv(args.reference_root / "price_variety_exclusion.csv")
    current_reference = {
        **reference_index(mapping_rows, "INCLUDED"),
        **reference_index(exclusion_rows, "EXCLUDED"),
    }
    target_city_codes = {
        clean(row.get("city_code"))
        for row in read_csv(args.reference_root / "price_city_master.csv")
    }
    market_rows = read_csv(args.reference_root / "wholesale_market_mapping.csv")
    mapped_market_codes = {
        clean(row.get("price_market_cd")): clean(row.get("auction_market_cd"))
        for row in market_rows
    }
    market_exclusion_path = args.reference_root / "wholesale_market_exclusion.csv"
    excluded_market_codes = (
        {
            clean(row.get("price_market_cd")): clean(row.get("exclusion_reason"))
            for row in read_csv(market_exclusion_path)
        }
        if market_exclusion_path.exists()
        else {}
    )

    files = sorted(args.input_root.glob("year=*/month=*/prices.json"))
    if not files:
        files = sorted(args.input_root.glob("date=*/prices.json"))
    if not files:
        raise RuntimeError(f"가격 Bronze 파일이 없습니다: {args.input_root}")

    varieties = defaultdict(new_variety_summary)
    markets = defaultdict(new_market_summary)
    source_rows = Counter()
    scoped_rows = Counter()
    for index, path in enumerate(files, start=1):
        payload = json.loads(path.read_text(encoding="utf-8"))
        for source in ("retail", "wholesale"):
            for row in payload.get(f"{source}_rows", []):
                source_rows[source] += 1
                price_item_cd = clean(row.get("item_cd"))
                if price_item_cd not in candidates:
                    continue
                scoped_rows[source] += 1
                key = (source, price_item_cd, clean(row.get("vrty_cd")))
                summary = varieties[key]
                summary["row_count"] += 1
                summary["item_names"].add(clean(row.get("item_nm")))
                summary["variety_names"].add(clean(row.get("vrty_nm")))
                update_date_range(summary, row.get("exmn_ymd"))
                if row.get("exmn_dd_cnvs_prc") not in (None, ""):
                    summary["valid_price_row_count"] += 1

                if source == "retail":
                    location_code = clean(row.get("sgg_cd"))
                    location_name = clean(row.get("sgg_nm"))
                    target_location = location_code in target_city_codes
                else:
                    location_code = clean(row.get("mrkt_cd"))
                    location_name = clean(row.get("mrkt_nm"))
                    target_location = location_code in mapped_market_codes
                    market = markets[location_code]
                    market["row_count"] += 1
                    market["market_names"].add(location_name)
                    market["city_codes"].add(clean(row.get("sgg_cd")))
                    market["city_names"].add(clean(row.get("sgg_nm")))
                    market["item_codes"].add(price_item_cd)
                    update_date_range(market, row.get("exmn_ymd"))
                summary["location_codes"].add(location_code)
                summary["location_names"].add(location_name)
                if target_location:
                    summary["target_location_row_count"] += 1
        print(f"loaded {index}/{len(files)}: {path}")

    variety_rows = [
        serialise_variety_summary(key, summary, candidates, current_reference)
        for key, summary in sorted(varieties.items())
    ]
    market_summary = []
    for market_code, summary in sorted(markets.items()):
        market_summary.append(
            {
                "price_market_cd": market_code,
                "price_market_names": sorted(summary["market_names"]),
                "source_city_codes": sorted(summary["city_codes"]),
                "source_city_names": sorted(summary["city_names"]),
                "observed_price_item_codes": sorted(summary["item_codes"]),
                "mapping_status": (
                    "MAPPED"
                    if market_code in mapped_market_codes
                    else (
                        "EXCLUDED"
                        if market_code in excluded_market_codes
                        else "UNREVIEWED"
                    )
                ),
                "auction_market_cd": mapped_market_codes.get(market_code, ""),
                "exclusion_reason": excluded_market_codes.get(market_code, ""),
                "row_count": summary["row_count"],
                "date_count": len(summary["dates"]),
                "first_date": summary["first_date"],
                "last_date": summary["last_date"],
            }
        )

    unreviewed = [row for row in variety_rows if row["mapping_status"] == "UNREVIEWED"]
    pending_weight = [
        row
        for row in variety_rows
        if row["mapping_mode"] == "price_only_pending_weight"
    ]
    shared_unreviewed = [
        row for row in unreviewed if len(row["candidate_item_codes"]) > 1
    ]
    unreviewed_markets = [
        row for row in market_summary if row["mapping_status"] == "UNREVIEWED"
    ]
    report = {
        "status": (
            "REVIEW_REQUIRED"
            if unreviewed or unreviewed_markets
            else ("PASS_WITH_PENDING_WEIGHT" if pending_weight else "PASS")
        ),
        "input_file_count": len(files),
        "active_item_count": len(items),
        "active_price_item_code_count": len(candidates),
        "source_row_count": dict(source_rows),
        "scoped_row_count": dict(scoped_rows),
        "observed_variety_count": len(variety_rows),
        "unreviewed_variety_count": len(unreviewed),
        "pending_weight_variety_count": len(pending_weight),
        "shared_code_unreviewed_count": len(shared_unreviewed),
        "observed_wholesale_market_count": len(market_summary),
        "unmapped_wholesale_market_count": len(unreviewed_markets),
        "excluded_wholesale_market_count": len(excluded_market_codes),
        "varieties": variety_rows,
        "wholesale_markets": market_summary,
    }
    write_json(args.output, report)
    return report


def main():
    configure_utf8_stdio()
    args = parse_args()
    report = audit(args)
    print("status:", report["status"])
    print("input files:", report["input_file_count"])
    print("active items:", report["active_item_count"])
    print("observed varieties:", report["observed_variety_count"])
    print("unreviewed varieties:", report["unreviewed_variety_count"])
    print("pending weight varieties:", report["pending_weight_variety_count"])
    print("shared-code unreviewed varieties:", report["shared_code_unreviewed_count"])
    print("observed wholesale markets:", report["observed_wholesale_market_count"])
    print("unmapped wholesale markets:", report["unmapped_wholesale_market_count"])
    print("report:", args.output.resolve())


if __name__ == "__main__":
    main()
