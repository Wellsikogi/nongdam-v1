import json
import math
import os
import re
import sys
from pathlib import Path

import requests

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


API_URL = "https://apihub.kma.go.kr/api/typ01/cgi-bin/url/nph-dfs_shrt_grd"

# 2025-08-28 08시 발표 예보에서
# 2025-08-29 09시의 기온을 조회
TMFC = os.getenv("KMA_SHORT_HISTORY_TMFC", "2025082808")
TMEF = os.getenv("KMA_SHORT_HISTORY_TMEF", "2025082909")
VARIABLE = os.getenv("KMA_SHORT_HISTORY_VAR", "TMP")

GRID_WIDTH = 149
GRID_HEIGHT = 253
EXPECTED_VALUE_COUNT = GRID_WIDTH * GRID_HEIGHT

# 서울 격자 좌표
SEOUL_NX = 60
SEOUL_NY = 127

DATA_INFRA_DIR = Path(__file__).resolve().parents[2]
SAMPLE_DIR = DATA_INFRA_DIR / "sample_data"
SAMPLE_DIR.mkdir(parents=True, exist_ok=True)

RAW_PATH = SAMPLE_DIR / (f"short_forecast_grid_{TMFC}_{TMEF}_{VARIABLE}_raw.txt")
REPORT_PATH = SAMPLE_DIR / (
    f"short_forecast_grid_{TMFC}_{TMEF}_{VARIABLE}_validation.json"
)


def response_preview(text: str, limit: int = 1000) -> str:
    return text[:limit].replace("\r", "")


def main():
    api_key = os.getenv("KMA_API_KEY", "").strip()

    if not api_key:
        raise RuntimeError("KMA_API_KEY가 없습니다. data-infra/.env를 확인해주세요.")

    params = {
        "tmfc": TMFC,
        "tmef": TMEF,
        "vars": VARIABLE,
        "authKey": api_key,
    }

    print("검증 목적: 과거 단기예보 격자 Snapshot 조회")
    print("forecast issued at:", TMFC)
    print("forecast valid at:", TMEF)
    print("variable:", VARIABLE)
    print("expected grid size:", f"{GRID_WIDTH} × {GRID_HEIGHT}")
    print("expected value count:", EXPECTED_VALUE_COUNT)
    print("stdout encoding:", sys.stdout.encoding)

    response = requests.get(
        API_URL,
        params=params,
        timeout=120,
    )

    print("HTTP status:", response.status_code)
    print("Content-Type:", response.headers.get("Content-Type"))
    print("response bytes:", len(response.content))

    # API 응답 원본을 보존
    RAW_PATH.write_bytes(response.content)

    try:
        response_text = response.content.decode("utf-8")
    except UnicodeDecodeError:
        response_text = response.content.decode("cp949", errors="replace")

    if response.status_code != 200:
        print("API error response:")
        print(response_preview(response_text))
        raise RuntimeError(f"HTTP 요청이 실패했습니다: {response.status_code}")

    # 응답은 JSON이 아니라 쉼표로 구분된 숫자 격자입니다.
    tokens = [token for token in re.split(r"[\s,]+", response_text.strip()) if token]

    try:
        values = [float(token) for token in tokens]
    except ValueError:
        print("숫자 격자가 아닌 응답을 받았습니다.")
        print("response preview:")
        print(response_preview(response_text))
        raise RuntimeError(
            "API 승인 상태, 인증키 또는 요청 URL을 확인해주세요."
        ) from None

    print("received value count:", len(values))

    if len(values) != EXPECTED_VALUE_COUNT:
        print("response preview:")
        print(response_preview(response_text))

        raise RuntimeError(
            "전국 단기예보 격자 개수가 맞지 않습니다. "
            f"expected={EXPECTED_VALUE_COUNT}, "
            f"actual={len(values)}"
        )

    non_finite_count = sum(1 for value in values if not math.isfinite(value))

    # TMP에서는 -50, -99 등이 결측값으로 사용될 수 있습니다.
    missing_values = {-50.0, -99.0}
    missing_count = sum(1 for value in values if value in missing_values)

    valid_values = [
        value
        for value in values
        if math.isfinite(value) and value not in missing_values
    ]

    if not valid_values:
        raise RuntimeError("유효한 기온 격자값이 없습니다.")

    # KMA 격자 좌표는 1부터 시작하므로 배열 인덱스에서는 1을 뺍니다.
    seoul_index = (SEOUL_NY - 1) * GRID_WIDTH + (SEOUL_NX - 1)
    seoul_temperature = values[seoul_index]

    print("non-finite value count:", non_finite_count)
    print("missing value count:", missing_count)
    print("valid value count:", len(valid_values))
    print("valid minimum:", min(valid_values))
    print("valid maximum:", max(valid_values))
    print("Seoul grid:", f"nx={SEOUL_NX}, ny={SEOUL_NY}")
    print("Seoul flat index:", seoul_index)
    print("Seoul TMP:", f"{seoul_temperature}℃")

    if (
        not math.isfinite(seoul_temperature)
        or seoul_temperature in missing_values
        or not -50 < seoul_temperature < 60
    ):
        raise RuntimeError("서울 격자에서 정상적인 기온값을 확인하지 못했습니다.")

    report = {
        "api": "KMA short forecast grid",
        "tmfc": TMFC,
        "tmef": TMEF,
        "variable": VARIABLE,
        "grid_width": GRID_WIDTH,
        "grid_height": GRID_HEIGHT,
        "expected_value_count": EXPECTED_VALUE_COUNT,
        "received_value_count": len(values),
        "missing_value_count": missing_count,
        "valid_value_count": len(valid_values),
        "valid_minimum": min(valid_values),
        "valid_maximum": max(valid_values),
        "seoul": {
            "nx": SEOUL_NX,
            "ny": SEOUL_NY,
            "temperature": seoul_temperature,
        },
        "historical_snapshot_available": True,
        "raw_sample": str(RAW_PATH),
    }

    REPORT_PATH.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print()
    print("PASS: 1년 전 단기예보 전국 격자와 서울 기온값을 확인했습니다.")
    print("raw sample:", RAW_PATH)
    print("validation report:", REPORT_PATH)


if __name__ == "__main__":
    main()
