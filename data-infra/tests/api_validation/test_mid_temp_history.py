import os
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from dotenv import load_dotenv

DATA_INFRA_DIR = Path(__file__).resolve().parents[2]
SAMPLE_DIR = DATA_INFRA_DIR / "sample_data"
SOURCE_ENCODING = "euc-kr"

load_dotenv(DATA_INFRA_DIR / ".env")

api_key = os.getenv("KMA_API_KEY", "").strip()

if not api_key:
    raise RuntimeError("data-infra/.env에 KMA_API_KEY가 없습니다.")

url = "https://apihub.kma.go.kr/api/typ01/url/fct_afs_wc.php"


def get_latest_issue_datetime() -> datetime:
    now = datetime.now(ZoneInfo("Asia/Seoul")) - timedelta(minutes=20)

    if now.hour >= 18:
        issue_hour = 18
        issue_date = now
    elif now.hour >= 6:
        issue_hour = 6
        issue_date = now
    else:
        issue_hour = 18
        issue_date = now - timedelta(days=1)

    return issue_date.replace(
        hour=issue_hour,
        minute=0,
        second=0,
        microsecond=0,
    )


def digits_only(value: str) -> str:
    return "".join(character for character in value if character.isdigit())


def test_snapshot(label: str, issue_datetime: datetime) -> bool:
    tmfc = issue_datetime.strftime("%Y%m%d%H")

    params = {
        "reg": "11B10101",
        "tmfc1": tmfc,
        "tmfc2": tmfc,
        "disp": "1",
        "help": "1",
        "authKey": api_key,
    }

    print()
    print(f"--- {label} ---")
    print(f"requested TM_FC: {tmfc}")

    response = requests.get(url, params=params, timeout=60)

    print(f"HTTP status: {response.status_code}")
    print(f"Content-Type: {response.headers.get('Content-Type')}")

    raw_text = response.content.decode(SOURCE_ENCODING, errors="strict")
    safe_text = raw_text.replace(api_key, "***")

    SAMPLE_DIR.mkdir(parents=True, exist_ok=True)

    output_path = SAMPLE_DIR / f"mid_temp_typ01_{label}_raw.txt"
    decoded_output_path = SAMPLE_DIR / f"mid_temp_typ01_{label}_decoded_utf8.txt"

    output_path.write_bytes(response.content)
    decoded_output_path.write_text(raw_text, encoding="utf-8")

    if not response.ok:
        print(safe_text[:1000])
        print(f"raw sample: {output_path}")
        return False

    required_fields = {
        "REG_ID",
        "TM_FC",
        "TM_EF",
        "MIN",
        "MAX",
    }

    missing_fields = {field for field in required_fields if field not in raw_text}

    data_lines = [
        line.strip()
        for line in raw_text.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]

    matching_rows = [line for line in data_lines if tmfc in digits_only(line)]

    available = not missing_fields and len(data_lines) > 0 and len(matching_rows) > 0

    print(f"source encoding: {SOURCE_ENCODING}")
    print("decoded encoding: utf-8")
    print(f"data line count: {len(data_lines)}")
    print(f"matching row count: {len(matching_rows)}")
    print(f"missing fields: {sorted(missing_fields)}")
    print(f"snapshot available: {available}")
    print(f"raw sample: {output_path}")
    print(f"decoded sample: {decoded_output_path}")

    if matching_rows:
        print(f"first matching row: {matching_rows[0][:500]}")
    elif data_lines:
        print(f"first data row: {data_lines[0][:500]}")

    return available


latest = get_latest_issue_datetime()

test_cases = {
    "latest": latest,
    "30_days_ago": latest - timedelta(days=30),
    "365_days_ago": latest - timedelta(days=365),
}

results = {
    label: test_snapshot(label, issue_datetime)
    for label, issue_datetime in test_cases.items()
}

print()
print("--- Historical availability summary ---")

for label, available in results.items():
    print(f"{label}: {available}")

if not results["latest"]:
    raise RuntimeError("최신 중기 기온예보를 조회하지 못했습니다.")

if results["365_days_ago"]:
    print("PASS: 최소 1년 전 중기기온 Snapshot을 조회했습니다.")
elif results["30_days_ago"]:
    print("PARTIAL: 30일 전 Snapshot만 확인됐습니다.")
else:
    print("LIMITED: 과거 Snapshot을 확인하지 못했습니다.")
