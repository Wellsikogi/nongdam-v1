"""가격 Bronze 원본을 매핑된 행 단위 Silver CSV로 정규화한다."""

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

from mvp_pipeline.common import clean, configure_utf8_stdio, parse_number, write_json
from mvp_pipeline.contracts import (
    PRICE_VARIETY_MAPPING_VERSION,
    WHOLESALE_MARKET_MAPPING_VERSION,
)
from mvp_pipeline.price_reference import (
    DEFAULT_PRICE_CITY_MASTER,
    DEFAULT_PRICE_VARIETY_EXCLUSION,
    DEFAULT_PRICE_VARIETY_MAPPING,
    DEFAULT_WHOLESALE_MARKET_MAPPING,
    load_price_references,
)
from mvp_pipeline.reference_data import DEFAULT_ITEM_SOURCE_MAPPING

PRICE_SILVER_VERSION = "mvp_price_silver_v2"

SILVER_FIELDS = (
    "date",
    "price_type",
    "item_code",
    "item_name",
    "canonical_variety_code",
    "canonical_variety_name",
    "mapping_mode",
    "city_code",
    "city_name",
    "market_code",
    "market_name",
    "grade_code",
    "grade_name",
    "original_unit",
    "original_unit_size",
    "original_price_won",
    "price_won_per_kg",
    "source_item_code",
    "source_item_name",
    "source_variety_code",
    "source_variety_name",
    "gold_inclusion_status",
    "gold_exclusion_reason",
    "price_variety_mapping_version",
    "market_mapping_version",
    "quality_flag",
)


def parse_args():
    parser = argparse.ArgumentParser(description="가격 Bronze → Silver 변환")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--input", type=Path, help="collect_prices가 만든 JSON")
    source.add_argument(
        "--validation-samples-dir",
        type=Path,
        help="기존 API 검증 원본 디렉터리(sample_data)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/mvp/silver/price_observations.csv"),
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("data/mvp/quality/price_silver_validation.json"),
    )
    parser.add_argument("--item-config", type=Path, default=DEFAULT_ITEM_SOURCE_MAPPING)
    parser.add_argument("--city-master", type=Path, default=DEFAULT_PRICE_CITY_MASTER)
    parser.add_argument(
        "--variety-mapping", type=Path, default=DEFAULT_PRICE_VARIETY_MAPPING
    )
    parser.add_argument(
        "--variety-exclusion", type=Path, default=DEFAULT_PRICE_VARIETY_EXCLUSION
    )
    parser.add_argument(
        "--wholesale-market-mapping",
        type=Path,
        default=DEFAULT_WHOLESALE_MARKET_MAPPING,
    )
    return parser.parse_args()


def read_json(path):
    if not path.exists():
        raise RuntimeError(f"입력 파일이 없습니다: {path.resolve()}")
    return json.loads(path.read_text(encoding="utf-8"))


def load_rows(args):
    if args.input:
        payload = read_json(args.input)
        return {
            "retail": list(payload.get("retail_rows", [])),
            "wholesale": list(payload.get("wholesale_rows", [])),
        }

    sample_dir = args.validation_samples_dir
    retail = read_json(sample_dir / "retail_price_full_raw.json")
    wholesale = read_json(sample_dir / "wholesale_price_full_raw.json")
    strawberry = read_json(sample_dir / "strawberry_price_season_raw.json")
    return {
        "retail": list(retail.get("items", []))
        + list(strawberry.get("retail_rows", [])),
        "wholesale": list(wholesale.get("items", []))
        + list(strawberry.get("wholesale_rows", [])),
    }


def deduplicate_exact_rows(rows):
    """필드와 값이 완전히 같은 원본 행은 첫 행만 남긴다."""
    seen = set()
    deduplicated = []
    for row in rows:
        fingerprint = tuple(
            sorted((clean(key), clean(value)) for key, value in row.items())
        )
        if fingerprint in seen:
            continue
        seen.add(fingerprint)
        deduplicated.append(row)
    return deduplicated, len(rows) - len(deduplicated)


def resolve_price_variety(variety_key, variety_index, variety_exclusion_index):
    variety = variety_index.get(variety_key)
    if variety is not None:
        return variety, "INCLUDED", ""

    gold_exclusion = variety_exclusion_index.get(variety_key)
    if gold_exclusion is not None:
        return gold_exclusion, "EXCLUDED", gold_exclusion["exclusion_reason"]

    return None, "UNMAPPED", ""


