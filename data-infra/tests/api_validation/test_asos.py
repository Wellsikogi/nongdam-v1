import json
import os
from pathlib import Path

import requests
from dotenv import load_dotenv

DATA_INFRA_DIR = Path(__file__).resolve().parents[2]
SAMPLE_DIR = DATA_INFRA_DIR / "sample_data"

load_dotenv(DATA_INFRA_DIR / ".env")

service_key = os.getenv("PUBLIC_DATA_KEY", "").strip()

if not service_key:
    raise RuntimeError("data-infra/.env에 PUBLIC_DATA_KEY가 없습니다.")

url = "https://apis.data.go.kr/1360000/AsosDalyInfoService/getWthrDataList"

EXPECTED_URL = "https://apis.data.go.kr/1360000/AsosDalyInfoService/getWthrDataList"

if url != EXPECTED_URL:
    raise ValueError(
        f"API URL이 공식 명세와 다릅니다.\nexpected: {EXPECTED_URL}\nactual:   {url}"
    )

params = {
    "ServiceKey": service_key,
    "pageNo": 1,
    "numOfRows": 10,
    "dataType": "JSON",
    "dataCd": "ASOS",
    "dateCd": "DAY",
    "startDt": "20260825",
    "endDt": "20260826",
    "stnIds": "108",
}

response = requests.get(url, params=params, timeout=30)

print(f"HTTP status: {response.status_code}")
print(f"Content-Type: {response.headers.get('Content-Type')}")

if not response.ok:
    error_body = response.text.replace(service_key, "***")
    print("API error response:")
    print(error_body[:1000])
    raise SystemExit(1)

response.raise_for_status()

try:
    payload = response.json()
except requests.exceptions.JSONDecodeError:
    print("JSON 응답이 아닙니다.")
    print(response.text[:500])
    raise

SAMPLE_DIR.mkdir(parents=True, exist_ok=True)

output_path = SAMPLE_DIR / "asos_daily_108.json"
output_path.write_text(
    json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
)

header = payload.get("response", {}).get("header", {})
result_code = str(header.get("resultCode", ""))
result_message = header.get("resultMsg")

print(f"API resultCode: {result_code}")
print(f"API resultMsg: {result_message}")

if result_code not in {"00", "0"}:
    raise RuntimeError(f"API 오류: {result_code} / {result_message}")

items_node = payload.get("response", {}).get("body", {}).get("items", {})
items = items_node.get("item", []) if isinstance(items_node, dict) else []

if isinstance(items, dict):
    items = [items]

print(f"item count: {len(items)}")

if not items:
    raise RuntimeError("정상 응답이지만 관측 데이터가 없습니다.")

required_fields = {
    "tm",
    "stnId",
    "avgTa",
    "minTa",
    "maxTa",
    "sumRn",
    "avgWs",
    "avgRhm",
}

actual_fields = set(items[0].keys())
missing_fields = required_fields - actual_fields

print(f"sample fields: {sorted(actual_fields)}")
print(f"missing required fields: {sorted(missing_fields)}")

if missing_fields:
    raise RuntimeError("필수 원천 필드가 일부 누락되었습니다.")

print("PASS: ASOS 일자료 API 응답과 필수 필드를 확인했습니다.")
print(f"raw sample: {output_path}")
