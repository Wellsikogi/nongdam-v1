"""가격 36개월 Bronze를 수정하지 않고 계약 매핑·중복·결측을 사전검사한다."""

import argparse
import json
from collections import Counter
from pathlib import Path

from mvp_pipeline.common import clean, configure_utf8_stdio, parse_number, write_json
from mvp_pipeline.contracts import (
    PRICE_VARIETY_MAPPING_VERSION,
)
from mvp_pipeline.price_reference import (
    DEFAULT_PRICE_CITY_MASTER,
    DEFAULT_PRICE_VARIETY_EXCLUSION,
    DEFAULT_PRICE_VARIETY_MAPPING,
    DEFAULT_WHOLESALE_MARKET_MAPPING,
    load_price_references,
)
from mvp_pipeline.reference_data import DEFAULT_ITEM_SOURCE_MAPPING

DEFAULT_INPUT_ROOT = Path("data/mvp/bronze/prices")
DEFAULT_REPORT = Path("data/mvp/quality/price_history_contract_validation.json")
BUSINESS_KEY_FIELDS = (
    "exmn_ymd",
    "item_cd",
    "vrty_cd",
    "grd_cd",
    "sgg_cd",
    "mrkt_cd",
    "unit",
    "unit_sz",
    "se_cd",
)


def parse_args():
    parser = argparse.ArgumentParser(description="가격 전체 Bronze 계약 사전검사")
    parser.add_argument("--input-root", type=Path, default=DEFAULT_INPUT_ROOT)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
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


