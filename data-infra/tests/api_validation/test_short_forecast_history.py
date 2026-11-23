"""
과거 단기예보 Snapshot 조회 가능성 검증

[요청]
- 최신 발표시각
- 7일 전 발표시각
- 30일 전 발표시각
- 365일 전 발표시각
- 서울 격자 nx=60, ny=127

[검증]
- 요청한 발표일자와 발표시각의 자료인지 확인
- TMP, TMN, TMX, PCP 존재 확인
- D+1~D+3 날짜 존재 확인
- 과거 예보를 API에서 다시 조회할 수 있는지 확인
"""

import json
import os
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

SHORT_FORECAST_URL = (
    "https://apis.data.go.kr/1360000/VilageFcstInfoService_2.0/getVilageFcst"
)

NX = 60
NY = 127

REQUIRED_CATEGORIES = {
    "TMP",
    "TMN",
    "TMX",
    "PCP",
}


def configure_utf8_stdio():
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name)
        reconfigure = getattr(stream, "reconfigure", None)

        if reconfigure is not None:
            reconfigure(
                encoding="utf-8",
                errors="strict",
                line_buffering=True,
            )


def make_session():
    retry = Retry(
        total=4,
        connect=4,
        read=4,
        status=4,
        backoff_factor=1,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
        respect_retry_after_header=True,
    )

    adapter = HTTPAdapter(max_retries=retry)
    session = requests.Session()
    session.mount("https://", adapter)

    return session


def normalize_items(value):
    if value is None:
        return []

    if isinstance(value, list):
        return value

    if isinstance(value, dict):
        return [value]

    raise TypeError(f"예상하지 못한 item 타입: {type(value).__name__}")


def get_latest_issue_datetime():
    # API 자료 생성 지연을 고려해 20분 전을 기준으로 한다.
    now = datetime.now(ZoneInfo("Asia/Seoul")) - timedelta(minutes=20)

    base_hours = [
        2,
        5,
        8,
        11,
        14,
        17,
        20,
        23,
    ]

    available_hours = [hour for hour in base_hours if hour <= now.hour]

    if available_hours:
        issue_hour = max(available_hours)
        issue_date = now
    else:
        issue_hour = 23
        issue_date = now - timedelta(days=1)

    return issue_date.replace(
        hour=issue_hour,
        minute=0,
        second=0,
        microsecond=0,
    )


