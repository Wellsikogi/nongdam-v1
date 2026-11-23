"""표준코드 Snapshot과 정책 CSV로 36종 경매 품종 적격성 기준표를 만든다."""

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

from mvp_pipeline.common import clean, configure_utf8_stdio, write_json
from mvp_pipeline.reference_data import (
    DEFAULT_AUCTION_COLLECTION_SCOPE,
    DEFAULT_AUCTION_VARIETY_POLICY,
    DEFAULT_OPERATIONAL_ITEM_SCOPE,
    load_auction_collection_scope,
    load_auction_variety_policy,
    load_operational_item_scope,
)

DEFAULT_INPUT = Path("data/mvp/bronze/reference/standard_codes")
DEFAULT_OUTPUT = Path("data/mvp/reference/auction_variety_eligibility.csv")
DEFAULT_REPORT = Path("data/mvp/quality/auction_variety_eligibility_build.json")

ELIGIBILITY_VERSION = "operational_auction_variety_v1"

CSV_FIELDS = (
    "collection_code",
    "collection_name",
    "item_code",
    "item_name",
    "large_class_code",
    "large_class_name",
    "middle_class_code",
    "middle_class_name",
    "small_class_code",
    "small_class_name",
    "eligibility_status",
    "is_eligible",
    "exclusion_reason",
    "eligibility_rule",
    "eligibility_version",
)


def parse_args():
    parser = argparse.ArgumentParser(
        description="36종 경매 품종별 사용·제외 기준표 생성"
    )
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
    parser.add_argument(
        "--policy-config",
        type=Path,
        default=DEFAULT_AUCTION_VARIETY_POLICY,
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=DEFAULT_INPUT,
        help="표준코드 goods Snapshot 디렉터리 또는 이전 통합 JSON",
    )
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    return parser.parse_args()


