"""
딸기 계절 소매가격·중도매인 가격 검증

[API 요청]
1. 기간별 소매가격
2. 기간별 중도매인 가격

[조회 기간]
2026-01-12 ~ 2026-01-18

[검증]
- 딸기 데이터 존재
- 서울·부산·대구·광주·대전 존재
- 상품 등급 존재
- 원/kg 환산가격 존재
- 소매·중도매 공통 품목·품종코드 존재
"""

import json
import math
import os
import sys
import time
from decimal import Decimal, InvalidOperation
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

RETAIL_URL = "https://apis.data.go.kr/B552845/periodRetail/price"

WHOLESALE_URL = "https://apis.data.go.kr/B552845/periodWholesale/price"

START_DATE = os.getenv(
    "STRAWBERRY_START_DATE",
    "20260112",
)

END_DATE = os.getenv(
    "STRAWBERRY_END_DATE",
    "20260118",
)

PAGE_SIZE = 1000
TARGET_ITEM = "딸기"

TARGET_CITIES = {
    "서울",
    "부산",
    "대구",
    "광주",
    "대전",
}


def configure_utf8_stdio():
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name)
        reconfigure = getattr(stream, "reconfigure", None)

        if reconfigure is not None:
            reconfigure(
                encoding="utf-8",
                errors="strict",
                line_buffering=True,
            )


def make_session():
    retry = Retry(
        total=4,
        connect=4,
        read=4,
        status=4,
        backoff_factor=1,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
        respect_retry_after_header=True,
    )

    adapter = HTTPAdapter(max_retries=retry)
    session = requests.Session()
    session.mount("https://", adapter)

    return session


def normalize_items(value):
    if value is None:
        return []

    if isinstance(value, list):
        return value

    if isinstance(value, dict):
        return [value]

    raise TypeError(f"예상하지 못한 item 타입: {type(value).__name__}")


def clean(value):
    if value is None:
        return ""

    return str(value).strip()


def parse_decimal(value):
    text = clean(value).replace(",", "")

    if text in {"", "-", "null", "None"}:
        return None

    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def fetch_page(
    session,
    service_key,
    source_name,
    url,
    page_no,
):
    params = {
        "serviceKey": service_key,
        "pageNo": str(page_no),
        "numOfRows": str(PAGE_SIZE),
        "cond[exmn_ymd::GTE]": START_DATE,
        "cond[exmn_ymd::LTE]": END_DATE,
        "returnType": "JSON",
    }

    response = session.get(
        url,
        params=params,
        timeout=90,
    )
    response.encoding = "utf-8"

    if response.status_code != 200:
        print("API error response:")
        print(response.text[:3000])

        raise RuntimeError(f"{source_name} HTTP 요청 실패: {response.status_code}")

    payload = response.json()
    root = payload.get("response", payload)
    header = root.get("header", {})
    body = root.get("body", {})

    result_code = str(header.get("resultCode", ""))

    result_message = header.get("resultMsg")

    if result_code not in {"0", "00", "INFO-0"}:
        print(
            json.dumps(
                payload,
                ensure_ascii=False,
                indent=2,
            )
        )

        raise RuntimeError(
            f"{source_name} API 요청 실패: {result_code} / {result_message}"
        )

    items_container = body.get("items") or {}

    items = normalize_items(items_container.get("item"))

    total_count = int(body.get("totalCount", 0))

    return items, total_count


def fetch_all(
    session,
    service_key,
    source_name,
    url,
):
    first_items, total_count = fetch_page(
        session,
        service_key,
        source_name,
        url,
        1,
    )

    total_pages = max(
        1,
        math.ceil(total_count / PAGE_SIZE),
    )

    all_items = list(first_items)

    print()
    print("=" * 60)
    print("source:", source_name)
    print(
        "survey date range:",
        START_DATE,
        "~",
        END_DATE,
    )
    print("totalCount:", total_count)
    print("total pages:", total_pages)
    print(f"page 1/{total_pages}: {len(first_items)}건")

    for page_no in range(2, total_pages + 1):
        time.sleep(0.1)

        items, page_total_count = fetch_page(
            session,
            service_key,
            source_name,
            url,
            page_no,
        )

        if page_total_count != total_count:
            raise RuntimeError(
                f"{source_name}의 totalCount가 페이지 조회 중 변경됐습니다."
            )

        all_items.extend(items)

        print(f"page {page_no}/{total_pages}: {len(items)}건, 누적 {len(all_items)}건")

    if len(all_items) != total_count:
        raise RuntimeError(
            f"{source_name} 전체 건수 불일치: "
            f"expected={total_count}, "
            f"received={len(all_items)}"
        )

    return all_items


