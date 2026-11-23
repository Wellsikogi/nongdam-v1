import json
import os
import re
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import requests

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


API_URL = "https://apihub.kma.go.kr/api/typ01/cgi-bin/url/nph-dfs_shrt_grd"

TMFC = os.getenv(
    "KMA_SHORT_HISTORY_TMFC",
    "2025082808",
)

GRID_WIDTH = 149
GRID_HEIGHT = 253
EXPECTED_COUNT = GRID_WIDTH * GRID_HEIGHT

REGIONS = {
    "서울": (60, 127),
    "부산": (98, 76),
    "대구": (89, 90),
    "인천": (55, 124),
    "광주": (58, 74),
    "대전": (67, 100),
    "울산": (102, 84),
    "경기": (60, 121),
    "강원": (73, 134),
    "충북": (69, 106),
    "충남": (55, 106),
    "전북": (63, 89),
    "전남": (51, 67),
    "경북": (91, 106),
    "경남": (90, 77),
    "제주": (52, 38),
}

DATA_INFRA_DIR = Path(__file__).resolve().parents[2]
SAMPLE_DIR = DATA_INFRA_DIR / "sample_data"
RAW_DIR = SAMPLE_DIR / "short_forecast_daily_aggregation_raw"
REPORT_PATH = SAMPLE_DIR / "short_forecast_daily_aggregation_validation.json"

RAW_DIR.mkdir(parents=True, exist_ok=True)


def is_missing(variable: str, value: float) -> bool:
    if variable in {"TMP", "TMN", "TMX"}:
        return value in {-50.0, -99.0}

    return value == -99.0


def parse_grid(
    response: requests.Response,
    variable: str,
    tmef: str,
) -> list[float]:
    raw_path = RAW_DIR / f"{TMFC}_{tmef}_{variable}.txt"
    raw_path.write_bytes(response.content)

    try:
        text = response.content.decode("utf-8")
    except UnicodeDecodeError:
        text = response.content.decode(
            "cp949",
            errors="replace",
        )

    tokens = [token for token in re.split(r"[\s,]+", text.strip()) if token]

    try:
        values = [float(token) for token in tokens]
    except ValueError:
        print("API response preview:")
        print(text[:1000])
        raise RuntimeError("숫자 격자가 아닌 응답을 받았습니다.") from None

    if len(values) != EXPECTED_COUNT:
        print("API response preview:")
        print(text[:1000])
        raise RuntimeError(
            "전국 격자 개수가 맞지 않습니다. "
            f"expected={EXPECTED_COUNT}, "
            f"actual={len(values)}"
        )

    return values


def request_grid(
    session: requests.Session,
    api_key: str,
    tmef: str,
    variable: str,
) -> list[float]:
    params = {
        "tmfc": TMFC,
        "tmef": tmef,
        "vars": variable,
        "authKey": api_key,
    }

    last_error = None

    for attempt in range(1, 4):
        try:
            response = session.get(
                API_URL,
                params=params,
                timeout=120,
            )

            if response.status_code != 200:
                last_error = RuntimeError(f"HTTP {response.status_code}")
                time.sleep(attempt * 2)
                continue

            values = parse_grid(
                response=response,
                variable=variable,
                tmef=tmef,
            )

            print(f"PASS request: tmef={tmef}, vars={variable}, values={len(values)}")

            # 검증 단계에서는 과도한 연속 요청을 피함
            time.sleep(0.15)
            return values

        except requests.RequestException as error:
            last_error = error
            time.sleep(attempt * 2)

    raise RuntimeError(
        f"API 요청이 3회 실패했습니다: "
        f"tmef={tmef}, variable={variable}, "
        f"error={last_error}"
    )


def extract_region_values(
    grid: list[float],
    variable: str,
) -> dict[str, float]:
    result = {}

    for region_name, (nx, ny) in REGIONS.items():
        index = (ny - 1) * GRID_WIDTH + (nx - 1)
        value = grid[index]

        if is_missing(variable, value):
            raise RuntimeError(f"{region_name} {variable} 값이 결측입니다: {value}")

        if variable == "PCP" and value < 0:
            raise RuntimeError(f"{region_name} PCP가 음수입니다: {value}")

        result[region_name] = value

    return result


