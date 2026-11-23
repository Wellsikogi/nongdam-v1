"""
중도매인 가격 전체 페이지 및 소매가격 코드 매핑 검증

[API 요청]
GET https://apis.data.go.kr/B552845/periodWholesale/price

- 조회 기간: 2026-08-20 ~ 2026-08-26
- 페이지당 1,000건
- pageNo를 증가시키며 전체 페이지 조회
- JSON 형식으로 응답 요청

[API에서 받는 데이터]
- 조사일자
- 품목코드와 품목명
- 품종코드와 품종명
- 등급코드와 등급명
- 지역코드와 지역명
- 시장코드와 시장명
- 원래 조사된 가격
- kg 환산가격

[로컬에서 읽는 데이터]
sample_data/retail_price_full_raw.json

이전에 검증한 소매가격 전체 데이터이며,
도매가격의 품목·품종코드와 같은 체계를 사용하는지 비교한다.

[생성 가능 여부를 확인하는 값]
wholesale_price_mean

- 조사일자
- 품목
- 품종
- 지역
- 상품 등급

단위로 시장별 kg 환산가격의 평균을 계산한다.
결과 단위는 원/kg이다.
"""

import json
import math
import os
import time
from collections import defaultdict
from pathlib import Path

import requests

WHOLESALE_URL = "https://apis.data.go.kr/B552845/periodWholesale/price"

START_DATE = "20260820"
END_DATE = "20260826"
PAGE_SIZE = 1000

TARGET_ITEMS = {"배추", "양파", "쌀", "사과", "딸기"}
TARGET_CITIES = {"서울", "부산", "대구", "광주", "대전"}

REQUIRED_FIELDS = {
    "exmn_ymd",
    "item_cd",
    "item_nm",
    "vrty_cd",
    "vrty_nm",
    "grd_cd",
    "grd_nm",
    "sgg_cd",
    "sgg_nm",
    "mrkt_cd",
    "mrkt_nm",
    "unit",
    "unit_sz",
    "exmn_dd_prc",
    "exmn_dd_cnvs_prc",
}


def normalize_items(value):
    """단일 객체 또는 배열로 오는 item을 항상 리스트로 변환한다."""
    if value is None:
        return []

    if isinstance(value, list):
        return value

    if isinstance(value, dict):
        return [value]

    raise TypeError(f"예상하지 못한 item 타입: {type(value).__name__}")


def has_value(value):
    """API 필드에 실제 사용할 수 있는 값이 있는지 확인한다."""
    return value is not None and str(value).strip() not in {"", "-", "null", "None"}


def parse_price(value):
    """
    문자열 가격을 float으로 변환한다.

    예:
    12,500 -> 12500.0
    """
    if not has_value(value):
        return None

    text = str(value).strip().replace(",", "")

    try:
        return float(text)
    except ValueError:
        return None


def fetch_page(session, service_key, page_no):
    """
    중도매인 가격 API의 특정 페이지를 요청한다.

    요청 조건:
    - 조사일자 >= 20260820
    - 조사일자 <= 20260826
    - 페이지당 최대 1,000건
    - JSON 응답

    반환:
    - 응답 body
    - 현재 페이지의 가격 행
    """
    params = {
        "serviceKey": service_key,
        "pageNo": str(page_no),
        "numOfRows": str(PAGE_SIZE),
        "cond[exmn_ymd::GTE]": START_DATE,
        "cond[exmn_ymd::LTE]": END_DATE,
        "returnType": "JSON",
    }

    response = session.get(
        WHOLESALE_URL,
        params=params,
        timeout=60,
    )

    if response.status_code != 200:
        print("HTTP status:", response.status_code)
        print("API error response:")
        print(response.text[:3000])

        raise RuntimeError(f"{page_no}페이지 HTTP 요청 실패")

    payload = response.json()
    root = payload.get("response", payload)

    header = root.get("header", {})
    body = root.get("body", {})

    result_code = str(header.get("resultCode", ""))
    result_msg = header.get("resultMsg")

    if result_code not in {"0", "00", "INFO-0"}:
        print(
            json.dumps(
                payload,
                ensure_ascii=False,
                indent=2,
            )
        )

        raise RuntimeError(f"{page_no}페이지 API 실패: {result_code} / {result_msg}")

    items_container = body.get("items") or {}
    items = normalize_items(items_container.get("item"))

    return body, items


def load_retail_items():
    """
    기존에 저장한 소매가격 전체 원본을 읽는다.

    API 요청은 보내지 않고 로컬 JSON만 읽는다.
    """
    retail_path = Path("sample_data/retail_price_full_raw.json")

    if not retail_path.exists():
        raise FileNotFoundError(f"소매가격 전체 원본이 없습니다: {retail_path}")

    document = json.loads(retail_path.read_text(encoding="utf-8"))

    if isinstance(document, dict):
        items = document.get("items", [])
    elif isinstance(document, list):
        items = document
    else:
        items = []

    if not items:
        raise RuntimeError("소매가격 전체 원본에 item이 없습니다.")

    return items