def validate_strawberry(
    source_name,
    all_items,
):
    strawberry_rows = [
        row for row in all_items if clean(row.get("item_nm")) == TARGET_ITEM
    ]

    cities = {
        clean(row.get("sgg_nm")) for row in strawberry_rows if clean(row.get("sgg_nm"))
    }

    grades = {
        clean(row.get("grd_nm")) for row in strawberry_rows if clean(row.get("grd_nm"))
    }

    item_codes = {
        clean(row.get("item_cd"))
        for row in strawberry_rows
        if clean(row.get("item_cd"))
    }

    variety_pairs = {
        (
            clean(row.get("vrty_cd")),
            clean(row.get("vrty_nm")),
        )
        for row in strawberry_rows
        if clean(row.get("vrty_cd"))
    }

    dates = sorted(
        {
            clean(row.get("exmn_ymd"))
            for row in strawberry_rows
            if clean(row.get("exmn_ymd"))
        }
    )

    product_grade_rows = [
        row for row in strawberry_rows if clean(row.get("grd_nm")) == "상품"
    ]

    valid_kg_price_rows = [
        row
        for row in product_grade_rows
        if (parse_decimal(row.get("exmn_dd_cnvs_prc")) is not None)
    ]

    found_cities = sorted(cities & TARGET_CITIES)

    missing_cities = sorted(TARGET_CITIES - cities)

    product_grade_cities = {
        clean(row.get("sgg_nm"))
        for row in product_grade_rows
        if clean(row.get("sgg_nm"))
    }

    missing_product_grade_cities = sorted(TARGET_CITIES - product_grade_cities)

    print()
    print(f"--- {source_name} strawberry coverage ---")
    print("strawberry row count:", len(strawberry_rows))
    print("survey dates:", dates)
    print("item codes:", sorted(item_codes))
    print(
        "variety codes and names:",
        sorted(variety_pairs),
    )
    print("grade names:", sorted(grades))
    print("target cities found:", found_cities)
    print("target cities missing:", missing_cities)
    print(
        "상품 grade row count:",
        len(product_grade_rows),
    )
    print(
        "상품 grade valid kg price rows:",
        len(valid_kg_price_rows),
    )
    print(
        "상품 grade missing cities:",
        missing_product_grade_cities,
    )

    print("sample rows:")

    for row in strawberry_rows[:10]:
        print(
            json.dumps(
                {
                    "date": clean(row.get("exmn_ymd")),
                    "item_code": clean(row.get("item_cd")),
                    "item_name": clean(row.get("item_nm")),
                    "variety_code": clean(row.get("vrty_cd")),
                    "variety_name": clean(row.get("vrty_nm")),
                    "city": clean(row.get("sgg_nm")),
                    "market": clean(row.get("mrkt_nm")),
                    "grade": clean(row.get("grd_nm")),
                    "original_unit": clean(row.get("unit")),
                    "unit_size": clean(row.get("unit_sz")),
                    "original_price": clean(row.get("exmn_dd_prc")),
                    "kg_price": clean(row.get("exmn_dd_cnvs_prc")),
                },
                ensure_ascii=False,
            )
        )

    failures = []

    if not strawberry_rows:
        failures.append("딸기 데이터가 없습니다.")

    if missing_cities:
        failures.append(
            "딸기가 없는 목표 도시가 있습니다: " + ", ".join(missing_cities)
        )

    if not product_grade_rows:
        failures.append("상품 등급 딸기 데이터가 없습니다.")

    if missing_product_grade_cities:
        failures.append(
            "상품 등급 딸기가 없는 목표 도시가 있습니다: "
            + ", ".join(missing_product_grade_cities)
        )

    if product_grade_rows and len(valid_kg_price_rows) != len(product_grade_rows):
        failures.append("상품 등급 중 kg 환산가격이 없는 행이 있습니다.")

    code_pairs = {
        (
            clean(row.get("item_cd")),
            clean(row.get("vrty_cd")),
        )
        for row in strawberry_rows
        if (clean(row.get("item_cd")) and clean(row.get("vrty_cd")))
    }

    return {
        "source": source_name,
        "all_row_count": len(all_items),
        "strawberry_row_count": len(strawberry_rows),
        "dates": dates,
        "item_codes": sorted(item_codes),
        "variety_pairs": [list(pair) for pair in sorted(variety_pairs)],
        "grades": sorted(grades),
        "found_cities": found_cities,
        "missing_cities": missing_cities,
        "product_grade_row_count": len(product_grade_rows),
        "valid_kg_price_row_count": len(valid_kg_price_rows),
        "missing_product_grade_cities": (missing_product_grade_cities),
        "code_pairs": code_pairs,
        "failures": failures,
        "rows": strawberry_rows,
    }


