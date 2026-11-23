"""
기간별 소매가격 전체 페이지 검증

[API 요청]
GET https://apis.data.go.kr/B552845/periodRetail/price

- 20260820 이상, 20260826 이하의 소매가격을 요청한다.
- 한 페이지에 최대 1,000건을 요청한다.
- pageNo를 1부터 마지막 페이지까지 증가시키며 전체 데이터를 받는다.

[API 응답]
각 행에서 다음 정보를 받는다.

- 조사일자: exmn_ymd
- 품목: item_cd, item_nm
- 품종: vrty_cd, vrty_nm
- 등급: grd_cd, grd_nm
- 지역: sgg_cd, sgg_nm
- 시장: mrkt_cd, mrkt_nm
- 조사 가격: exmn_dd_prc
- kg 환산가격: exmn_dd_cnvs_prc

[검증 목표]
- 배추, 양파, 쌀, 사과, 딸기 존재 여부
- 서울, 부산, 대구, 광주, 대전 존재 여부
- 상품 등급 존재 여부
- kg 환산가격이 숫자로 변환 가능한지 확인
- 품목과 지역별 평균 소매가격을 계산할 수 있는지 확인
"""

import json
import math
import os
import time
from collections import defaultdict
from pathlib import Path

import requests

RETAIL_URL = "https://apis.data.go.kr/B552845/periodRetail/price"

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
    """응답의 item이 단일 객체 또는 배열인 경우 모두 리스트로 변환한다."""
    if value is None:
        return []

    if isinstance(value, list):
        return value

    if isinstance(value, dict):
        return [value]

    raise TypeError(f"예상하지 못한 item 타입: {type(value).__name__}")


def parse_price(value):
    """
    '12,345', '12345.5' 형태의 가격을 실수로 변환한다.

    빈 문자열, '-', null처럼 가격으로 사용할 수 없는 값은 None으로 반환한다.
    """
    if value is None:
        return None

    text = str(value).strip().replace(",", "")

    if text in {"", "-", "null", "None"}:
        return None

    try:
        return float(text)
    except ValueError:
        return None


def fetch_page(session, service_key, page_no):
    """
    소매가격 API의 특정 페이지를 요청한다.

    요청:
    - 조사일자 >= START_DATE
    - 조사일자 <= END_DATE
    - pageNo = 현재 페이지
    - numOfRows = 1000
    - JSON 응답

    반환:
    - 응답 전체 JSON
    - body
    - 현재 페이지의 소매가격 item 목록
    """
    params = {
        "serviceKey": service_key,
        "pageNo": str(page_no),
        "numOfRows": str(PAGE_SIZE),
        # 조사일자가 시작일보다 크거나 같은 데이터
        "cond[exmn_ymd::GTE]": START_DATE,
        # 조사일자가 종료일보다 작거나 같은 데이터
        "cond[exmn_ymd::LTE]": END_DATE,
        # JSON 형식으로 응답받기
        "returnType": "JSON",
    }

    response = session.get(
        RETAIL_URL,
        params=params,
        timeout=60,
    )

    response.raise_for_status()

    try:
        payload = response.json()
    except requests.exceptions.JSONDecodeError:
        print("JSON이 아닌 응답입니다:")
        print(response.text[:3000])
        raise

    root = payload.get("response", payload)
    header = root.get("header", {})
    body = root.get("body", {})

    result_code = str(header.get("resultCode", ""))
    result_msg = header.get("resultMsg")

    if result_code not in {"0", "00", "INFO-0"}:
        print("API error response:")
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        raise RuntimeError(
            f"{page_no}페이지 API 요청 실패: {result_code} / {result_msg}"
        )

    items_container = body.get("items") or {}
    items = normalize_items(items_container.get("item"))

    return payload, body, items