def build_code_mapping(items):
    """
    품목명별 품목코드와 품종코드 목록을 만든다.

    반환 예:
    {
        "배추": {
            ("211", "01", "봄"),
            ("211", "02", "고랭지")
        }
    }
    """
    mapping = defaultdict(set)

    for row in items:
        item_name = str(row.get("item_nm", "")).strip()
        item_code = str(row.get("item_cd", "")).strip()
        variety_code = str(row.get("vrty_cd", "")).strip()
        variety_name = str(row.get("vrty_nm", "")).strip()

        if not item_name or not item_code:
            continue

        mapping[item_name].add(
            (
                item_code,
                variety_code,
                variety_name,
            )
        )

    return mapping


def main():
    service_key = os.getenv("PUBLIC_DATA_KEY")

    if not service_key:
        raise RuntimeError("PUBLIC_DATA_KEY가 없습니다. data-infra/.env를 확인하세요.")

    session = requests.Session()

    # 첫 페이지를 요청해 전체 건수를 확인한다.
    first_body, first_items = fetch_page(
        session=session,
        service_key=service_key,
        page_no=1,
    )

    total_count = int(first_body.get("totalCount", 0))
    total_pages = math.ceil(total_count / PAGE_SIZE)

    print("survey date range:", START_DATE, "~", END_DATE)
    print("totalCount:", total_count)
    print("total pages:", total_pages)

    all_wholesale_items = list(first_items)

    print(
        f"page 1/{total_pages}: {len(first_items)}건, 누적 {len(all_wholesale_items)}건"
    )

    # 나머지 전체 페이지를 요청한다.
    for page_no in range(2, total_pages + 1):
        _, page_items = fetch_page(
            session=session,
            service_key=service_key,
            page_no=page_no,
        )

        all_wholesale_items.extend(page_items)

        print(
            f"page {page_no}/{total_pages}: "
            f"{len(page_items)}건, "
            f"누적 {len(all_wholesale_items)}건"
        )

        time.sleep(0.1)

    print("received item count:", len(all_wholesale_items))

    if len(all_wholesale_items) != total_count:
        raise RuntimeError(
            "totalCount와 실제 수신 건수가 다릅니다: "
            f"{total_count} != {len(all_wholesale_items)}"
        )

    # 전체 원본을 UTF-8 JSON으로 저장한다.
    sample_dir = Path("sample_data")
    sample_dir.mkdir(parents=True, exist_ok=True)

    raw_path = sample_dir / "wholesale_price_full_raw.json"

    raw_document = {
        "request": {
            "url": WHOLESALE_URL,
            "start_date": START_DATE,
            "end_date": END_DATE,
            "page_size": PAGE_SIZE,
        },
        "total_count": total_count,
        "items": all_wholesale_items,
    }

    with raw_path.open("w", encoding="utf-8") as file:
        json.dump(
            raw_document,
            file,
            ensure_ascii=False,
            indent=2,
        )

    # 전체 행의 필수 스키마를 검사한다.
    rows_with_missing_fields = []

    for index, row in enumerate(all_wholesale_items):
        missing_fields = sorted(REQUIRED_FIELDS - set(row.keys()))

        if missing_fields:
            rows_with_missing_fields.append(
                {
                    "row_index": index,
                    "missing_fields": missing_fields,
                }
            )

    item_names = {
        str(row.get("item_nm", "")).strip()
        for row in all_wholesale_items
        if has_value(row.get("item_nm"))
    }

    city_names = {
        str(row.get("sgg_nm", "")).strip()
        for row in all_wholesale_items
        if has_value(row.get("sgg_nm"))
    }

    grade_names = {
        str(row.get("grd_nm", "")).strip()
        for row in all_wholesale_items
        if has_value(row.get("grd_nm"))
    }

    found_items = sorted(TARGET_ITEMS & item_names)
    missing_items = sorted(TARGET_ITEMS - item_names)

    found_cities = sorted(TARGET_CITIES & city_names)
    missing_cities = sorted(TARGET_CITIES - city_names)

    valid_kg_price_count = sum(
        1
        for row in all_wholesale_items
        if parse_price(row.get("exmn_dd_cnvs_prc")) is not None
    )

    print()
    print("--- Wholesale target coverage ---")
    print("distinct item count:", len(item_names))
    print("target items found:", found_items)
    print("target items missing:", missing_items)

    print("distinct city count:", len(city_names))
    print("target cities found:", found_cities)
    print("target cities missing:", missing_cities)

    print("grade names:", sorted(grade_names))
    print(
        "rows with missing required fields:",
        len(rows_with_missing_fields),
    )
    print(
        "rows with valid kg price:",
        valid_kg_price_count,
    )

    # 상품 등급의 품목×지역 커버리지를 검사한다.
    found_item_city_pairs = set()

    for row in all_wholesale_items:
        item_name = str(row.get("item_nm", "")).strip()
        city_name = str(row.get("sgg_nm", "")).strip()
        grade_name = str(row.get("grd_nm", "")).strip()
        kg_price = parse_price(row.get("exmn_dd_cnvs_prc"))

        if item_name not in TARGET_ITEMS:
            continue

        if city_name not in TARGET_CITIES:
            continue

        if grade_name != "상품":
            continue

        if kg_price is None:
            continue

        found_item_city_pairs.add((item_name, city_name))

    expected_pairs = {
        (item_name, city_name)
        for item_name in TARGET_ITEMS
        for city_name in TARGET_CITIES
    }

    missing_pairs = sorted(expected_pairs - found_item_city_pairs)

    print()
    print(
        "found target item-city pairs:",
        len(found_item_city_pairs),
        "/ 25",
    )
    print(
        "missing target item-city pairs:",
        missing_pairs,
    )

    # 일별·품목·품종·지역별 시장 평균을 계산한다.
    daily_prices = defaultdict(list)

    for row in all_wholesale_items:
        if str(row.get("grd_nm", "")).strip() != "상품":
            continue

        kg_price = parse_price(row.get("exmn_dd_cnvs_prc"))

        if kg_price is None:
            continue

        group_key = (
            str(row.get("exmn_ymd", "")).strip(),
            str(row.get("item_cd", "")).strip(),
            str(row.get("item_nm", "")).strip(),
            str(row.get("vrty_cd", "")).strip(),
            str(row.get("vrty_nm", "")).strip(),
            str(row.get("sgg_cd", "")).strip(),
            str(row.get("sgg_nm", "")).strip(),
        )

        daily_prices[group_key].append(kg_price)

    daily_means = {}

    for group_key, prices in daily_prices.items():
        daily_means[group_key] = sum(prices) / len(prices)

    print()
    print("--- Daily wholesale_price_mean samples ---")
    print("daily mean group count:", len(daily_means))

    printed_count = 0

    for group_key in sorted(daily_means):
        (
            survey_date,
            item_code,
            item_name,
            variety_code,
            variety_name,
            city_code,
            city_name,
        ) = group_key

        if item_name not in TARGET_ITEMS:
            continue

        if city_name not in TARGET_CITIES:
            continue

        print(
            f"{survey_date} / "
            f"{item_name}({item_code}) / "
            f"{variety_name}({variety_code}) / "
            f"{city_name}({city_code}) / "
            f"wholesale_price_mean="
            f"{daily_means[group_key]:.2f}원/kg"
        )

        printed_count += 1

        if printed_count >= 20:
            break

    # 이전에 저장한 소매가격 코드와 도매가격 코드를 비교한다.
    retail_items = load_retail_items()

    retail_mapping = build_code_mapping(retail_items)
    wholesale_mapping = build_code_mapping(all_wholesale_items)

    mapping_failures = []

    print()
    print("--- Retail/wholesale code mapping ---")

    for item_name in sorted(TARGET_ITEMS):
        retail_codes = retail_mapping.get(item_name, set())
        wholesale_codes = wholesale_mapping.get(
            item_name,
            set(),
        )

        retail_item_codes = {item_code for item_code, _, _ in retail_codes}

        wholesale_item_codes = {item_code for item_code, _, _ in wholesale_codes}

        common_item_codes = retail_item_codes & wholesale_item_codes

        retail_varieties = {
            (item_code, variety_code, variety_name)
            for item_code, variety_code, variety_name in retail_codes
        }

        wholesale_varieties = {
            (item_code, variety_code, variety_name)
            for item_code, variety_code, variety_name in wholesale_codes
        }

        common_varieties = sorted(retail_varieties & wholesale_varieties)

        print()
        print("item:", item_name)
        print(
            "retail item codes:",
            sorted(retail_item_codes),
        )
        print(
            "wholesale item codes:",
            sorted(wholesale_item_codes),
        )
        print(
            "common item codes:",
            sorted(common_item_codes),
        )
        print(
            "common varieties:",
            common_varieties,
        )

        # 양쪽 데이터에 품목이 있는데 공통 코드가 없으면 매핑 실패
        if retail_codes and wholesale_codes:
            if not common_item_codes:
                mapping_failures.append(item_name)

    if rows_with_missing_fields:
        raise RuntimeError("필수 필드가 누락된 도매가격 행이 있습니다.")

    if valid_kg_price_count == 0:
        raise RuntimeError("사용 가능한 kg 환산가격이 없습니다.")

    if "상품" not in grade_names:
        raise RuntimeError("상품 등급이 존재하지 않습니다.")

    if mapping_failures:
        raise RuntimeError(
            f"소매·도매 공통 품목코드를 찾지 못했습니다: {mapping_failures}"
        )

    print()
    print("PASS: 중도매인 가격 전체 페이지와 일별 평균 생성 가능성을 확인했습니다.")
    print("PASS: 소매·도매 공통 품목코드 매핑을 확인했습니다.")

    if missing_items or missing_pairs:
        print(
            "COVERAGE INCOMPLETE: 딸기처럼 현재 기간에 "
            "없는 품목은 계절 기간으로 추가 검증해야 합니다."
        )
    else:
        print("PASS: 5개 품목과 5개 지역 조합을 모두 확인했습니다.")

    print("raw sample:", raw_path.resolve())


if __name__ == "__main__":
    main()
