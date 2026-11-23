import json
import os
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

import requests

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


API_URL = "https://apihub.kma.go.kr/api/typ01/cgi-bin/url/nph-dfs_shrt_grd"

TMFC = os.getenv("KMA_SHORT_HISTORY_TMFC", "2025082808")

GRID_WIDTH = 149
GRID_HEIGHT = 253
EXPECTED_COUNT = GRID_WIDTH * GRID_HEIGHT

# 16개 광역지역의 대표 격자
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
RAW_DIR = SAMPLE_DIR / "short_forecast_grid_daily_raw"

SAMPLE_DIR.mkdir(parents=True, exist_ok=True)
RAW_DIR.mkdir(parents=True, exist_ok=True)

REPORT_PATH = SAMPLE_DIR / "short_forecast_grid_daily_coverage_validation.json"


def is_missing(variable: str, value: float) -> bool:
    if variable in {"TMP", "TMN", "TMX"}:
        return value in {-50.0, -99.0}

    return value == -99.0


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

    response = session.get(
        API_URL,
        params=params,
        timeout=120,
    )

    print(f"request: tmfc={TMFC}, tmef={tmef}, vars={variable}")
    print("HTTP status:", response.status_code)

    raw_path = RAW_DIR / f"{TMFC}_{tmef}_{variable}.txt"
    raw_path.write_bytes(response.content)

    try:
        text = response.content.decode("utf-8")
    except UnicodeDecodeError:
        text = response.content.decode(
            "cp949",
            errors="replace",
        )

    if response.status_code != 200:
        print(text[:1000])
        raise RuntimeError(f"API 요청 실패: {response.status_code}")

    tokens = [token for token in re.split(r"[\s,]+", text.strip()) if token]

    try:
        values = [float(token) for token in tokens]
    except ValueError:
        print("API response preview:")
        print(text[:1000])
        raise RuntimeError("숫자 격자가 아닌 응답을 받았습니다.") from None

    print("received value count:", len(values))

    if len(values) != EXPECTED_COUNT:
        print("API response preview:")
        print(text[:1000])
        raise RuntimeError(
            "전국 격자 개수가 맞지 않습니다. "
            f"expected={EXPECTED_COUNT}, "
            f"actual={len(values)}"
        )

    return values


def extract_region_values(
    grid: list[float],
    variable: str,
) -> dict[str, float]:
    result = {}

    for region_name, (nx, ny) in REGIONS.items():
        index = (ny - 1) * GRID_WIDTH + (nx - 1)
        value = grid[index]

        if is_missing(variable, value):
            raise RuntimeError(f"{region_name}의 {variable} 값이 결측입니다: {value}")

        result[region_name] = value

    return result


def main():
    api_key = os.getenv("KMA_API_KEY", "").strip()

    if not api_key:
        raise RuntimeError("KMA_API_KEY가 없습니다. data-infra/.env를 확인해주세요.")

    issued_datetime = datetime.strptime(TMFC, "%Y%m%d%H")
    session = requests.Session()

    report = {
        "forecast_issued_at": TMFC,
        "region_count": len(REGIONS),
        "days": {},
    }

    request_count = 0

    print("검증 목적: 과거 단기예보 D+1~D+3 지역별 필드 확인")
    print("forecast issued at:", TMFC)
    print("region count:", len(REGIONS))
    print("expected request count:", 12)
    print("stdout encoding:", sys.stdout.encoding)

    for horizon in range(1, 4):
        forecast_date = (issued_datetime.date() + timedelta(days=horizon)).strftime(
            "%Y%m%d"
        )

        print()
        print("=" * 60)
        print(f"D+{horizon}: {forecast_date}")

        # TMN은 06시, TMP·PCP는 12시,
        # TMX는 15시 값을 검증
        requests_for_day = {
            "TMN": f"{forecast_date}06",
            "TMP": f"{forecast_date}12",
            "PCP": f"{forecast_date}12",
            "TMX": f"{forecast_date}15",
        }

        day_result = {
            "forecast_date": forecast_date,
            "regions": {region: {} for region in REGIONS},
        }

        for variable, tmef in requests_for_day.items():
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
                day_result["regions"][region][variable] = value

        invalid_temperature_regions = []

        for region, values in day_result["regions"].items():
            if values["TMN"] > values["TMX"]:
                invalid_temperature_regions.append(region)

        print("missing region values: 0")
        print(
            "invalid min/max regions:",
            invalid_temperature_regions,
        )

        if invalid_temperature_regions:
            raise RuntimeError("최저기온이 최고기온보다 높은 지역이 있습니다.")

        for region in ["서울", "부산", "대구", "광주", "대전"]:
            values = day_result["regions"][region]

            print(
                f"{region}: "
                f"min={values['TMN']}℃, "
                f"noon={values['TMP']}℃, "
                f"max={values['TMX']}℃, "
                f"noon PCP={values['PCP']}mm"
            )

        report["days"][f"D+{horizon}"] = day_result

    report["api_request_count"] = request_count
    report["passed"] = True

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
    print("validated forecast days:", ["D+1", "D+2", "D+3"])
    print("validated variables:", ["TMN", "TMP", "TMX", "PCP"])
    print("validated region count:", len(REGIONS))
    print("PASS: 과거 단기예보 D+1~D+3의 기온·강수 격자를 16개 지역에서 확인했습니다.")
    print("raw directory:", RAW_DIR)
    print("validation report:", REPORT_PATH)


if __name__ == "__main__":
    main()
