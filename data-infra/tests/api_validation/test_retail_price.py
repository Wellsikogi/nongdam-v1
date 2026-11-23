import json
import os
from pathlib import Path

import requests

RETAIL_URL = "https://apis.data.go.kr/B552845/periodRetail/price"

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
    "unit",  # 단위
    "unit_sz",  # 단위크기
    "mrkt_cd",  # 시장코드
    "mrkt_nm",  # 시장명
    "exmn_dd_prc",  # 조사일가격
    "exmn_dd_cnvs_prc",  # kg 환산가격
}


def normalize_items(value):
    if value is None:
        return []

    if isinstance(value, list):
        return value

    if isinstance(value, dict):
        return [value]

    raise TypeError(f"예상하지 못한 item 타입: {type(value).__name__}")


def has_value(value):
    return value is not None and str(value).strip() not in {"", "-", "null", "None"}


def main():
    service_key = os.getenv("PUBLIC_DATA_KEY")

    if not service_key:
        raise RuntimeError("PUBLIC_DATA_KEY가 없습니다. data-infra/.env를 확인하세요.")

    params = {
        "serviceKey": service_key,
        "pageNo": "1",
        "numOfRows": "1000",
        # 시작일 이상
        "cond[exmn_ymd::GTE]": START_DATE,
        # 종료일 이하
        "cond[exmn_ymd::LTE]": END_DATE,
        "returnType": "JSON",
    }

    response = requests.get(
        RETAIL_URL,
        params=params,
        timeout=60,
    )

    print("HTTP status:", response.status_code)
    print("Content-Type:", response.headers.get("Content-Type"))

    response.raise_for_status()

    try:
        payload = response.json()
    except requests.exceptions.JSONDecodeError:
        print("JSON이 아닌 응답입니다:")
        print(response.text[:3000])
        raise

    sample_dir = Path("sample_data")
    sample_dir.mkdir(parents=True, exist_ok=True)

    raw_path = sample_dir / "retail_price_raw.json"
    raw_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # 일부 공공 API는 {"response": {...}} 구조를 사용하므로 함께 대응
    root = payload.get("response", payload)

    header = root.get("header", {})
    body = root.get("body", {})

    result_code = str(header.get("resultCode", ""))
    result_msg = header.get("resultMsg")

    print("API resultCode:", result_code)
    print("API resultMsg:", result_msg)

    if result_code not in {"00", "0", "INFO-0"}:
        print("API error response:")
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        raise RuntimeError(f"API 요청 실패: {result_code} / {result_msg}")

    items_container = body.get("items") or {}
    items = normalize_items(items_container.get("item"))

    print("totalCount:", body.get("totalCount"))
    print("item count:", len(items))

    if not items:
        raise RuntimeError("조회된 소매가격 데이터가 없습니다.")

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

    market_names = {
        str(row.get("mrkt_nm", "")).strip()
        for row in items
        if has_value(row.get("mrkt_nm"))
    }

    found_items = sorted(TARGET_ITEMS & item_names)
    missing_target_items = sorted(TARGET_ITEMS - item_names)

    # 시군구명이 "서울", "서울특별시", "서울 중구"처럼 제공될 가능성까지 확인
    found_cities = sorted(
        city
        for city in TARGET_CITIES
        if any(city in api_city for api_city in city_names)
    )
    missing_target_cities = sorted(TARGET_CITIES - set(found_cities))

    kg_price_count = sum(1 for row in items if has_value(row.get("exmn_dd_cnvs_prc")))

    variety_count = sum(
        1
        for row in items
        if has_value(row.get("vrty_cd")) and has_value(row.get("vrty_nm"))
    )

    print("sample fields:", sample_fields)
    print("missing required fields:", missing_fields)
    print("survey date range:", START_DATE, "~", END_DATE)

    print("distinct item count:", len(item_names))
    print("sample item names:", sorted(item_names)[:30])

    print("distinct city count:", len(city_names))
    print("city names:", sorted(city_names))

    print("grade names:", sorted(grade_names))
    print("market count:", len(market_names))

    print("target items found in first page:", found_items)
    print("target items missing in first page:", missing_target_items)

    print("target cities found in first page:", found_cities)
    print("target cities missing in first page:", missing_target_cities)

    print("rows with variety:", variety_count)
    print("rows with kg converted price:", kg_price_count)

    if missing_fields:
        raise RuntimeError(f"필수 필드가 없습니다: {missing_fields}")

    if variety_count == 0:
        raise RuntimeError("품종코드와 품종명이 포함된 행이 없습니다.")

    if kg_price_count == 0:
        raise RuntimeError("kg 환산가격이 포함된 행이 없습니다.")

    print("PASS: 기간별 소매가격 API 응답과 기본 스키마를 확인했습니다.")
    print("주의: 첫 페이지에서 안 나온 품목·지역은 아직 미존재로 판단하지 않습니다.")
    print("raw sample:", raw_path.resolve())


if __name__ == "__main__":
    main()
