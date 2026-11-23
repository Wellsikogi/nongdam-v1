"""버전 관리되는 CSV 기준정보를 안전하게 읽는 공통 함수."""

import csv
from pathlib import Path

from mvp_pipeline.common import clean

DEFAULT_ITEM_SOURCE_MAPPING = Path("config/item_source_mapping.csv")
DEFAULT_AUCTION_MARKET_MASTER = Path("config/auction_market_master.csv")
DEFAULT_OPERATIONAL_ITEM_SCOPE = Path("config/operational_item_scope.csv")
DEFAULT_AUCTION_COLLECTION_SCOPE = Path("config/auction_collection_scope.csv")
DEFAULT_AUCTION_VARIETY_POLICY = Path("config/auction_variety_policy.csv")

ITEM_SOURCE_FIELDS = (
    "item_code",
    "item_name",
    "is_active",
    "price_item_cd",
    "auction_lclsf_cd",
    "auction_mclsf_cd",
)

AUCTION_MARKET_FIELDS = (
    "market_code",
    "market_name",
    "is_active",
)

OPERATIONAL_ITEM_FIELDS = (
    "item_code",
    "item_name",
    "is_active",
    "price_item_codes",
    "auction_collection_codes",
    "aggregation_mode",
)

AUCTION_COLLECTION_FIELDS = (
    "collection_code",
    "collection_name",
    "is_active",
    "auction_lclsf_cd",
    "auction_mclsf_cd",
    "target_item_codes",
)

AUCTION_VARIETY_POLICY_FIELDS = (
    "collection_code",
    "policy_mode",
    "default_target_item_code",
    "included_small_class_codes",
    "excluded_small_class_codes",
    "processed_small_class_codes",
    "code_target_overrides",
    "source_observed_include_codes",
    "policy_note",
)

AUCTION_VARIETY_POLICY_MODES = {
    "all_domestic_fresh",
    "include_only",
}

AGGREGATION_MODES = {
    "single",
    "monthly_shipment_weighted",
    "seasonal_only",
}

TRUE_VALUES = {"1", "true", "yes", "y"}
FALSE_VALUES = {"0", "false", "no", "n"}


def parse_boolean(value, field_name="value"):
    normalized = clean(value).lower()
    if normalized in TRUE_VALUES:
        return True
    if normalized in FALSE_VALUES:
        return False
    raise ValueError(f"{field_name}은 true/false 값이어야 합니다: {value!r}")


def read_csv_rows(path):
    path = Path(path)
    if not path.exists():
        raise RuntimeError(f"기준 CSV가 없습니다: {path.resolve()}")
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def split_semicolon_values(value):
    """세미콜론으로 구분한 설정값을 빈 값 없이 순서대로 반환한다."""
    return tuple(part.strip() for part in clean(value).split(";") if part.strip())


def load_operational_item_scope(
    path=DEFAULT_OPERATIONAL_ITEM_SCOPE,
    active_only=True,
):
    """최종 제공 품목과 가격·경매 수집 범위의 관계를 읽는다."""
    source_rows = read_csv_rows(path)
    if not source_rows:
        raise RuntimeError("운영 품목 기준이 비어 있습니다.")

    missing_fields = sorted(set(OPERATIONAL_ITEM_FIELDS) - set(source_rows[0]))
    if missing_fields:
        raise RuntimeError(f"운영 품목 기준 필수 컬럼이 없습니다: {missing_fields}")

    rows = []
    for row_number, source_row in enumerate(source_rows, start=2):
        row = {field: clean(source_row.get(field)) for field in OPERATIONAL_ITEM_FIELDS}
        row["is_active"] = parse_boolean(
            row["is_active"],
            field_name=f"is_active(row={row_number})",
        )
        empty_fields = [
            field
            for field in (
                "item_code",
                "item_name",
                "price_item_codes",
                "auction_collection_codes",
                "aggregation_mode",
            )
            if not row[field]
        ]
        if empty_fields:
            raise RuntimeError(
                f"운영 품목 기준 필수값이 비었습니다: row={row_number}, "
                f"fields={empty_fields}"
            )
        if row["aggregation_mode"] not in AGGREGATION_MODES:
            raise RuntimeError(
                "지원하지 않는 품목 집계 방식입니다: "
                f"row={row_number}, mode={row['aggregation_mode']}"
            )
        row["price_item_codes"] = split_semicolon_values(row["price_item_codes"])
        row["auction_collection_codes"] = split_semicolon_values(
            row["auction_collection_codes"]
        )
        rows.append(row)

    item_codes = [row["item_code"] for row in rows]
    if len(item_codes) != len(set(item_codes)):
        raise RuntimeError("운영 품목 기준의 item_code가 중복됐습니다.")

    selected = [row for row in rows if row["is_active"]] if active_only else rows
    if active_only and not selected:
        raise RuntimeError("활성 운영 품목이 하나도 없습니다.")
    return selected