def main():
    configure_utf8_stdio()
    args = parse_args()
    rows_by_source = load_rows(args)
    references = load_price_references(
        item_config=args.item_config,
        city_master=args.city_master,
        variety_mapping=args.variety_mapping,
        variety_exclusion=args.variety_exclusion,
        wholesale_market_mapping=args.wholesale_market_mapping,
    )
    item_index = references["items_by_price_code"]
    city_index = {row["city_code"]: row for row in references["cities"]}
    variety_index = {
        (row["source"], row["price_item_cd"], row["price_variety_cd"]): row
        for row in references["varieties"]
    }
    variety_exclusion_index = {
        (row["source"], row["price_item_cd"], row["price_variety_cd"]): row
        for row in references["exclusions"]
    }
    wholesale_market_index = {
        row["price_market_cd"]: row for row in references["markets"]
    }

    silver_rows = []
    excluded = Counter()
    unmapped = Counter()
    source_input_counts = {}
    exact_duplicate_counts = {}
    source_output_counts = Counter()

    for source, rows in rows_by_source.items():
        source_input_counts[source] = len(rows)
        deduplicated_rows, duplicate_count = deduplicate_exact_rows(rows)
        exact_duplicate_counts[source] = duplicate_count
        for row in deduplicated_rows:
            price_item_cd = clean(row.get("item_cd"))
            if price_item_cd not in item_index:
                excluded["non_mvp_item"] += 1
                continue
            if clean(row.get("grd_nm")) != "상품":
                excluded["non_product_grade"] += 1
                continue

            variety_key = (source, price_item_cd, clean(row.get("vrty_cd")))
            variety, gold_status, gold_exclusion_reason = resolve_price_variety(
                variety_key,
                variety_index,
                variety_exclusion_index,
            )
            if variety is None:
                unmapped[(source, price_item_cd, clean(row.get("vrty_cd")))] += 1
                continue

            if source == "retail":
                city_code = clean(row.get("sgg_cd"))
                city = city_index.get(city_code)
                if city is None:
                    excluded["retail_non_target_city"] += 1
                    continue
                market_version = "source_market_only"
            else:
                market = wholesale_market_index.get(clean(row.get("mrkt_cd")))
                if market is None:
                    excluded["wholesale_non_target_market"] += 1
                    continue
                city_code = market["city_code"]
                city = city_index[city_code]
                market_version = WHOLESALE_MARKET_MAPPING_VERSION

            kg_price = parse_number(row.get("exmn_dd_cnvs_prc"))
            quality_flag = "OK" if kg_price is not None else "MISSING_KG_PRICE"
            item = item_index[price_item_cd]
            silver_rows.append(
                {
                    "date": clean(row.get("exmn_ymd")),
                    "price_type": source,
                    "item_code": item["item_code"],
                    "item_name": item["item_name"],
                    "canonical_variety_code": variety["canonical_variety_code"],
                    "canonical_variety_name": variety["canonical_variety_name"],
                    "mapping_mode": variety["mapping_mode"],
                    "city_code": city_code,
                    "city_name": city["city_name"],
                    "market_code": clean(row.get("mrkt_cd")),
                    "market_name": clean(row.get("mrkt_nm")),
                    "grade_code": clean(row.get("grd_cd")),
                    "grade_name": clean(row.get("grd_nm")),
                    "original_unit": clean(row.get("unit")),
                    "original_unit_size": clean(row.get("unit_sz")),
                    "original_price_won": parse_number(row.get("exmn_dd_prc")),
                    "price_won_per_kg": kg_price,
                    "source_item_code": price_item_cd,
                    "source_item_name": clean(row.get("item_nm")),
                    "source_variety_code": clean(row.get("vrty_cd")),
                    "source_variety_name": clean(row.get("vrty_nm")),
                    "gold_inclusion_status": gold_status,
                    "gold_exclusion_reason": gold_exclusion_reason,
                    "price_variety_mapping_version": PRICE_VARIETY_MAPPING_VERSION,
                    "market_mapping_version": market_version,
                    "quality_flag": quality_flag,
                }
            )
            source_output_counts[source] += 1
            if gold_status == "EXCLUDED":
                excluded["gold_excluded_variety_preserved_in_silver"] += 1

    if unmapped:
        details = [
            {"key": list(key), "rows": count} for key, count in sorted(unmapped.items())
        ]
        raise RuntimeError(
            "검토되지 않은 가격 품종 또는 시장 매핑이 있습니다: "
            + json.dumps(details, ensure_ascii=False)
        )

    silver_rows.sort(
        key=lambda row: (
            row["date"],
            row["price_type"],
            row["item_code"],
            row["city_code"],
            row["canonical_variety_code"],
            row["market_code"],
        )
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=SILVER_FIELDS)
        writer.writeheader()
        writer.writerows(silver_rows)

    quality_counts = Counter(row["quality_flag"] for row in silver_rows)
    gold_status_counts = Counter(row["gold_inclusion_status"] for row in silver_rows)
    report = {
        "status": "PASS",
        "price_silver_version": PRICE_SILVER_VERSION,
        "price_variety_mapping_version": PRICE_VARIETY_MAPPING_VERSION,
        "wholesale_market_mapping_version": WHOLESALE_MARKET_MAPPING_VERSION,
        "input_rows": source_input_counts,
        "created_silver_rows": dict(source_output_counts),
        "excluded_rows": dict(excluded),
        "exact_duplicate_rows_removed": exact_duplicate_counts,
        "quality_flags": dict(quality_counts),
        "gold_inclusion_status": dict(gold_status_counts),
        "unmapped_rows": [],
        "output": str(args.output),
    }
    write_json(args.report, report)
    print("PASS: 가격 원본을 품목·품종·도시·시장 행 단위로 정규화했습니다.")
    print("input rows:", source_input_counts)
    print("created Silver rows:", dict(source_output_counts))
    print("excluded rows:", dict(excluded))
    print("exact duplicate rows removed:", exact_duplicate_counts)
    print("quality flags:", dict(quality_counts))
    print("Gold inclusion status:", dict(gold_status_counts))
    print("Silver output:", args.output.resolve())
    print("validation report:", args.report.resolve())


if __name__ == "__main__":
    main()