def main():
    configure_utf8_stdio()

    service_key = os.getenv("PUBLIC_DATA_KEY")

    if not service_key:
        raise RuntimeError("PUBLIC_DATA_KEY가 없습니다. data-infra/.env를 확인하세요.")

    print("검증 목적: 딸기 계절 소매·중도매 가격 확인")
    print(
        "survey date range:",
        START_DATE,
        "~",
        END_DATE,
    )
    print("stdout encoding:", sys.stdout.encoding)

    session = make_session()

    retail_items = fetch_all(
        session,
        service_key,
        "retail",
        RETAIL_URL,
    )

    wholesale_items = fetch_all(
        session,
        service_key,
        "wholesale",
        WHOLESALE_URL,
    )

    retail_result = validate_strawberry(
        "retail",
        retail_items,
    )

    wholesale_result = validate_strawberry(
        "wholesale",
        wholesale_items,
    )

    common_code_pairs = sorted(
        retail_result["code_pairs"] & wholesale_result["code_pairs"]
    )

    print()
    print("--- Retail/wholesale common codes ---")
    print(
        "common item-variety codes:",
        common_code_pairs,
    )

    failures = retail_result["failures"] + wholesale_result["failures"]

    if not common_code_pairs:
        failures.append("소매·중도매 공통 딸기 품목·품종코드가 없습니다.")

    sample_dir = Path("sample_data")
    sample_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    raw_path = sample_dir / "strawberry_price_season_raw.json"

    raw_path.write_text(
        json.dumps(
            {
                "request": {
                    "start_date": START_DATE,
                    "end_date": END_DATE,
                    "target_item": TARGET_ITEM,
                },
                "retail_rows": (retail_result["rows"]),
                "wholesale_rows": (wholesale_result["rows"]),
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    report_path = sample_dir / "strawberry_price_season_validation.json"

    report_document = {
        "request": {
            "start_date": START_DATE,
            "end_date": END_DATE,
            "target_item": TARGET_ITEM,
        },
        "retail": {
            key: value
            for key, value in retail_result.items()
            if key not in {"rows", "code_pairs"}
        },
        "wholesale": {
            key: value
            for key, value in wholesale_result.items()
            if key not in {"rows", "code_pairs"}
        },
        "common_code_pairs": [list(pair) for pair in common_code_pairs],
        "failures": failures,
    }

    report_path.write_text(
        json.dumps(
            report_document,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print()
    print("=" * 60)
    print("failures:", failures)
    print("raw sample:", raw_path.resolve())
    print(
        "validation report:",
        report_path.resolve(),
    )

    if failures:
        raise RuntimeError("딸기 계절 가격 검증에 실패한 항목이 있습니다.")

    print(
        "PASS: 딸기의 소매·중도매 가격, "
        "5개 도시, 상품 등급, kg 환산가격과 "
        "공통 품목·품종코드를 확인했습니다."
    )


if __name__ == "__main__":
    main()