def load_auction_collection_scope(
    path=DEFAULT_AUCTION_COLLECTION_SCOPE,
    active_only=True,
    item_scope_path=DEFAULT_OPERATIONAL_ITEM_SCOPE,
):
    """중복 API 호출 없이 조회할 경매 대·중분류 기준을 읽는다."""
    source_rows = read_csv_rows(path)
    if not source_rows:
        raise RuntimeError("경매 수집 기준이 비어 있습니다.")

    missing_fields = sorted(set(AUCTION_COLLECTION_FIELDS) - set(source_rows[0]))
    if missing_fields:
        raise RuntimeError(f"경매 수집 기준 필수 컬럼이 없습니다: {missing_fields}")

    item_scope_rows = load_operational_item_scope(item_scope_path, active_only=False)
    valid_item_codes = {row["item_code"] for row in item_scope_rows}
    rows = []
    for row_number, source_row in enumerate(source_rows, start=2):
        row = {
            field: clean(source_row.get(field)) for field in AUCTION_COLLECTION_FIELDS
        }
        row["is_active"] = parse_boolean(
            row["is_active"],
            field_name=f"is_active(row={row_number})",
        )
        empty_fields = [
            field
            for field in (
                "collection_code",
                "collection_name",
                "auction_lclsf_cd",
                "auction_mclsf_cd",
                "target_item_codes",
            )
            if not row[field]
        ]
        if empty_fields:
            raise RuntimeError(
                f"경매 수집 기준 필수값이 비었습니다: row={row_number}, "
                f"fields={empty_fields}"
            )
        row["target_item_codes"] = split_semicolon_values(row["target_item_codes"])
        unknown_items = sorted(set(row["target_item_codes"]) - valid_item_codes)
        if unknown_items:
            raise RuntimeError(
                f"경매 수집 기준에 알 수 없는 최종 품목이 있습니다: "
                f"row={row_number}, items={unknown_items}"
            )
        rows.append(row)

    collection_codes = [row["collection_code"] for row in rows]
    if len(collection_codes) != len(set(collection_codes)):
        raise RuntimeError("경매 수집 기준의 collection_code가 중복됐습니다.")

    source_pairs = [(row["auction_lclsf_cd"], row["auction_mclsf_cd"]) for row in rows]
    if len(source_pairs) != len(set(source_pairs)):
        raise RuntimeError("경매 수집 기준의 대·중분류코드가 중복됐습니다.")

    known_collection_codes = set(collection_codes)
    for item in item_scope_rows:
        unknown_collections = sorted(
            set(item["auction_collection_codes"]) - known_collection_codes
        )
        if unknown_collections:
            raise RuntimeError(
                f"운영 품목에 알 수 없는 경매 수집분류가 있습니다: "
                f"item={item['item_code']}, collections={unknown_collections}"
            )

    selected = [row for row in rows if row["is_active"]] if active_only else rows
    if active_only and not selected:
        raise RuntimeError("활성 경매 수집 분류가 하나도 없습니다.")
    if active_only:
        active_items = {row["item_code"] for row in item_scope_rows if row["is_active"]}
        covered_items = {
            item_code for row in selected for item_code in row["target_item_codes"]
        }
        missing_items = sorted(active_items - covered_items)
        if missing_items:
            raise RuntimeError(
                f"활성 경매 수집분류가 없는 운영 품목이 있습니다: {missing_items}"
            )
    return selected


def parse_code_target_overrides(value, *, row_number):
    """`소분류코드:최종품목` 목록을 중복 없이 읽는다."""
    result = {}
    for entry in split_semicolon_values(value):
        code, separator, target_item_code = entry.partition(":")
        code = code.strip()
        target_item_code = target_item_code.strip()
        if not separator or not code or not target_item_code:
            raise RuntimeError(
                "품종 대상 재정의 형식은 소분류코드:최종품목이어야 합니다: "
                f"row={row_number}, value={entry!r}"
            )
        if code in result:
            raise RuntimeError(
                f"품종 대상 재정의 코드가 중복됐습니다: row={row_number}, code={code}"
            )
        result[code] = target_item_code
    return result


