"""저장된 가격·표준코드 원본으로 MVP 가격 매핑 범위를 검증한다."""

import json
import sys
from collections import Counter
from pathlib import Path

from mvp_pipeline.price_reference import load_price_references


def configure_utf8_stdio():
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name)
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="strict")


def load_json(path):
    if not path.exists():
        raise RuntimeError(f"검증 원본이 없습니다: {path.resolve()}")
    return json.loads(path.read_text(encoding="utf-8"))


def load_price_rows(sample_dir):
    retail_payload = load_json(sample_dir / "retail_price_full_raw.json")
    wholesale_payload = load_json(sample_dir / "wholesale_price_full_raw.json")
    strawberry_payload = load_json(sample_dir / "strawberry_price_season_raw.json")
    return {
        "retail": list(retail_payload.get("items", []))
        + list(strawberry_payload.get("retail_rows", [])),
        "wholesale": list(wholesale_payload.get("items", []))
        + list(strawberry_payload.get("wholesale_rows", [])),
    }


def clean(value):
    if value is None:
        return ""
    return str(value).strip()


def main():
    configure_utf8_stdio()
    sample_dir = Path("sample_data")
    output_path = Path("data/mvp/quality/price_mapping_validation.json")
    output_path.parent.mkdir(parents=True, exist_ok=True)

    references = load_price_references()
    item_codes = {row["price_item_cd"] for row in references["items"]}
    mapping_index = {
        (
            row["source"],
            row["price_item_cd"],
            row["price_variety_cd"],
        ): row
        for row in references["varieties"] + references["exclusions"]
    }
    market_mapping_index = {
        row["price_market_cd"]: row for row in references["markets"]
    }

    standard_payload = load_json(sample_dir / "standard_codes_full_raw.json")
    goods_codes = {
        (
            clean(row.get("gds_lclsf_cd")),
            clean(row.get("gds_mclsf_cd")),
            clean(row.get("gds_sclsf_cd")),
        )
        for row in standard_payload.get("goods", [])
    }
    auction_market_codes = {
        clean(row.get("whsl_mrkt_cd"))
        for row in standard_payload.get("wholesaleMarkets", [])
    }

    source_reports = {}
    failures = []
    warnings = []

    for source, rows in load_price_rows(sample_dir).items():
        target_rows = [
            row
            for row in rows
            if clean(row.get("item_cd")) in item_codes
            and clean(row.get("grd_nm")) == "상품"
        ]
        mapping_counts = Counter()
        observed_pairs = Counter()
        unmapped_pairs = Counter()
        item_level_pairs = Counter()

        for row in target_rows:
            item_cd = clean(row.get("item_cd"))
            variety_cd = clean(row.get("vrty_cd"))
            variety_name = clean(row.get("vrty_nm"))
            key = (source, item_cd, variety_cd)
            observed_pairs[(item_cd, variety_cd, variety_name)] += 1
            mapping = mapping_index.get(key)

            if mapping is None:
                unmapped_pairs[(item_cd, variety_cd, variety_name)] += 1
                continue

            mapping_counts[mapping["mapping_mode"]] += 1
            if mapping["mapping_mode"] == "item_level":
                item_level_pairs[(item_cd, variety_cd, variety_name)] += 1
            elif mapping["mapping_mode"] == "exact_variety":
                auction_key = (
                    mapping["auction_lclsf_cd"],
                    mapping["auction_mclsf_cd"],
                    mapping["auction_sclsf_cd"],
                )
                if auction_key not in goods_codes:
                    failures.append(
                        {
                            "type": "missing_standard_variety",
                            "source": source,
                            "price_pair": [item_cd, variety_cd],
                            "auction_codes": list(auction_key),
                        }
                    )

        if unmapped_pairs:
            failures.append(
                {
                    "type": "unmapped_price_variety",
                    "source": source,
                    "pairs": [
                        {
                            "item_cd": key[0],
                            "variety_cd": key[1],
                            "variety_name": key[2],
                            "rows": count,
                        }
                        for key, count in sorted(unmapped_pairs.items())
                    ],
                }
            )

        if item_level_pairs:
            warnings.append(
                {
                    "type": "item_level_price_without_variety_weight",
                    "source": source,
                    "pairs": [
                        {
                            "item_cd": key[0],
                            "variety_cd": key[1],
                            "variety_name": key[2],
                            "rows": count,
                        }
                        for key, count in sorted(item_level_pairs.items())
                    ],
                    "message": (
                        "가격 API가 품종을 나누지 않은 품목가격입니다. "
                        "품종 가중치를 적용하지 않고 item-level 가격으로 "
                        "사용할지 최종 확인이 필요합니다."
                    ),
                }
            )

        mapped_rows = sum(mapping_counts.values())
        source_reports[source] = {
            "target_product_grade_rows": len(target_rows),
            "mapped_rows": mapped_rows,
            "unmapped_rows": sum(unmapped_pairs.values()),
            "mapping_coverage": (
                mapped_rows / len(target_rows) if target_rows else None
            ),
            "mapping_mode_rows": dict(mapping_counts),
            "observed_pairs": [
                {
                    "item_cd": key[0],
                    "variety_cd": key[1],
                    "variety_name": key[2],
                    "rows": count,
                }
                for key, count in sorted(observed_pairs.items())
            ],
        }

    wholesale_rows = [
        row
        for row in load_price_rows(sample_dir)["wholesale"]
        if clean(row.get("item_cd")) in item_codes
        and clean(row.get("grd_nm")) == "상품"
    ]
    observed_markets = Counter(
        (
            clean(row.get("mrkt_cd")),
            clean(row.get("mrkt_nm")),
            clean(row.get("sgg_cd")),
            clean(row.get("sgg_nm")),
        )
        for row in wholesale_rows
    )
    unmapped_markets = []
    invalid_auction_market_mappings = []

    for market_key, count in sorted(observed_markets.items()):
        price_market_cd = market_key[0]
        mapping = market_mapping_index.get(price_market_cd)
        if mapping is None:
            unmapped_markets.append(
                {
                    "price_market_cd": market_key[0],
                    "price_market_name": market_key[1],
                    "city_code": market_key[2],
                    "city_name": market_key[3],
                    "rows": count,
                }
            )
        elif mapping["auction_market_cd"] not in auction_market_codes:
            invalid_auction_market_mappings.append(mapping)

    if unmapped_markets:
        failures.append(
            {
                "type": "unmapped_wholesale_market",
                "markets": unmapped_markets,
            }
        )
    if invalid_auction_market_mappings:
        failures.append(
            {
                "type": "missing_standard_auction_market",
                "mappings": invalid_auction_market_mappings,
            }
        )

    market_mapped_rows = sum(
        count
        for market_key, count in observed_markets.items()
        if market_key[0] in market_mapping_index
    )
    report = {
        "validation_scope": ("cached recent price raw plus seasonal strawberry raw"),
        "source_reports": source_reports,
        "wholesale_market_report": {
            "observed_market_count": len(observed_markets),
            "observed_rows": sum(observed_markets.values()),
            "mapped_rows": market_mapped_rows,
            "mapping_coverage": (
                market_mapped_rows / sum(observed_markets.values())
                if observed_markets
                else None
            ),
            "observed_markets": [
                {
                    "price_market_cd": key[0],
                    "price_market_name": key[1],
                    "city_code": key[2],
                    "city_name": key[3],
                    "rows": count,
                    "auction_market_cd": (
                        market_mapping_index.get(key[0], {}).get("auction_market_cd")
                    ),
                }
                for key, count in sorted(observed_markets.items())
            ],
        },
        "warnings": warnings,
        "failures": failures,
    }
    output_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print("검증 목적: 가격 품종·중도매시장 교차매핑 확인")
    for source, source_report in source_reports.items():
        print()
        print("source:", source)
        print(
            "target product-grade rows:",
            source_report["target_product_grade_rows"],
        )
        print("mapped rows:", source_report["mapped_rows"])
        print("unmapped rows:", source_report["unmapped_rows"])
        print(
            "mapping coverage:",
            f"{source_report['mapping_coverage']:.3%}",
        )
        print("observed pairs:", source_report["observed_pairs"])

    market_report = report["wholesale_market_report"]
    print()
    print("wholesale observed markets:", market_report["observed_market_count"])
    print("wholesale market mapped rows:", market_report["mapped_rows"])
    print(
        "wholesale market mapping coverage:",
        f"{market_report['mapping_coverage']:.3%}",
    )
    print("warnings:", warnings)
    print("failures:", failures)
    print("validation report:", output_path.resolve())

    if failures:
        raise RuntimeError("가격 품종 또는 중도매시장 매핑 실패가 있습니다.")

    print("PASS: 현재 검증 표본의 가격 품종과 중도매시장을 매핑했습니다.")


if __name__ == "__main__":
    main()
