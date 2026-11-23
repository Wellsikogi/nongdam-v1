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

api_key = os.getenv("KMA_API_KEY", "").strip()

if not api_key:
    raise RuntimeError("data-infra/.env에 KMA_API_KEY가 없습니다.")

url = "https://apihub.kma.go.kr/api/typ02/openApi/MidFcstInfoService/getMidTa"

expected_url = "https://apihub.kma.go.kr/api/typ02/openApi/MidFcstInfoService/getMidTa"

if url != expected_url:
    raise ValueError(
        f"API URL이 명세와 다릅니다.\nexpected: {expected_url}\nactual:   {url}"
    )


def get_latest_tmfc() -> str:
    # 중기예보 발표 시각은 06시와 18시
    # API 반영 지연을 고려하여 20분 이전을 기준으로 선택
    now = datetime.now(ZoneInfo("Asia/Seoul")) - timedelta(minutes=20)

    if now.hour >= 18:
        return now.strftime("%Y%m%d") + "1800"

    if now.hour >= 6:
        return now.strftime("%Y%m%d") + "0600"

    previous_day = now - timedelta(days=1)
    return previous_day.strftime("%Y%m%d") + "1800"


tm_fc = get_latest_tmfc()

print(f"tmFc: {tm_fc}")

params = {
    "pageNo": 1,
    "numOfRows": 10,
    "dataType": "JSON",
    "regId": "11B10101",
    "tmFc": tm_fc,
    "authKey": api_key,
}

response = requests.get(url, params=params, timeout=30)

print(f"HTTP status: {response.status_code}")
print(f"Content-Type: {response.headers.get('Content-Type')}")

if not response.ok:
    error_body = response.text.replace(api_key, "***")
    print("API error response:")
    print(error_body[:1000])
    raise SystemExit(1)

try:
    payload = response.json()
except requests.exceptions.JSONDecodeError:
    print(response.text[:1000])
    raise RuntimeError("중기기온 응답이 JSON 형식이 아닙니다.") from None

SAMPLE_DIR.mkdir(parents=True, exist_ok=True)

output_path = SAMPLE_DIR / "mid_temp_raw.json"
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
    raise RuntimeError("중기기온 데이터가 없습니다.")

item = items[0]

required_fields = {
    field for day in range(4, 8) for field in (f"taMin{day}", f"taMax{day}")
}

actual_fields = set(item.keys())
missing_fields = required_fields - actual_fields

empty_fields = {field for field in required_fields if item.get(field) in {None, ""}}

print(f"item count: {len(items)}")
print(f"regId: {item.get('regId')}")
print(f"missing fields: {sorted(missing_fields)}")
print(f"empty fields: {sorted(empty_fields)}")

for day in range(4, 8):
    print(f"D+{day}: min={item.get(f'taMin{day}')}℃, max={item.get(f'taMax{day}')}℃")

if missing_fields:
    raise RuntimeError("D+4~D+7 필수 기온 필드가 누락되었습니다.")

if empty_fields:
    raise RuntimeError("D+4~D+7 기온 필드에 빈 값이 있습니다.")

print("PASS: 중기기온 D+4~D+7 최저·최고기온을 확인했습니다.")
print(f"raw sample: {output_path}")
