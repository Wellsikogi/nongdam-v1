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

url = "https://apihub.kma.go.kr/api/typ02/openApi/MidFcstInfoService/getMidLandFcst"

expected_url = (
    "https://apihub.kma.go.kr/api/typ02/openApi/MidFcstInfoService/getMidLandFcst"
)

if url != expected_url:
    raise ValueError(
        f"API URL이 명세와 다릅니다.\nexpected: {expected_url}\nactual:   {url}"
    )


def get_latest_tmfc() -> str:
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
    "regId": "11B00000",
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
    raise RuntimeError("중기육상예보 응답이 JSON 형식이 아닙니다.") from None

SAMPLE_DIR.mkdir(parents=True, exist_ok=True)

output_path = SAMPLE_DIR / "mid_land_raw.json"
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
    raise RuntimeError("중기육상예보 데이터가 없습니다.")

item = items[0]

rain_fields = {f"rnSt{day}{period}" for day in range(4, 8) for period in ("Am", "Pm")}

weather_fields = {f"wf{day}{period}" for day in range(4, 8) for period in ("Am", "Pm")}

required_fields = rain_fields | weather_fields
actual_fields = set(item.keys())

missing_fields = required_fields - actual_fields

empty_fields = {field for field in required_fields if item.get(field) in (None, "")}

reg_id = item.get("regId") or item.get("regid")

print(f"item count: {len(items)}")
print(f"regId: {reg_id}")
print(f"missing fields: {sorted(missing_fields)}")
print(f"empty fields: {sorted(empty_fields)}")

for day in range(4, 8):
    print(
        f"D+{day} AM: "
        f"rain_probability={item.get(f'rnSt{day}Am')}%, "
        f"weather={item.get(f'wf{day}Am')}"
    )
    print(
        f"D+{day} PM: "
        f"rain_probability={item.get(f'rnSt{day}Pm')}%, "
        f"weather={item.get(f'wf{day}Pm')}"
    )

if missing_fields:
    raise RuntimeError("중기육상예보 필수 필드가 누락되었습니다.")

if empty_fields:
    raise RuntimeError("중기육상예보 필드에 빈 값이 있습니다.")

print("PASS: 중기육상예보 D+4~D+7 강수확률·날씨를 확인했습니다.")
print("주의: rnSt는 강수량(mm)이 아니라 강수확률(%)입니다.")
print(f"raw sample: {output_path}")