def load_auction_variety_policy(
    path=DEFAULT_AUCTION_VARIETY_POLICY,
    *,
    collection_scope_path=DEFAULT_AUCTION_COLLECTION_SCOPE,
    item_scope_path=DEFAULT_OPERATIONAL_ITEM_SCOPE,
    active_only=True,
):
    """경매 품종의 포함·제외 및 최종 품목 분리 정책을 읽는다."""
    source_rows = read_csv_rows(path)
    if not source_rows:
        raise RuntimeError("경매 품종 정책이 비어 있습니다.")

    missing_fields = sorted(set(AUCTION_VARIETY_POLICY_FIELDS) - set(source_rows[0]))
    if missing_fields:
        raise RuntimeError(f"경매 품종 정책 필수 컬럼이 없습니다: {missing_fields}")

    collections = load_auction_collection_scope(
        collection_scope_path,
        active_only=False,
        item_scope_path=item_scope_path,
    )
    collection_index = {row["collection_code"]: row for row in collections}
    active_collection_codes = {
        row["collection_code"] for row in collections if row["is_active"]
    }
    items = load_operational_item_scope(item_scope_path, active_only=False)
    item_codes = {row["item_code"] for row in items}

    rows = []
    for row_number, source_row in enumerate(source_rows, start=2):
        row = {
            field: clean(source_row.get(field))
            for field in AUCTION_VARIETY_POLICY_FIELDS
        }
        collection_code = row["collection_code"]
        if not collection_code:
            raise RuntimeError(
                f"경매 품종 정책 collection_code가 비었습니다: {row_number}"
            )
        if collection_code not in collection_index:
            raise RuntimeError(
                f"알 수 없는 수집분류의 품종 정책입니다: {collection_code}"
            )
        if row["policy_mode"] not in AUCTION_VARIETY_POLICY_MODES:
            raise RuntimeError(
                f"지원하지 않는 품종 정책 방식입니다: row={row_number}, "
                f"mode={row['policy_mode']}"
            )

        row["included_small_class_codes"] = split_semicolon_values(
            row["included_small_class_codes"]
        )
        row["excluded_small_class_codes"] = split_semicolon_values(
            row["excluded_small_class_codes"]
        )
        row["processed_small_class_codes"] = split_semicolon_values(
            row["processed_small_class_codes"]
        )
        row["source_observed_include_codes"] = split_semicolon_values(
            row["source_observed_include_codes"]
        )
        row["code_target_overrides"] = parse_code_target_overrides(
            row["code_target_overrides"],
            row_number=row_number,
        )

        default_target = row["default_target_item_code"]
        referenced_targets = set(row["code_target_overrides"].values())
        if default_target:
            referenced_targets.add(default_target)
        unknown_targets = sorted(referenced_targets - item_codes)
        if unknown_targets:
            raise RuntimeError(
                f"경매 품종 정책에 알 수 없는 최종 품목이 있습니다: "
                f"row={row_number}, items={unknown_targets}"
            )
        allowed_targets = set(collection_index[collection_code]["target_item_codes"])
        invalid_targets = sorted(referenced_targets - allowed_targets)
        if invalid_targets:
            raise RuntimeError(
                f"수집분류가 허용하지 않는 최종 품목입니다: "
                f"row={row_number}, items={invalid_targets}"
            )

        code_groups = (
            set(row["included_small_class_codes"]),
            set(row["excluded_small_class_codes"]),
            set(row["processed_small_class_codes"]),
            set(row["code_target_overrides"]),
        )
        used_codes = set()
        for code_group in code_groups:
            overlap = sorted(used_codes & code_group)
            if overlap:
                raise RuntimeError(
                    f"경매 품종 정책에서 코드가 여러 규칙에 중복됐습니다: "
                    f"row={row_number}, codes={overlap}"
                )
            used_codes.update(code_group)

        if row["policy_mode"] == "include_only" and not (
            row["included_small_class_codes"]
            or row["code_target_overrides"]
            or row["source_observed_include_codes"]
        ):
            raise RuntimeError(
                f"include_only 정책에 포함 코드가 없습니다: row={row_number}"
            )
        if row["included_small_class_codes"] and not default_target:
            raise RuntimeError(
                f"포함 코드에는 기본 최종 품목이 필요합니다: row={row_number}"
            )
        if row["source_observed_include_codes"] and not default_target:
            raise RuntimeError(
                f"원천 관측 포함 코드에는 기본 최종 품목이 필요합니다: row={row_number}"
            )
        if row["policy_mode"] == "all_domestic_fresh" and not default_target:
            raise RuntimeError(
                f"전체 국내 생상품 정책에는 기본 최종 품목이 필요합니다: {row_number}"
            )
        rows.append(row)

    policy_codes = [row["collection_code"] for row in rows]
    if len(policy_codes) != len(set(policy_codes)):
        raise RuntimeError("경매 품종 정책의 collection_code가 중복됐습니다.")
    missing_policies = sorted(active_collection_codes - set(policy_codes))
    if missing_policies:
        raise RuntimeError(
            f"품종 정책이 없는 활성 경매 수집분류가 있습니다: {missing_policies}"
        )
    if active_only:
        return [
            row for row in rows if row["collection_code"] in active_collection_codes
        ]
    return rows