def request_snapshot(
    session,
    service_key,
    label,
    issue_datetime,
    sample_dir,
):
    base_date = issue_datetime.strftime("%Y%m%d")
    base_time = issue_datetime.strftime("%H%M")

    params = {
        "ServiceKey": service_key,
        "pageNo": "1",
        "numOfRows": "1000",
        "dataType": "JSON",
        "base_date": base_date,
        "base_time": base_time,
        "nx": str(NX),
        "ny": str(NY),
    }

    print()
    print("=" * 60)
    print("snapshot:", label)
    print("requested base_date:", base_date)
    print("requested base_time:", base_time)

    response = session.get(
        SHORT_FORECAST_URL,
        params=params,
        timeout=90,
    )
    response.encoding = "utf-8"

    print("HTTP status:", response.status_code)
    print(
        "Content-Type:",
        response.headers.get("Content-Type"),
    )

    if response.status_code != 200:
        safe_body = response.text.replace(
            service_key,
            "***",
        )

        print("API error response:")
        print(safe_body[:3000])

        return {
            "label": label,
            "base_date": base_date,
            "base_time": base_time,
            "available": False,
            "reason": (f"HTTP {response.status_code}"),
        }

    try:
        payload = response.json()
    except requests.exceptions.JSONDecodeError:
        safe_body = response.text.replace(
            service_key,
            "***",
        )

        print("JSON이 아닌 응답:")
        print(safe_body[:3000])

        text_path = sample_dir / f"short_forecast_history_{label}.txt"

        text_path.write_text(
            safe_body,
            encoding="utf-8",
        )

        return {
            "label": label,
            "base_date": base_date,
            "base_time": base_time,
            "available": False,
            "reason": "JSON decode error",
        }

    raw_path = sample_dir / f"short_forecast_history_{label}.json"

    raw_path.write_text(
        json.dumps(
            payload,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    root = payload.get("response", {})
    header = root.get("header", {})
    body = root.get("body", {})

    result_code = str(header.get("resultCode", ""))
    result_message = header.get("resultMsg")

    print("API resultCode:", result_code)
    print("API resultMsg:", result_message)

    if result_code not in {"00", "0"}:
        print("snapshot available: False")
        print("raw sample:", raw_path.resolve())

        return {
            "label": label,
            "base_date": base_date,
            "base_time": base_time,
            "result_code": result_code,
            "result_message": result_message,
            "available": False,
            "reason": (f"{result_code} / {result_message}"),
        }

    items_container = body.get("items") or {}

    items = normalize_items(items_container.get("item"))

    matching_items = [
        item
        for item in items
        if (
            str(item.get("baseDate", "")) == base_date
            and str(item.get("baseTime", "")) == base_time
        )
    ]

    categories = {item.get("category") for item in matching_items}

    missing_categories = sorted(REQUIRED_CATEGORIES - categories)

    issue_day = issue_datetime.date()

    required_forecast_dates = {
        (issue_day + timedelta(days=day)).strftime("%Y%m%d") for day in range(1, 4)
    }

    actual_forecast_dates = {str(item.get("fcstDate", "")) for item in matching_items}

    missing_forecast_dates = sorted(required_forecast_dates - actual_forecast_dates)

    available = (
        bool(matching_items) and not missing_categories and not missing_forecast_dates
    )

    print("item count:", len(items))
    print(
        "matching requested issue count:",
        len(matching_items),
    )
    print(
        "missing categories:",
        missing_categories,
    )
    print(
        "missing D+1~D+3 dates:",
        missing_forecast_dates,
    )
    print("snapshot available:", available)
    print("raw sample:", raw_path.resolve())

    return {
        "label": label,
        "base_date": base_date,
        "base_time": base_time,
        "result_code": result_code,
        "result_message": result_message,
        "item_count": len(items),
        "matching_item_count": len(matching_items),
        "missing_categories": (missing_categories),
        "missing_forecast_dates": (missing_forecast_dates),
        "available": available,
        "reason": ("available" if available else "required forecast data missing"),
    }


def main():
    configure_utf8_stdio()

    service_key = os.getenv(
        "PUBLIC_DATA_KEY",
        "",
    ).strip()

    if not service_key:
        raise RuntimeError("PUBLIC_DATA_KEY가 없습니다. data-infra/.env를 확인하세요.")

    sample_dir = Path("sample_data")
    sample_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    latest_issue = get_latest_issue_datetime()

    snapshots = [
        ("latest", latest_issue),
        (
            "7_days_ago",
            latest_issue - timedelta(days=7),
        ),
        (
            "30_days_ago",
            latest_issue - timedelta(days=30),
        ),
        (
            "365_days_ago",
            latest_issue - timedelta(days=365),
        ),
    ]

    print("검증 목적: 과거 단기예보 Snapshot 조회 가능성 확인")
    print("nx, ny:", NX, NY)
    print("API request count:", len(snapshots))
    print("stdout encoding:", sys.stdout.encoding)

    session = make_session()
    reports = []

    for label, issue_datetime in snapshots:
        report = request_snapshot(
            session=session,
            service_key=service_key,
            label=label,
            issue_datetime=issue_datetime,
            sample_dir=sample_dir,
        )

        reports.append(report)
        time.sleep(0.2)

    report_path = sample_dir / "short_forecast_history_validation.json"

    report_path.write_text(
        json.dumps(
            {
                "nx": NX,
                "ny": NY,
                "reports": reports,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    availability = {report["label"]: report["available"] for report in reports}

    print()
    print("=" * 60)
    print("--- Historical availability summary ---")

    for label, available in availability.items():
        print(f"{label}: {available}")

    print(
        "validation report:",
        report_path.resolve(),
    )

    if not availability.get("latest"):
        raise RuntimeError("최신 단기예보도 조회되지 않습니다.")

    historical_labels = [
        "7_days_ago",
        "30_days_ago",
        "365_days_ago",
    ]

    available_historical = [
        label for label in historical_labels if availability.get(label)
    ]

    if len(available_historical) == 3:
        print("PASS: 최소 1년 전까지 과거 단기예보 Snapshot을 조회했습니다.")
    elif available_historical:
        print(
            "PARTIAL: 일부 과거 단기예보만 조회할 수 있습니다:",
            available_historical,
        )
        print("학습기간 전체를 제공하는지는 추가 확인이 필요합니다.")
    else:
        print(
            "HISTORICAL SNAPSHOT UNAVAILABLE: "
            "현재 API에서 과거 단기예보를 "
            "다시 조회하지 못했습니다."
        )
        print("앞으로 매 발표시각의 단기예보 원본을 직접 저장해야 합니다.")


if __name__ == "__main__":
    main()