def main():
    api_key = os.getenv("KMA_API_KEY", "").strip()

    if not api_key:
        raise RuntimeError("KMA_API_KEY가 없습니다. data-infra/.env를 확인해주세요.")

    issued_datetime = datetime.strptime(
        TMFC,
        "%Y%m%d%H",
    )
    forecast_date = (issued_datetime.date() + timedelta(days=1)).strftime("%Y%m%d")

    session = requests.Session()
    request_count = 0

    hourly_values = {
        region: {
            "TMP": [],
            "PCP": [],
        }
        for region in REGIONS
    }

    print("검증 목적: D+1 단기예보 일별 집계 가능성 확인")
    print("forecast issued at:", TMFC)
    print("forecast valid date:", forecast_date)
    print("region count:", len(REGIONS))
    print("expected request count:", 50)
    print("stdout encoding:", sys.stdout.encoding)

    # 00시부터 23시까지 시간별 TMP와 PCP를 요청
    for hour in range(24):
        tmef = f"{forecast_date}{hour:02d}"

        for variable in ("TMP", "PCP"):
            grid = request_grid(
                session=session,
                api_key=api_key,
                tmef=tmef,
                variable=variable,
            )
            request_count += 1

            region_values = extract_region_values(
                grid=grid,
                variable=variable,
            )

            for region, value in region_values.items():
                hourly_values[region][variable].append(value)

    # 공식 일 최저·최고기온
    tmn_grid = request_grid(
        session=session,
        api_key=api_key,
        tmef=f"{forecast_date}06",
        variable="TMN",
    )
    request_count += 1

    tmx_grid = request_grid(
        session=session,
        api_key=api_key,
        tmef=f"{forecast_date}15",
        variable="TMX",
    )
    request_count += 1

    official_tmn = extract_region_values(
        grid=tmn_grid,
        variable="TMN",
    )
    official_tmx = extract_region_values(
        grid=tmx_grid,
        variable="TMX",
    )

    rows = []

    print()
    print("=" * 60)
    print("Daily aggregation results")

    for region in REGIONS:
        temperatures = hourly_values[region]["TMP"]
        precipitation = hourly_values[region]["PCP"]

        if len(temperatures) != 24:
            raise RuntimeError(f"{region} TMP가 24개가 아닙니다.")

        if len(precipitation) != 24:
            raise RuntimeError(f"{region} PCP가 24개가 아닙니다.")

        forecast_avg_temp = round(
            sum(temperatures) / len(temperatures),
            2,
        )
        hourly_min_temp = min(temperatures)
        hourly_max_temp = max(temperatures)
        forecast_rainfall = round(
            sum(precipitation),
            2,
        )

        forecast_min_temp = official_tmn[region]
        forecast_max_temp = official_tmx[region]

        if forecast_min_temp > forecast_max_temp:
            raise RuntimeError(f"{region} 최저기온이 최고기온보다 높습니다.")

        row = {
            "forecast_issued_at": TMFC,
            "forecast_valid_date": forecast_date,
            "region_name": region,
            "forecast_avg_temp": forecast_avg_temp,
            "forecast_min_temp": forecast_min_temp,
            "forecast_max_temp": forecast_max_temp,
            "forecast_rainfall": forecast_rainfall,
            "hourly_min_temp": hourly_min_temp,
            "hourly_max_temp": hourly_max_temp,
            "hourly_tmp_count": len(temperatures),
            "hourly_pcp_count": len(precipitation),
        }
        rows.append(row)

        print(
            f"{region}: "
            f"avg={forecast_avg_temp}℃, "
            f"min={forecast_min_temp}℃, "
            f"max={forecast_max_temp}℃, "
            f"rainfall={forecast_rainfall}mm, "
            f"hourly TMP={len(temperatures)}, "
            f"hourly PCP={len(precipitation)}"
        )

    report = {
        "forecast_issued_at": TMFC,
        "forecast_valid_date": forecast_date,
        "api_request_count": request_count,
        "region_count": len(REGIONS),
        "aggregation_rules": {
            "forecast_avg_temp": "24 hourly TMP mean",
            "forecast_min_temp": "official TMN at 06",
            "forecast_max_temp": "official TMX at 15",
            "forecast_rainfall": "24 hourly PCP sum",
        },
        "rows": rows,
        "passed": True,
    }

    REPORT_PATH.write_text(
        json.dumps(
            report,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print()
    print("=" * 60)
    print("API request count:", request_count)
    print("created regional daily rows:", len(rows))
    print(
        "PASS: D+1 시간별 단기예보를 이용해 "
        "16개 지역의 일평균기온·최저기온·"
        "최고기온·일강수량을 생성했습니다."
    )
    print("raw directory:", RAW_DIR)
    print("validation report:", REPORT_PATH)


if __name__ == "__main__":
    main()
