"""
기간별 중도매인 판매가격 API 1차 검증

[요청 내용]
GET https://apis.data.go.kr/B552845/periodWholesale/price

- 조회 기간: 2026-08-20 ~ 2026-08-26
- 첫 번째 페이지
- 최대 1,000건
- JSON 형식

[받아오는 데이터]
- 조사일자
- 품목 및 품종
- 등급
- 지역 및 시장
- 원래 조사된 판매가격
- kg 환산가격

[검증 목표]
- API 인증 및 호출 성공 여부
- 필수 필드 존재 여부
- 품종 및 상품 등급 존재 여부
- kg 환산가격을 이용한 wholesale_price_mean 생성 가능 여부
- 배추, 양파, 쌀, 사과, 딸기 존재 여부
- 서울, 부산, 대구, 광주, 대전 존재 여부

주의:
이 API의 가격은 도매시장 경매 낙찰가격이 아니라
중도매인이 판매하는 가격이다.
"""

import json
import os
from collections import defaultdict
from pathlib import Path

import requests

WHOLESALE_URL = "https://apis.data.go.kr/B552845/periodWholesale/price"

START_DATE = "20260820"
END_DATE = "20260826"

TARGET_ITEMS = {"배추", "양파", "쌀", "사과", "딸기"}
TARGET_CITIES = {"서울", "부산", "대구", "광주", "대전"}

REQUIRED_FIELDS = {
    "exmn_ymd",  # 조사일자
    "item_cd",  # 품목코드
    "item_nm",  # 품목명
    "vrty_cd",  # 품종코드
    "vrty_nm",  # 품종명
    "grd_cd",  # 등급코드
    "grd_nm",  # 등급명
    "sgg_cd",  # 시군구코드
    "sgg_nm",  # 시군구명
    "unit",  # 조사 단위
    "unit_sz",  # 단위 크기
    "mrkt_cd",  # 시장코드
    "mrkt_nm",  # 시장명
    "exmn_dd_prc",  # 원래 조사된 가격
    "exmn_dd_cnvs_prc",  # kg 환산가격
}


def normalize_items(value):
    """
    API의 item 응답을 항상 리스트로 변환한다.

    여러 건이면 list, 한 건이면 dict로 올 수 있는 경우에 대응한다.
    """
    if value is None:
        return []

    if isinstance(value, list):
        return value

    if isinstance(value, dict):
        return [value]

    raise TypeError(f"예상하지 못한 item 타입: {type(value).__name__}")


def has_value(value):
    """필드에 실제 사용할 수 있는 값이 있는지 확인한다."""
    return value is not None and str(value).strip() not in {"", "-", "null", "None"}


def parse_price(value):
    """
    API 가격을 숫자로 변환한다.

    예:
    '12,500' -> 12500.0
    '3500.5' -> 3500.5
    """
    if not has_value(value):
        return None

    text = str(value).strip().replace(",", "")

    try:
        return float(text)
    except ValueError:
        return None


