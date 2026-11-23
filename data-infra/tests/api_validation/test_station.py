import os
from pathlib import Path

import requests
from dotenv import load_dotenv

DATA_INFRA_DIR = Path(__file__).resolve().parents[2]
SAMPLE_DIR = DATA_INFRA_DIR / "sample_data"

load_dotenv(DATA_INFRA_DIR / ".env")

api_key = os.getenv("KMA_API_KEY", "").strip()

if not api_key:
    raise RuntimeError("data-infra/.env에 KMA_API_KEY가 없습니다.")

url = "https://apihub.kma.go.kr/api/typ01/url/stn_inf.php"

expected_url = "https://apihub.kma.go.kr/api/typ01/url/stn_inf.php"

if url != expected_url:
    raise ValueError(
        f"API URL이 명세와 다릅니다.\nexpected: {expected_url}\nactual:   {url}"
    )

params = {
    "inf": "SFC",
    "stn": "",
    "tm": "202608270900",
    "help": "1",
    "authKey": api_key,
}

response = requests.get(url, params=params, timeout=30)

print(f"HTTP status: {response.status_code}")
print(f"Content-Type: {response.headers.get('Content-Type')}")

if not response.ok:
    error_body = response.text.replace(api_key, "***")
    print(error_body[:1000])
    raise SystemExit(1)

raw_text = response.text

if not raw_text.strip():
    raise RuntimeError("응답 본문이 비어 있습니다.")

SAMPLE_DIR.mkdir(parents=True, exist_ok=True)

output_path = SAMPLE_DIR / "station_raw.txt"
output_path.write_text(raw_text, encoding="utf-8")

required_fields = {
    "STN_ID",
    "STN_KO",
    "LON",
    "LAT",
    "FCT_ID",
    "LAW_ID",
}

missing_fields = {field for field in required_fields if field not in raw_text}

data_lines = [
    line.strip()
    for line in raw_text.splitlines()
    if line.strip() and not line.lstrip().startswith("#")
]

station_108 = next(
    (line for line in data_lines if line.split() and line.split()[0] == "108"),
    None,
)

print(f"data line count: {len(data_lines)}")
print(f"missing required fields: {sorted(missing_fields)}")
print(f"station 108 found: {station_108 is not None}")

if missing_fields:
    raise RuntimeError("지점정보 응답의 필수 필드가 누락되었습니다.")

if station_108 is None:
    raise RuntimeError("서울 ASOS 지점 108을 찾을 수 없습니다.")

print(f"station 108 row: {station_108}")
print("PASS: 지상관측 지점정보와 ASOS 지점 연결을 확인했습니다.")
print(f"raw sample: {output_path}")