def load_item_source_mapping(path=DEFAULT_ITEM_SOURCE_MAPPING, active_only=True):
    """내부 품목과 가격·경매 API 코드를 읽고 중복·필수값을 검증한다."""
    source_rows = read_csv_rows(path)
    if not source_rows:
        raise RuntimeError("품목 소스 매핑이 비어 있습니다.")

    missing_fields = sorted(set(ITEM_SOURCE_FIELDS) - set(source_rows[0]))
    if missing_fields:
        raise RuntimeError(f"품목 소스 매핑 필수 컬럼이 없습니다: {missing_fields}")

    rows = []
    for row_number, source_row in enumerate(source_rows, start=2):
        row = {field: clean(source_row.get(field)) for field in ITEM_SOURCE_FIELDS}
        row["is_active"] = parse_boolean(
            row["is_active"],
            field_name=f"is_active(row={row_number})",
        )
        required_values = {
            field: row[field]
            for field in (
                "item_code",
                "item_name",
                "price_item_cd",
                "auction_lclsf_cd",
                "auction_mclsf_cd",
            )
            if not row[field]
        }
        if required_values:
            raise RuntimeError(
                f"품목 소스 매핑 필수값이 비었습니다: row={row_number}, "
                f"fields={sorted(required_values)}"
            )
        rows.append(row)

    item_codes = [row["item_code"] for row in rows]
    if len(item_codes) != len(set(item_codes)):
        raise RuntimeError("품목 소스 매핑의 item_code가 중복됐습니다.")

    for fields, label in (
        (("price_item_cd",), "가격 API 품목코드"),
        (("auction_lclsf_cd", "auction_mclsf_cd"), "경매 API 대·중분류코드"),
    ):
        keys = [tuple(row[field] for field in fields) for row in rows]
        if len(keys) != len(set(keys)):
            raise RuntimeError(f"품목 소스 매핑의 {label}가 중복됐습니다.")

    selected = [row for row in rows if row["is_active"]] if active_only else rows
    if active_only and not selected:
        raise RuntimeError("활성 품목이 하나도 없습니다.")
    return selected


def item_name_index(rows):
    return {row["item_code"]: row["item_name"] for row in rows}


def load_auction_market_master(path=DEFAULT_AUCTION_MARKET_MASTER, active_only=True):
    """버전 관리된 전국 공영도매시장 목록을 읽고 중복·필수값을 검증한다."""
    source_rows = read_csv_rows(path)
    if not source_rows:
        raise RuntimeError("경매시장 기준이 비어 있습니다.")

    missing_fields = sorted(set(AUCTION_MARKET_FIELDS) - set(source_rows[0]))
    if missing_fields:
        raise RuntimeError(f"경매시장 기준 필수 컬럼이 없습니다: {missing_fields}")

    rows = []
    for row_number, source_row in enumerate(source_rows, start=2):
        row = {field: clean(source_row.get(field)) for field in AUCTION_MARKET_FIELDS}
        row["is_active"] = parse_boolean(
            row["is_active"],
            field_name=f"is_active(row={row_number})",
        )
        empty_fields = [
            field for field in ("market_code", "market_name") if not row[field]
        ]
        if empty_fields:
            raise RuntimeError(
                f"경매시장 기준 필수값이 비었습니다: row={row_number}, "
                f"fields={empty_fields}"
            )
        rows.append(row)

    market_codes = [row["market_code"] for row in rows]
    if len(market_codes) != len(set(market_codes)):
        raise RuntimeError("경매시장 기준의 market_code가 중복됐습니다.")

    selected = [row for row in rows if row["is_active"]] if active_only else rows
    if active_only and not selected:
        raise RuntimeError("활성 경매시장이 하나도 없습니다.")
    return selected
