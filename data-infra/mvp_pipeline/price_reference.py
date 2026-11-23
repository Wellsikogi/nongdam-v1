"""가격 전처리에 사용하는 버전 관리 CSV 기준정보를 검증해 읽는다."""

from pathlib import Path

from mvp_pipeline.reference_data import (
    DEFAULT_ITEM_SOURCE_MAPPING,
    load_item_source_mapping,
    read_csv_rows,
)

DEFAULT_PRICE_CITY_MASTER = Path("data/mvp/reference/price_city_master.csv")
DEFAULT_PRICE_VARIETY_MAPPING = Path("data/mvp/reference/price_variety_mapping.csv")
DEFAULT_PRICE_VARIETY_EXCLUSION = Path("data/mvp/reference/price_variety_exclusion.csv")
DEFAULT_WHOLESALE_MARKET_MAPPING = Path(
    "data/mvp/reference/wholesale_market_mapping.csv"
)

PRICE_VARIETY_FIELDS = (
    "source",
    "price_item_cd",
    "price_variety_cd",
    "price_variety_name",
    "item_code",
    "canonical_variety_code",
    "canonical_variety_name",
    "mapping_mode",
)
PRICE_VARIETY_EXACT_FIELDS = (
    "auction_lclsf_cd",
    "auction_mclsf_cd",
    "auction_sclsf_cd",
)


def _clean_rows(path, required_fields, required_values, key_fields, label):
    rows = read_csv_rows(path)
    if not rows:
        raise RuntimeError(f"{label} 기준표가 비어 있습니다.")
    missing_fields = sorted(set(required_fields) - set(rows[0]))
    if missing_fields:
        raise RuntimeError(f"{label} 필수 컬럼이 없습니다: {missing_fields}")

    cleaned_rows = []
    for row_number, source_row in enumerate(rows, start=2):
        row = {key: str(value or "").strip() for key, value in source_row.items()}
        missing_values = [field for field in required_values if not row.get(field)]
        if missing_values:
            raise RuntimeError(
                f"{label} 필수값이 비었습니다: row={row_number}, "
                f"fields={missing_values}"
            )
        cleaned_rows.append(row)

    keys = [tuple(row[field] for field in key_fields) for row in cleaned_rows]
    if len(keys) != len(set(keys)):
        raise RuntimeError(f"{label} 업무키가 중복됐습니다: {key_fields}")
    return cleaned_rows


def load_price_references(
    item_config=DEFAULT_ITEM_SOURCE_MAPPING,
    city_master=DEFAULT_PRICE_CITY_MASTER,
    variety_mapping=DEFAULT_PRICE_VARIETY_MAPPING,
    variety_exclusion=DEFAULT_PRICE_VARIETY_EXCLUSION,
    wholesale_market_mapping=DEFAULT_WHOLESALE_MARKET_MAPPING,
):
    """활성 품목과 가격 품종·도시·시장 기준의 상호 일관성을 검증한다."""
    items = load_item_source_mapping(item_config)
    cities = _clean_rows(
        city_master,
        required_fields=("city_code", "city_name"),
        required_values=("city_code", "city_name"),
        key_fields=("city_code",),
        label="가격 도시",
    )
    varieties = _clean_rows(
        variety_mapping,
        required_fields=PRICE_VARIETY_FIELDS + PRICE_VARIETY_EXACT_FIELDS,
        required_values=PRICE_VARIETY_FIELDS,
        key_fields=("source", "price_item_cd", "price_variety_cd"),
        label="가격 품종 매핑",
    )
    exclusions = _clean_rows(
        variety_exclusion,
        required_fields=PRICE_VARIETY_FIELDS + ("exclusion_reason",),
        required_values=PRICE_VARIETY_FIELDS + ("exclusion_reason",),
        key_fields=("source", "price_item_cd", "price_variety_cd"),
        label="가격 품종 제외",
    )
    markets = _clean_rows(
        wholesale_market_mapping,
        required_fields=(
            "price_market_cd",
            "price_market_name",
            "city_code",
            "city_name",
            "auction_market_cd",
            "auction_market_name",
        ),
        required_values=(
            "price_market_cd",
            "price_market_name",
            "city_code",
            "city_name",
            "auction_market_cd",
            "auction_market_name",
        ),
        key_fields=("price_market_cd",),
        label="중도매시장 매핑",
    )

    active_by_item = {row["item_code"]: row for row in items}
    active_by_price = {row["price_item_cd"]: row for row in items}
    city_by_code = {row["city_code"]: row for row in cities}
    mapping_keys = {
        (row["source"], row["price_item_cd"], row["price_variety_cd"])
        for row in varieties
    }
    exclusion_keys = {
        (row["source"], row["price_item_cd"], row["price_variety_cd"])
        for row in exclusions
    }
    overlap = sorted(mapping_keys & exclusion_keys)
    if overlap:
        raise RuntimeError(f"가격 품종이 사용·제외 기준에 동시에 있습니다: {overlap}")

    for row in varieties + exclusions:
        if row["source"] not in {"retail", "wholesale"}:
            raise RuntimeError(f"지원하지 않는 가격 source입니다: {row['source']}")
        item = active_by_item.get(row["item_code"])
        if item is None or item["price_item_cd"] != row["price_item_cd"]:
            raise RuntimeError(
                "가격 품종의 품목코드가 활성 품목 설정과 다릅니다: "
                f"{row['item_code']}/{row['price_item_cd']}"
            )
        if row["mapping_mode"] == "exact_variety" and any(
            not row.get(field) for field in PRICE_VARIETY_EXACT_FIELDS
        ):
            raise RuntimeError(
                "exact_variety에는 경매 대·중·소분류코드가 모두 필요합니다: "
                f"{row['item_code']}/{row['canonical_variety_code']}"
            )

    mapped_item_sources = {
        (row["item_code"], row["source"]) for row in varieties + exclusions
    }
    missing_item_sources = sorted(
        (item_code, source)
        for item_code in active_by_item
        for source in ("retail", "wholesale")
        if (item_code, source) not in mapped_item_sources
    )
    if missing_item_sources:
        raise RuntimeError(
            f"활성 품목의 가격 source 매핑이 없습니다: {missing_item_sources}"
        )

    auction_market_codes = [row["auction_market_cd"] for row in markets]
    if len(auction_market_codes) != len(set(auction_market_codes)):
        raise RuntimeError("중도매시장 매핑의 경매시장코드가 중복됐습니다.")
    for row in markets:
        city = city_by_code.get(row["city_code"])
        if city is None or city["city_name"] != row["city_name"]:
            raise RuntimeError(
                f"중도매시장 도시가 가격 도시 기준과 다릅니다: {row['price_market_cd']}"
            )

    return {
        "items": items,
        "items_by_price_code": active_by_price,
        "cities": cities,
        "varieties": varieties,
        "exclusions": exclusions,
        "markets": markets,
    }