def main():
    service_key = os.getenv("PUBLIC_DATA_KEY")

    if not service_key:
        raise RuntimeError("PUBLIC_DATA_KEY가 없습니다. data-infra/.env를 확인하세요.")

    session = requests.Session()

    # 첫 페이지를 요청해서 전체 데이터 수와 전체 페이지 수를 확인한다.
    first_payload, first_body, first_items = fetch_page(
        session=session,
        service_key=service_key,
        page_no=1,
    )

    total_count = int(first_body.get("totalCount", 0))
    total_pages = math.ceil(total_count / PAGE_SIZE)

    print("HTTP/API status: 정상")
    print("survey date range:", START_DATE, "~", END_DATE)
    print("totalCount:", total_count)
    print("page size:", PAGE_SIZE)
    print("total pages:", total_pages)
    print("page 1 item count:", len(first_items))

    if total_count == 0:
        raise RuntimeError("조회된 소매가격 데이터가 없습니다.")

    all_items = list(first_items)

    # 2페이지부터 마지막 페이지까지 순서대로 요청한다.
    for page_no in range(2, total_pages + 1):
        _, _, page_items = fetch_page(
            session=session,
            service_key=service_key,
            page_no=page_no,
        )

        all_items.extend(page_items)

        print(
            f"page {page_no}/{total_pages}: "
            f"{len(page_items)}건, "
            f"누적 {len(all_items)}건"
        )

        # 공공 API 초당 요청 제한을 피하기 위한 짧은 간격
        time.sleep(0.1)

    print("received item count:", len(all_items))
    print("expected item count:", total_count)

    if len(all_items) != total_count:
        print(
            "WARNING: totalCount와 실제 수신 건수가 다릅니다:",
            total_count,
            len(all_items),
        )

    # 전체 원본 응답 행을 UTF-8 JSON으로 저장한다.
    sample_dir = Path("sample_data")
    sample_dir.mkdir(parents=True, exist_ok=True)

    raw_path = sample_dir / "retail_price_full_raw.json"

    raw_document = {
        "request": {
            "url": RETAIL_URL,
            "start_date": START_DATE,
            "end_date": END_DATE,
            "page_size": PAGE_SIZE,
        },
        "total_count": total_count,
        "items": all_items,
    }

    with raw_path.open("w", encoding="utf-8") as file:
        json.dump(
            raw_document,
            file,
            ensure_ascii=False,
            indent=2,
        )

    # 모든 응답 행에 필수 필드가 있는지 확인한다.
    rows_with_missing_fields = []

    for index, row in enumerate(all_items):
        missing = sorted(REQUIRED_FIELDS - set(row.keys()))

        if missing:
            rows_with_missing_fields.append(
                {
                    "row_index": index,
                    "missing_fields": missing,
                }
            )

    item_names = {
        str(row.get("item_nm", "")).strip()
        for row in all_items
        if str(row.get("item_nm", "")).strip()
    }

    city_names = {
        str(row.get("sgg_nm", "")).strip()
        for row in all_items
        if str(row.get("sgg_nm", "")).strip()
    }

    grade_names = {
        str(row.get("grd_nm", "")).strip()
        for row in all_items
        if str(row.get("grd_nm", "")).strip()
    }

    found_items = sorted(TARGET_ITEMS & item_names)
    missing_items = sorted(TARGET_ITEMS - item_names)

    found_cities = sorted(TARGET_CITIES & city_names)
    missing_cities = sorted(TARGET_CITIES - city_names)

    # kg 환산가격이 숫자로 변환 가능한 행의 수를 확인한다.
    valid_kg_price_count = 0
    invalid_kg_price_count = 0

    for row in all_items:
        price = parse_price(row.get("exmn_dd_cnvs_prc"))

        if price is None:
            invalid_kg_price_count += 1
        else:
            valid_kg_price_count += 1

    # 상품 등급만 사용해서 품목×지역별 kg 환산가격을 모은다.
    prices_by_item_city = defaultdict(list)

    for row in all_items:
        item_name = str(row.get("item_nm", "")).strip()
        city_name = str(row.get("sgg_nm", "")).strip()
        grade_name = str(row.get("grd_nm", "")).strip()

        if item_name not in TARGET_ITEMS:
            continue

        if city_name not in TARGET_CITIES:
            continue

        if grade_name != "상품":
            continue

        kg_price = parse_price(row.get("exmn_dd_cnvs_prc"))

        if kg_price is None:
            continue

        prices_by_item_city[(item_name, city_name)].append(kg_price)

    expected_pairs = {
        (item_name, city_name)
        for item_name in TARGET_ITEMS
        for city_name in TARGET_CITIES
    }

    found_pairs = set(prices_by_item_city.keys())
    missing_pairs = sorted(expected_pairs - found_pairs)

    print()
    print("--- Schema validation ---")
    print("rows with missing required fields:", len(rows_with_missing_fields))
    print("valid kg price rows:", valid_kg_price_count)
    print("invalid kg price rows:", invalid_kg_price_count)

    print()
    print("--- Target coverage ---")
    print("all distinct item count:", len(item_names))
    print("target items found:", found_items)
    print("target items missing:", missing_items)

    print("all distinct city count:", len(city_names))
    print("target cities found:", found_cities)
    print("target cities missing:", missing_cities)

    print("grade names:", sorted(grade_names))

    print()
    print("--- retail_price_mean examples ---")

    for item_name, city_name in sorted(found_pairs):
        prices = prices_by_item_city[(item_name, city_name)]
        retail_price_mean = sum(prices) / len(prices)

        print(
            f"{item_name} / {city_name}: "
            f"rows={len(prices)}, "
            f"retail_price_mean={retail_price_mean:.2f}"
        )

    print()
    print("found target item-city pairs:", len(found_pairs), "/ 25")
    print("missing target item-city pairs:", missing_pairs)

    if rows_with_missing_fields:
        raise RuntimeError("필수 필드가 누락된 응답 행이 있습니다.")

    if valid_kg_price_count == 0:
        raise RuntimeError("숫자로 사용할 수 있는 kg 환산가격이 없습니다.")

    print()
    print("PASS: 소매가격 전체 페이지와 필수 스키마를 확인했습니다.")

    if missing_items or missing_cities or missing_pairs:
        print(
            "COVERAGE INCOMPLETE: 최근 7일에 없는 품목 또는 "
            "품목·지역 조합은 계절이 다른 과거 기간으로 추가 검증해야 합니다."
        )
    else:
        print("PASS: 5개 품목, 5개 지역, 상품 등급의 25개 조합을 모두 확인했습니다.")

    print("raw sample:", raw_path.resolve())


if __name__ == "__main__":
    main()