def normalize_items(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        return [value]
    raise RuntimeError(f"표준코드 item 형식이 올바르지 않습니다: {type(value)}")


def goods_from_payload(payload):
    """신규 원본 페이지와 이전 통합 검증 JSON을 모두 읽는다."""
    if isinstance(payload.get("goods"), list):
        return payload["goods"]
    root = payload.get("response", payload)
    body = root.get("body", {})
    items = body.get("items") or {}
    if isinstance(items, dict):
        return normalize_items(items.get("item"))
    return normalize_items(items)


def load_goods(path):
    """표준코드 원본을 읽고 코드 중복과 한글 손상을 검사한다."""
    path = Path(path)
    if not path.exists():
        raise RuntimeError(f"표준코드 원본이 없습니다: {path.resolve()}")

    if path.is_dir() and not any(path.glob("page=*.json")):
        snapshot_goods = sorted(path.glob("snapshot=*/endpoint=goods"))
        if not snapshot_goods:
            raise RuntimeError(
                f"표준코드 goods Snapshot 디렉터리가 없습니다: {path.resolve()}"
            )
        path = snapshot_goods[-1]

    if path.is_file():
        source_files = [path]
    else:
        source_files = sorted(
            candidate
            for candidate in path.glob("page=*.json")
            if not candidate.name.endswith(".metadata.json")
        )
    if not source_files:
        raise RuntimeError(f"표준코드 goods 페이지가 없습니다: {path.resolve()}")

    goods = []
    for source_file in source_files:
        payload = json.loads(source_file.read_text(encoding="utf-8"))
        goods.extend(goods_from_payload(payload))
    if not goods:
        raise RuntimeError("표준코드 원본에 goods 데이터가 없습니다.")

    keys = []
    corrupted_names = []
    for row in goods:
        key = (
            clean(row.get("gds_lclsf_cd")),
            clean(row.get("gds_mclsf_cd")),
            clean(row.get("gds_sclsf_cd")),
        )
        keys.append(key)
        for field in ("gds_lclsf_nm", "gds_mclsf_nm", "gds_sclsf_nm"):
            if "�" in clean(row.get(field)):
                corrupted_names.append((key, field))
    if len(keys) != len(set(keys)):
        raise RuntimeError("표준코드 goods에 중복 대·중·소분류 코드가 있습니다.")
    if corrupted_names:
        raise RuntimeError(
            "표준코드 품종명이 깨졌습니다. 정상 UTF-8 Snapshot을 다시 수집하세요: "
            f"{corrupted_names[:5]}"
        )
    return goods


def is_imported_name(name):
    return "수입" in clean(name)


def classify_standard_variety(policy, small_code, small_name):
    """정책 한 건으로 표준 소분류를 최종 품목과 상태에 연결한다."""
    default_target = policy["default_target_item_code"] or None
    override_target = policy["code_target_overrides"].get(small_code)
    target_item_code = override_target or default_target

    if is_imported_name(small_name):
        return target_item_code, "EXCLUDED_IMPORT", False, "수입 품종", "name_import"
    if small_code == "99" or small_name == "기타":
        return target_item_code, "EXCLUDED_OTHER", False, "기타 품종", "other"
    if small_code in policy["processed_small_class_codes"]:
        return (
            target_item_code,
            "EXCLUDED_PROCESSED",
            False,
            "가공 또는 전처리 상품",
            "policy_processed_code",
        )
    if small_code in policy["excluded_small_class_codes"]:
        return (
            target_item_code,
            "EXCLUDED_OUT_OF_SCOPE",
            False,
            "확정 품목 범위 밖",
            "policy_excluded_code",
        )

    if policy["policy_mode"] == "all_domestic_fresh":
        return target_item_code, "ELIGIBLE", True, "", "all_domestic_fresh"

    included = small_code in policy["included_small_class_codes"]
    if included or override_target:
        return target_item_code, "ELIGIBLE", True, "", "explicit_inclusion"
    return (
        target_item_code,
        "EXCLUDED_OUT_OF_SCOPE",
        False,
        "확정 품목·품종 범위 밖",
        "not_in_explicit_scope",
    )


def make_output_row(
    source_row,
    collection,
    item_index,
    target_item_code,
    status,
    is_eligible,
    exclusion_reason,
    rule,
):
    target_item = item_index.get(target_item_code, {})
    return {
        "collection_code": collection["collection_code"],
        "collection_name": collection["collection_name"],
        "item_code": target_item_code or "",
        "item_name": target_item.get("item_name", ""),
        "large_class_code": clean(source_row.get("gds_lclsf_cd")),
        "large_class_name": clean(source_row.get("gds_lclsf_nm")),
        "middle_class_code": clean(source_row.get("gds_mclsf_cd")),
        "middle_class_name": clean(source_row.get("gds_mclsf_nm")),
        "small_class_code": clean(source_row.get("gds_sclsf_cd")),
        "small_class_name": clean(source_row.get("gds_sclsf_nm")),
        "eligibility_status": status,
        "is_eligible": str(is_eligible).lower(),
        "exclusion_reason": exclusion_reason,
        "eligibility_rule": rule,
        "eligibility_version": ELIGIBILITY_VERSION,
    }


def build_eligibility_rows(goods, collections, policies, items):
    """활성 수집분류의 모든 표준 품종을 보존하며 적격 상태를 붙인다."""
    item_index = {row["item_code"]: row for row in items}
    policy_index = {row["collection_code"]: row for row in policies}
    collection_by_source = {
        (row["auction_lclsf_cd"], row["auction_mclsf_cd"]): row for row in collections
    }
    rows = []
    seen_source_codes = {row["collection_code"]: set() for row in collections}

    for source_row in goods:
        source_pair = (
            clean(source_row.get("gds_lclsf_cd")),
            clean(source_row.get("gds_mclsf_cd")),
        )
        collection = collection_by_source.get(source_pair)
        if collection is None:
            continue
        small_code = clean(source_row.get("gds_sclsf_cd"))
        small_name = clean(source_row.get("gds_sclsf_nm"))
        policy = policy_index[collection["collection_code"]]
        classification = classify_standard_variety(policy, small_code, small_name)
        rows.append(
            make_output_row(source_row, collection, item_index, *classification)
        )
        seen_source_codes[collection["collection_code"]].add(small_code)

    # 표준코드에는 없지만 경매 원천에서 확인한 품목단위 코드도 정책으로 관리한다.
    for collection in collections:
        policy = policy_index[collection["collection_code"]]
        for small_code in policy["source_observed_include_codes"]:
            if small_code in seen_source_codes[collection["collection_code"]]:
                continue
            source_row = {
                "gds_lclsf_cd": collection["auction_lclsf_cd"],
                "gds_lclsf_nm": "",
                "gds_mclsf_cd": collection["auction_mclsf_cd"],
                "gds_mclsf_nm": collection["collection_name"],
                "gds_sclsf_cd": small_code,
                "gds_sclsf_nm": f"{collection['collection_name']}(품종 미기재)",
            }
            rows.append(
                make_output_row(
                    source_row,
                    collection,
                    item_index,
                    policy["default_target_item_code"],
                    "ELIGIBLE",
                    True,
                    "",
                    "source_observed_item_level",
                )
            )

    found_collections = {row["collection_code"] for row in rows}
    missing_collections = sorted(
        {row["collection_code"] for row in collections} - found_collections
    )
    if missing_collections:
        raise RuntimeError(
            f"표준코드에서 찾지 못한 경매 수집분류: {missing_collections}"
        )

    row_keys = [
        (
            row["collection_code"],
            row["large_class_code"],
            row["middle_class_code"],
            row["small_class_code"],
        )
        for row in rows
    ]
    if len(row_keys) != len(set(row_keys)):
        raise RuntimeError("생성된 경매 품종 기준표에 중복 키가 있습니다.")

    active_item_codes = {item["item_code"] for item in items}
    eligible_item_codes = {
        row["item_code"] for row in rows if row["is_eligible"] == "true"
    }
    missing_items = sorted(active_item_codes - eligible_item_codes)
    if missing_items:
        raise RuntimeError(f"적격 경매 품종이 없는 운영 품목: {missing_items}")

    return sorted(
        rows,
        key=lambda row: (row["collection_code"], row["small_class_code"]),
    )


def write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=CSV_FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def build_report(rows, items, collections):
    status_counts = Counter(row["eligibility_status"] for row in rows)
    eligible_counts = Counter(
        row["item_code"] for row in rows if row["is_eligible"] == "true"
    )
    return {
        "status": "PASS",
        "eligibility_version": ELIGIBILITY_VERSION,
        "operational_item_count": len(items),
        "collection_count": len(collections),
        "total_variety_count": len(rows),
        "eligible_variety_count": status_counts.get("ELIGIBLE", 0),
        "excluded_variety_count": len(rows) - status_counts.get("ELIGIBLE", 0),
        "status_counts": dict(sorted(status_counts.items())),
        "eligible_variety_count_by_item": dict(sorted(eligible_counts.items())),
    }


def main():
    configure_utf8_stdio()
    args = parse_args()
    items = load_operational_item_scope(args.operational_item_config)
    collections = load_auction_collection_scope(
        args.collection_config,
        item_scope_path=args.operational_item_config,
    )
    policies = load_auction_variety_policy(
        args.policy_config,
        collection_scope_path=args.collection_config,
        item_scope_path=args.operational_item_config,
    )
    goods = load_goods(args.input)
    rows = build_eligibility_rows(goods, collections, policies, items)
    write_csv(args.output, rows)
    report = build_report(rows, items, collections)
    write_json(args.report, report)

    print("=" * 60)
    print("36종 경매 품종 적격성 기준표 생성 결과")
    print("operational items:", report["operational_item_count"])
    print("auction collections:", report["collection_count"])
    print("total varieties:", report["total_variety_count"])
    print("eligible varieties:", report["eligible_variety_count"])
    print("excluded varieties:", report["excluded_variety_count"])
    print("status counts:", report["status_counts"])
    print("mapping output:", args.output.resolve())
    print("quality report:", args.report.resolve())
    print("PASS: 36종 경매 품종별 사용·제외 기준표를 생성했습니다.")


if __name__ == "__main__":
    main()