def load_payload(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(f"가격 Bronze JSON을 읽을 수 없습니다: {path}") from error


def row_fingerprint(row):
    return tuple(sorted((clean(key), clean(value)) for key, value in row.items()))


def business_key(row):
    return tuple(clean(row.get(field)) for field in BUSINESS_KEY_FIELDS)


def validate_source_rows(
    source,
    rows,
    expected_start,
    expected_end,
    item_codes,
    city_codes,
    variety_index,
    variety_exclusion_index,
    wholesale_market_index,
):
    counters = Counter()
    unmapped_varieties = Counter()
    unmapped_markets = Counter()
    exact_fingerprints = Counter()
    business_values = {}
    invalid_date_samples = []
    conflicting_key_samples = []

    for row in rows:
        counters["input_rows"] += 1
        observed_date = clean(row.get("exmn_ymd"))
        if not expected_start <= observed_date <= expected_end:
            counters["out_of_range_date_rows"] += 1
            if len(invalid_date_samples) < 20:
                invalid_date_samples.append(observed_date)

        fingerprint = row_fingerprint(row)
        exact_fingerprints[fingerprint] += 1

        key = business_key(row)
        value = (
            clean(row.get("exmn_dd_prc")),
            clean(row.get("exmn_dd_cnvs_prc")),
        )
        previous_values = business_values.setdefault(key, set())
        previous_values.add(value)

        item_cd = clean(row.get("item_cd"))
        if item_cd not in item_codes:
            continue
        counters["mvp_item_rows"] += 1
        if clean(row.get("grd_nm")) != "상품":
            counters["non_product_grade_rows"] += 1
            continue
        counters["target_product_grade_rows"] += 1

        variety_cd = clean(row.get("vrty_cd"))
        variety_key = (source, item_cd, variety_cd)
        gold_excluded = variety_key in variety_exclusion_index
        if variety_key not in variety_index and not gold_excluded:
            unmapped_varieties[(item_cd, variety_cd, clean(row.get("vrty_nm")))] += 1
            continue

        if source == "retail":
            if clean(row.get("sgg_cd")) not in city_codes:
                counters["retail_non_contract_city_rows"] += 1
                continue
        else:
            market_cd = clean(row.get("mrkt_cd"))
            if market_cd not in wholesale_market_index:
                counters["wholesale_non_target_market_rows"] += 1
                unmapped_markets[
                    (
                        market_cd,
                        clean(row.get("mrkt_nm")),
                        clean(row.get("sgg_cd")),
                        clean(row.get("sgg_nm")),
                    )
                ] += 1
                continue

        counters["contract_scope_rows"] += 1
        if gold_excluded:
            counters["gold_excluded_rows_preserved_in_silver"] += 1
        if parse_number(row.get("exmn_dd_cnvs_prc")) is None:
            counters["missing_kg_price_rows"] += 1

    exact_duplicate_rows = sum(
        count - 1 for count in exact_fingerprints.values() if count > 1
    )
    conflicting_business_keys = 0
    for key, values in business_values.items():
        if len(values) > 1:
            conflicting_business_keys += 1
            if len(conflicting_key_samples) < 20:
                conflicting_key_samples.append(
                    {"key": list(key), "price_values": sorted(values)}
                )

    return {
        **dict(counters),
        "exact_duplicate_rows": exact_duplicate_rows,
        "conflicting_business_key_count": conflicting_business_keys,
        "unmapped_varieties": [
            {
                "item_cd": key[0],
                "variety_cd": key[1],
                "variety_name": key[2],
                "rows": count,
            }
            for key, count in sorted(unmapped_varieties.items())
        ],
        "unmapped_markets": [
            {
                "market_cd": key[0],
                "market_name": key[1],
                "city_code": key[2],
                "city_name": key[3],
                "rows": count,
            }
            for key, count in sorted(unmapped_markets.items())
        ],
        "invalid_date_samples": invalid_date_samples,
        "conflicting_business_key_samples": conflicting_key_samples,
    }


def aggregate_month_reports(month_reports):
    totals = {"retail": Counter(), "wholesale": Counter()}
    unmapped_varieties = {"retail": Counter(), "wholesale": Counter()}
    unmapped_markets = Counter()

    numeric_fields = (
        "input_rows",
        "mvp_item_rows",
        "non_product_grade_rows",
        "target_product_grade_rows",
        "retail_non_contract_city_rows",
        "gold_excluded_rows_preserved_in_silver",
        "wholesale_non_target_market_rows",
        "contract_scope_rows",
        "missing_kg_price_rows",
        "out_of_range_date_rows",
        "exact_duplicate_rows",
        "conflicting_business_key_count",
    )
    for month_report in month_reports:
        for source in ("retail", "wholesale"):
            report = month_report[source]
            for field in numeric_fields:
                totals[source][field] += report.get(field, 0)
            for row in report["unmapped_varieties"]:
                key = (row["item_cd"], row["variety_cd"], row["variety_name"])
                unmapped_varieties[source][key] += row["rows"]
            for row in report["unmapped_markets"]:
                key = (
                    row["market_cd"],
                    row["market_name"],
                    row["city_code"],
                    row["city_name"],
                )
                unmapped_markets[key] += row["rows"]

    return {
        "source_totals": {
            source: dict(source_totals) for source, source_totals in totals.items()
        },
        "unmapped_varieties": {
            source: [
                {
                    "item_cd": key[0],
                    "variety_cd": key[1],
                    "variety_name": key[2],
                    "rows": count,
                }
                for key, count in sorted(source_rows.items())
            ]
            for source, source_rows in unmapped_varieties.items()
        },
        "unmapped_wholesale_markets": [
            {
                "market_cd": key[0],
                "market_name": key[1],
                "city_code": key[2],
                "city_name": key[3],
                "rows": count,
            }
            for key, count in sorted(unmapped_markets.items())
        ],
    }


def main():
    configure_utf8_stdio()
    args = parse_args()
    paths = sorted(args.input_root.glob("year=*/month=*/prices.json"))
    if not paths:
        raise RuntimeError(f"가격 Bronze 파일이 없습니다: {args.input_root.resolve()}")

    references = load_price_references(
        item_config=args.item_config,
        city_master=args.city_master,
        variety_mapping=args.variety_mapping,
        variety_exclusion=args.variety_exclusion,
        wholesale_market_mapping=args.wholesale_market_mapping,
    )
    item_codes = {row["price_item_cd"] for row in references["items"]}
    city_codes = {row["city_code"] for row in references["cities"]}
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

    month_reports = []
    print("가격 전체 Bronze 계약 사전검사")
    print("file count:", len(paths))
    for index, path in enumerate(paths, start=1):
        payload = load_payload(path)
        metadata = payload.get("metadata", {})
        month_report = {
            "path": str(path),
            "start_date": clean(metadata.get("start_date")),
            "end_date": clean(metadata.get("end_date")),
        }
        for source in ("retail", "wholesale"):
            month_report[source] = validate_source_rows(
                source=source,
                rows=payload.get(f"{source}_rows", []),
                expected_start=month_report["start_date"],
                expected_end=month_report["end_date"],
                item_codes=item_codes,
                city_codes=city_codes,
                variety_index=variety_index,
                variety_exclusion_index=variety_exclusion_index,
                wholesale_market_index=wholesale_market_index,
            )
        month_reports.append(month_report)
        print(
            f"[{index}/{len(paths)}]",
            path.parent.parent.name,
            path.parent.name,
            "retail=",
            month_report["retail"]["input_rows"],
            "wholesale=",
            month_report["wholesale"]["input_rows"],
            flush=True,
        )
        del payload

    aggregate = aggregate_month_reports(month_reports)
    failure_reasons = []
    if len(paths) != 36:
        failure_reasons.append(f"가격 Bronze 월 파일이 36개가 아닙니다: {len(paths)}")
    for source in ("retail", "wholesale"):
        if aggregate["unmapped_varieties"][source]:
            failure_reasons.append(f"{source}에 검토되지 않은 MVP 품종이 있습니다.")
        totals = aggregate["source_totals"][source]
        if totals.get("out_of_range_date_rows", 0):
            failure_reasons.append(f"{source}에 월 범위 밖 날짜가 있습니다.")
    warnings = []
    if aggregate["unmapped_wholesale_markets"]:
        warnings.append(
            "계약 범위 밖 중도매시장 행은 명시적으로 제외하고 건수를 보고합니다."
        )
    for source in ("retail", "wholesale"):
        totals = aggregate["source_totals"][source]
        if totals.get("exact_duplicate_rows", 0):
            warnings.append(
                f"{source} 완전 동일 중복 {totals['exact_duplicate_rows']}행을 "
                "Silver 집계 전에 제거하고 보고해야 합니다."
            )
        if totals.get("conflicting_business_key_count", 0):
            warnings.append(
                f"{source} 가격이 다른 동일 업무키 "
                f"{totals['conflicting_business_key_count']}건은 최신 수정본 선택 규칙이 필요합니다."
            )
        if totals.get("missing_kg_price_rows", 0):
            warnings.append(
                f"{source} 원/kg 결측 {totals['missing_kg_price_rows']}행은 0으로 채우지 않습니다."
            )

    report = {
        "status": "FAIL" if failure_reasons else "PASS_WITH_WARNINGS",
        "price_variety_mapping_version": PRICE_VARIETY_MAPPING_VERSION,
        "file_count": len(paths),
        "failure_reasons": failure_reasons,
        "warnings": warnings,
        **aggregate,
        "monthly_reports": month_reports,
    }
    write_json(args.report, report)

    print()
    print("status:", report["status"])
    print("source totals:", report["source_totals"])
    print("unmapped varieties:", report["unmapped_varieties"])
    print("unmapped wholesale markets:", report["unmapped_wholesale_markets"])
    print("warnings:", warnings)
    print("report:", args.report.resolve())
    if failure_reasons:
        raise RuntimeError(f"가격 전체 계약 사전검사 실패: {failure_reasons}")
    print("PASS: 가격 전체 Bronze의 계약 매핑 범위를 확인했습니다.")


if __name__ == "__main__":
    main()
