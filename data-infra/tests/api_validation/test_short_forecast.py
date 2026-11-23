import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from dotenv import load_dotenv

DATA_INFRA_DIR = Path(__file__).resolve().parents[2]
SAMPLE_DIR = DATA_INFRA_DIR / "sample_data"

load_dotenv(DATA_INFRA_DIR / ".env")

service_key = os.getenv("PUBLIC_DATA_KEY", "").strip()

if not service_key:
    raise RuntimeError("data-infra/.env에 PUBLIC_DATA_KEY가 없습니다.")

url = "https://apis.data.go.kr/1360000/VilageFcstInfoService_2.0/getVilageFcst"

expected_url = "https://apis.data.go.kr/1360000/VilageFcstInfoService_2.0/getVilageFcst"

if url != expected_url:
    raise ValueError(
        f"API URL이 공식 명세와 다릅니다.\nexpected: {expected_url}\nactual:   {url}"
    )


def get_latest_base_datetime() -> tuple[str, str]:
    # API 생성 지연을 고려하여 현재 시각보다 20분 이전 기준
    now = datetime.now(ZoneInfo("Asia/Seoul")) - timedelta(minutes=20)
    base_hours = [2, 5, 8, 11, 14, 17, 20, 23]

    available_hours = [hour for hour in base_hours if hour <= now.hour]

    if available_hours:
        base_hour = max(available_hours)
        base_date = now.strftime("%Y%m%d")
    else:
        previous_day = now - timedelta(days=1)
        base_hour = 23
        base_date = previous_day.strftime("%Y%m%d")

    return base_date, f"{base_hour:02d}00"


base_date, base_time = get_latest_base_datetime()

print(f"base_date: {base_date}")
print(f"base_time: {base_time}")

params = {
    "ServiceKey": service_key,
    "pageNo": 1,
    "numOfRows": 1000,
    "dataType": "JSON",
    "base_date": base_date,
    "base_time": base_time,
    "nx": 60,
    "ny": 127,
}

response = requests.get(url, params=params, timeout=30)

print(f"HTTP status: {response.status_code}")
print(f"Content-Type: {response.headers.get('Content-Type')}")

if not response.ok:
    error_body = response.text.replace(service_key, "***")
    print("API error response:")
    print(error_body[:1000])
    raise SystemExit(1)

try:
    payload = response.json()
except requests.exceptions.JSONDecodeError:
    print(response.text[:1000])
    raise RuntimeError("단기예보 응답이 JSON 형식이 아닙니다.") from None

SAMPLE_DIR.mkdir(parents=True, exist_ok=True)

output_path = SAMPLE_DIR / "short_forecast_raw.json"
output_path.write_text(
    json.dumps(payload, ensure_ascii=False, indent=2),
    encoding="utf-8",
)

header = payload.get("response", {}).get("header", {})
result_code = str(header.get("resultCode", ""))
result_message = header.get("resultMsg")

print(f"API resultCode: {result_code}")
print(f"API resultMsg: {result_message}")

if result_code not in {"00", "0"}:
    raise RuntimeError(f"API 업무 오류: {result_code} / {result_message}")

items_node = payload.get("response", {}).get("body", {}).get("items", {})

items = items_node.get("item", []) if isinstance(items_node, dict) else []

if isinstance(items, dict):
    items = [items]

if not items:
    raise RuntimeError("단기예보 데이터가 없습니다.")

required_fields = {
    "baseDate",
    "baseTime",
    "fcstDate",
    "fcstTime",
    "category",
    "fcstValue",
    "nx",
    "ny",
}

actual_fields = set(items[0].keys())
missing_fields = required_fields - actual_fields

categories = {item.get("category") for item in items}

required_categories = {"TMP", "TMN", "TMX", "PCP"}
missing_categories = required_categories - categories

base_day = datetime.strptime(base_date, "%Y%m%d").date()

required_forecast_dates = {
    (base_day + timedelta(days=day)).strftime("%Y%m%d") for day in range(1, 4)
}

actual_forecast_dates = {item.get("fcstDate") for item in items}

missing_forecast_dates = required_forecast_dates - actual_forecast_dates

issued_at = f"{base_date} {base_time}"
valid_datetimes = {f"{item.get('fcstDate')} {item.get('fcstTime')}" for item in items}

print(f"item count: {len(items)}")
print(f"forecast issued at: {issued_at}")
print(f"forecast valid datetime count: {len(valid_datetimes)}")
print(f"missing fields: {sorted(missing_fields)}")
print(f"missing categories: {sorted(missing_categories)}")
print(f"missing D+1~D+3 dates: {sorted(missing_forecast_dates)}")

if missing_fields:
    raise RuntimeError("단기예보 필수 필드가 누락되었습니다.")

if missing_categories:
    raise RuntimeError("단기예보 필수 카테고리가 누락되었습니다.")

if missing_forecast_dates:
    raise RuntimeError("D+1~D+3 예보 중 일부가 누락되었습니다.")

print("PASS: 단기예보 필드와 D+1~D+3 데이터를 확인했습니다.")
print(f"raw sample: {output_path}")