def main():
    service_key = os.getenv("PUBLIC_DATA_KEY")

    if not service_key:
        raise RuntimeError("PUBLIC_DATA_KEY가 없습니다. data-infra/.env를 확인하세요.")

    # 요청 파라미터
    #
    # GTE: 조사일자가 시작일보다 크거나 같음
    # LTE: 조사일자가 종료일보다 작거나 같음
    params = {
        "serviceKey": service_key,
        "pageNo": "1",
        "numOfRows": "1000",
        "cond[exmn_ymd::GTE]": START_DATE,
        "cond[exmn_ymd::LTE]": END_DATE,
        "returnType": "JSON",
    }

    response = requests.get(
        WHOLESALE_URL,
        params=params,
        timeout=60,
    )

    print("HTTP status:", response.status_code)
    print(
        "Content-Type:",
        response.headers.get("Content-Type"),
    )

    response.raise_for_status()

    try:
        payload = response.json()
    except requests.exceptions.JSONDecodeError:
        print("JSON이 아닌 응답입니다:")
        print(response.text[:3000])
        raise

    # 원본 응답을 UTF-8 JSON으로 저장한다.
    sample_dir = Path("sample_data")
    sample_dir.mkdir(parents=True, exist_ok=True)

    raw_path = sample_dir / "wholesale_price_raw.json"
    raw_path.write_text(
        json.dumps(
            payload,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    # API에 따라 response로 한 번 감싸질 가능성에도 대응한다.
    root = payload.get("response", payload)

    header = root.get("header", {})
    body = root.get("body", {})

    result_code = str(header.get("resultCode", ""))
    result_msg = header.get("resultMsg")

    print("API resultCode:", result_code)
    print("API resultMsg:", result_msg)

    if result_code not in {"0", "00", "INFO-0"}:
        print("API error response:")
        print(
            json.dumps(
                payload,
                ensure_ascii=False,
                indent=2,
            )
        )

        raise RuntimeError(f"API 요청 실패: {result_code} / {result_msg}")

    items_container = body.get("items") or {}
    items = normalize_items(items_container.get("item"))

    print("totalCount:", body.get("totalCount"))
    print("item count:", len(items))

    if not items:
        raise RuntimeError("조회된 중도매인 가격 데이터가 없습니다.")

    sample_fields = sorted(items[0].keys())
    missing_fields = sorted(REQUIRED_FIELDS - set(items[0].keys()))

    item_names = {
        str(row.get("item_nm", "")).strip()
        for row in items
        if has_value(row.get("item_nm"))
    }

    city_names = {
        str(row.get("sgg_nm", "")).strip()
        for row in items
        if has_value(row.get("sgg_nm"))
    }

    grade_names = {
        str(row.get("grd_nm", "")).strip()
        for row in items
        if has_value(row.get("grd_nm"))
    }

    found_items = sorted(TARGET_ITEMS & item_names)
    missing_target_items = sorted(TARGET_ITEMS - item_names)

    found_cities = sorted(TARGET_CITIES & city_names)
    missing_target_cities = sorted(TARGET_CITIES - city_names)

    variety_count = sum(
        1
        for row in items
        if has_value(row.get("vrty_cd")) and has_value(row.get("vrty_nm"))
    )

    valid_kg_price_count = sum(
        1 for row in items if parse_price(row.get("exmn_dd_cnvs_prc")) is not None
    )

    print("sample fields:", sample_fields)
    print("missing required fields:", missing_fields)
    print(
        "survey date range:",
        START_DATE,
        "~",
        END_DATE,
    )

    print("distinct item count:", len(item_names))
    print(
        "sample item names:",
        sorted(item_names)[:30],
    )

    print("distinct city count:", len(city_names))
    print("city names:", sorted(city_names))
    print("grade names:", sorted(grade_names))

    print(
        "target items found in first page:",
        found_items,
    )
    print(
        "target items missing in first page:",
        missing_target_items,
    )

    print(
        "target cities found in first page:",
        found_cities,
    )
    print(
        "target cities missing in first page:",
        missing_target_cities,
    )

    print("rows with variety:", variety_count)
    print(
        "rows with valid kg price:",
        valid_kg_price_count,
    )

    # 원래 가격과 kg 환산가격의 차이를 확인한다.
    print()
    print("--- Price unit samples ---")

    for row in items[:10]:
        print(
            f"{row.get('item_nm')} / "
            f"{row.get('vrty_nm')} / "
            f"{row.get('sgg_nm')} / "
            f"original={row.get('exmn_dd_prc')}원 "
            f"per {row.get('unit_sz')}{row.get('unit')} / "
            f"converted={row.get('exmn_dd_cnvs_prc')}원/kg"
        )

    # 첫 페이지 안에서 확인 가능한 상품 등급의 평균을 계산한다.
    prices_by_item_city = defaultdict(list)

    for row in items:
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

    print()
    print("--- wholesale_price_mean examples ---")

    for item_name, city_name in sorted(prices_by_item_city):
        prices = prices_by_item_city[(item_name, city_name)]

        wholesale_price_mean = sum(prices) / len(prices)

        print(
            f"{item_name} / {city_name}: "
            f"rows={len(prices)}, "
            f"wholesale_price_mean="
            f"{wholesale_price_mean:.2f}원/kg"
        )

    if missing_fields:
        raise RuntimeError(f"필수 필드가 없습니다: {missing_fields}")

    if variety_count == 0:
        raise RuntimeError("품목의 품종을 구분할 수 없습니다.")

    if valid_kg_price_count == 0:
        raise RuntimeError("숫자로 사용할 수 있는 kg 환산가격이 없습니다.")

    if "상품" not in grade_names:
        raise RuntimeError("상품 등급이 존재하지 않습니다.")

    print()
    print("PASS: 기간별 중도매인 가격 API 응답과 기본 스키마를 확인했습니다.")
    print("주의: 첫 페이지에 없는 품목·지역은 전체 데이터에 없다고 판단하지 않습니다.")
    print("raw sample:", raw_path.resolve())


if __name__ == "__main__":
    main()
