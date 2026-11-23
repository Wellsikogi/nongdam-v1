"""ASOS 전체 지점의 일자료를 지점별 Bronze JSON으로 백필한다."""

import argparse
import csv
import math
import os
import time
from datetime import datetime
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from mvp_pipeline.common import (
    clean,
    configure_utf8_stdio,
    normalize_items,
    now_seoul_iso,
    write_json,
)
from mvp_pipeline.reference_data import parse_boolean

ASOS_DAILY_URL = "https://apis.data.go.kr/1360000/AsosDalyInfoService/getWthrDataList"
DEFAULT_STATION_RAW = Path("sample_data/station_raw.txt")
DEFAULT_OUTPUT_ROOT = Path("data/mvp/bronze/weather/asos")
DEFAULT_VALIDATION_REPORT = Path("data/mvp/quality/asos_bronze_validation.json")


def parse_args():
    parser = argparse.ArgumentParser(description="ASOS 전체 지점 3년 일자료 백필")
    parser.add_argument("--start-date", required=True, help="YYYYMMDD")
    parser.add_argument("--end-date", required=True, help="YYYYMMDD")
    parser.add_argument("--station-raw", type=Path, default=DEFAULT_STATION_RAW)
    parser.add_argument(
        "--station-selection",
        type=Path,
        help="검증된 ASOS 관측소 선정 CSV. 입력하면 station-raw보다 우선 사용",
    )
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--page-size", type=int, default=999)
    parser.add_argument("--request-interval", type=float, default=0.1)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument(
        "--validation-report",
        type=Path,
        default=DEFAULT_VALIDATION_REPORT,
    )
    parser.add_argument("--skip-final-validation", action="store_true")
    return parser.parse_args()


def validate_date_range(start_date, end_date):
    start = datetime.strptime(start_date, "%Y%m%d").date()
    end = datetime.strptime(end_date, "%Y%m%d").date()
    if start > end:
        raise ValueError("start-date는 end-date보다 늦을 수 없습니다.")


def parse_station_rows(raw_text):
    """지점정보 원문에서 API 요청에 필요한 현재 지점 ID와 위치를 읽는다."""
    stations = []
    seen_station_ids = set()

    for raw_line in raw_text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue

        values = line.split()
        if len(values) < 11 or not values[0].isdigit():
            continue

        station_id = values[0]
        if station_id in seen_station_ids:
            raise RuntimeError(f"지점정보에 중복 지점 ID가 있습니다: {station_id}")

        seen_station_ids.add(station_id)
        stations.append(
            {
                "station_id": station_id,
                "longitude": values[1],
                "latitude": values[2],
                "station_name": values[10],
                "raw_station_line": line,
            }
        )

    if not stations:
        raise RuntimeError("지점정보 원문에서 ASOS 지점을 찾지 못했습니다.")

    return stations


def load_stations(path):
    if not path.exists():
        raise RuntimeError(f"ASOS 지점정보 원문이 없습니다: {path.resolve()}")
    return parse_station_rows(path.read_text(encoding="utf-8"))


def load_selected_stations(path):
    """검증된 선정 CSV에서 수집 대상으로 확정된 관측소만 읽는다."""
    path = Path(path)
    if not path.exists():
        raise RuntimeError(f"ASOS 관측소 선정 CSV가 없습니다: {path.resolve()}")

    with path.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    required_fields = {
        "station_id",
        "station_name",
        "longitude",
        "latitude",
        "selected_for_mvp",
    }
    if not rows or not required_fields.issubset(rows[0]):
        missing = sorted(required_fields - set(rows[0] if rows else ()))
        raise RuntimeError(f"ASOS 관측소 선정 CSV 필수 컬럼이 없습니다: {missing}")

    stations = []
    for row_number, row in enumerate(rows, start=2):
        if not parse_boolean(
            row.get("selected_for_mvp"),
            field_name=f"selected_for_mvp(row={row_number})",
        ):
            continue
        station_id = clean(row.get("station_id"))
        if not station_id:
            raise RuntimeError(f"ASOS 선정 관측소 ID가 비었습니다: row={row_number}")
        stations.append(
            {
                "station_id": station_id,
                "longitude": clean(row.get("longitude")),
                "latitude": clean(row.get("latitude")),
                "station_name": clean(row.get("station_name")),
                "raw_station_line": "",
            }
        )

    station_ids = [row["station_id"] for row in stations]
    if not stations:
        raise RuntimeError("ASOS 수집 대상으로 선정된 관측소가 없습니다.")
    if len(station_ids) != len(set(station_ids)):
        raise RuntimeError("ASOS 관측소 선정 CSV에 중복 station_id가 있습니다.")
    return stations


def create_session():
    retry = Retry(
        total=5,
        connect=5,
        read=5,
        status=5,
        backoff_factor=1.0,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset({"GET"}),
        respect_retry_after_header=True,
    )
    session = requests.Session()
    session.mount(
        "https://",
        HTTPAdapter(max_retries=retry, pool_connections=2, pool_maxsize=2),
    )
    return session


def fetch_page(
    session,
    service_key,
    station_id,
    start_date,
    end_date,
    page_no,
    page_size,
):
    response = session.get(
        ASOS_DAILY_URL,
        params={
            "ServiceKey": service_key,
            "pageNo": str(page_no),
            "numOfRows": str(page_size),
            "dataType": "JSON",
            "dataCd": "ASOS",
            "dateCd": "DAY",
            "startDt": start_date,
            "endDt": end_date,
            "stnIds": station_id,
        },
        timeout=(10, 90),
    )
    response.encoding = "utf-8"

    if response.status_code != 200:
        print("API error response:")
        print(response.text[:1000])
        raise RuntimeError(f"ASOS API HTTP 오류: {response.status_code}")

    try:
        payload = response.json()
    except requests.exceptions.JSONDecodeError:
        print("JSON이 아닌 ASOS API 응답입니다:")
        print(response.text[:1000])
        raise

    root = payload.get("response", {})
    header = root.get("header") or {}
    body = root.get("body") or {}
    result_code = clean(header.get("resultCode"))
    result_message = clean(header.get("resultMsg"))

    if result_code == "03":
        return 0, []
    if result_code not in {"0", "00"}:
        raise RuntimeError(
            f"ASOS API 오류: {result_code or 'UNKNOWN'} / "
            f"{result_message or '메시지 없음'}"
        )

    items_node = body.get("items") or {}
    rows = normalize_items(items_node.get("item"))
    return int(body.get("totalCount", 0)), rows


def validate_rows(rows, station_id, start_date, end_date):
    mismatches = []

    for index, row in enumerate(rows):
        row_station_id = clean(row.get("stnId"))
        weather_date = clean(row.get("tm")).replace("-", "")
        problems = []

        if row_station_id != station_id:
            problems.append("station_id")
        if not start_date <= weather_date <= end_date:
            problems.append("weather_date")

        if problems:
            mismatches.append(
                {
                    "row_index": index,
                    "problems": problems,
                    "stnId": row_station_id,
                    "tm": weather_date,
                }
            )
        if len(mismatches) >= 10:
            break

    if mismatches:
        raise RuntimeError(f"요청 범위와 다른 ASOS 행이 있습니다: {mismatches}")


def collect_station(
    session,
    service_key,
    station,
    start_date,
    end_date,
    page_size,
    request_interval,
):
    total_count, first_rows = fetch_page(
        session=session,
        service_key=service_key,
        station_id=station["station_id"],
        start_date=start_date,
        end_date=end_date,
        page_no=1,
        page_size=page_size,
    )
    total_pages = math.ceil(total_count / page_size) if total_count else 0
    rows = list(first_rows)

    print(f"  page 1/{max(total_pages, 1)}: {len(first_rows)}건")

    for page_no in range(2, total_pages + 1):
        if request_interval > 0:
            time.sleep(request_interval)

        page_total, page_rows = fetch_page(
            session=session,
            service_key=service_key,
            station_id=station["station_id"],
            start_date=start_date,
            end_date=end_date,
            page_no=page_no,
            page_size=page_size,
        )
        if page_total != total_count:
            raise RuntimeError(
                f"ASOS 수집 중 totalCount가 변경됐습니다: {total_count} → {page_total}"
            )
        rows.extend(page_rows)
        print(f"  page {page_no}/{total_pages}: {len(page_rows)}건, 누적 {len(rows)}건")

    if len(rows) != total_count:
        raise RuntimeError(
            f"ASOS 건수 불일치: totalCount={total_count}, received={len(rows)}"
        )

    validate_rows(rows, station["station_id"], start_date, end_date)

    return {
        "metadata": {
            **station,
            "start_date": start_date,
            "end_date": end_date,
            "total_count": total_count,
            "total_pages": total_pages,
            "api_request_count": max(1, total_pages),
            "collected_at": now_seoul_iso(),
            "timezone": "Asia/Seoul",
        },
        "rows": rows,
    }


def main():
    configure_utf8_stdio()
    args = parse_args()
    validate_date_range(args.start_date, args.end_date)

    if not 1 <= args.page_size <= 999:
        raise ValueError("ASOS page-size는 1~999이어야 합니다.")
    if args.request_interval < 0:
        raise ValueError("request-interval은 0 이상이어야 합니다.")

    service_key = os.getenv("PUBLIC_DATA_KEY")
    if not service_key:
        raise RuntimeError(
            "PUBLIC_DATA_KEY가 없습니다. Docker 실행 시 data-infra/.env를 연결하세요."
        )

    stations = (
        load_selected_stations(args.station_selection)
        if args.station_selection
        else load_stations(args.station_raw)
    )
    session = create_session()
    saved_stations = 0
    skipped_stations = 0
    empty_stations = 0
    saved_rows = 0
    api_request_count = 0

    print("ASOS 전체 지점 일자료 백필")
    print("date range:", args.start_date, "~", args.end_date)
    print("station count:", len(stations))

    for index, station in enumerate(stations, start=1):
        station_id = station["station_id"]
        output_path = args.output_root / f"station={station_id}.json"

        print()
        print(f"STATION [{index}/{len(stations)}]")
        print("station:", station_id, station["station_name"])

        if output_path.exists() and not args.overwrite:
            skipped_stations += 1
            print("SKIP: 이미 저장된 지점입니다.")
            continue

        payload = collect_station(
            session=session,
            service_key=service_key,
            station=station,
            start_date=args.start_date,
            end_date=args.end_date,
            page_size=args.page_size,
            request_interval=args.request_interval,
        )
        write_json(output_path, payload)

        metadata = payload["metadata"]
        saved_stations += 1
        saved_rows += metadata["total_count"]
        api_request_count += metadata["api_request_count"]
        if metadata["total_count"] == 0:
            empty_stations += 1

        print("saved rows:", metadata["total_count"])
        print("output:", output_path.resolve())

    print()
    print("=" * 60)
    print("ASOS 백필 결과")
    print("expected stations:", len(stations))
    print("saved stations:", saved_stations)
    print("skipped stations:", skipped_stations)
    print("empty stations:", empty_stations)
    print("saved rows:", saved_rows)
    print("API request count:", api_request_count)
    print("output root:", args.output_root.resolve())
    print("PASS: ASOS 전체 지점 일자료 수집을 완료했습니다.")

    if not args.skip_final_validation:
        from mvp_pipeline.validate_asos_bronze import (
            print_summary,
            validate_asos_bronze,
        )

        report = validate_asos_bronze(
            input_root=args.output_root,
            stations=stations,
            start_date=args.start_date,
            end_date=args.end_date,
        )
        write_json(args.validation_report, report)
        print()
        print_summary(report)
        print("validation report:", args.validation_report.resolve())
        if report["status"] == "FAIL":
            raise RuntimeError("ASOS Bronze 전체 검증에 실패했습니다.")

        print("PASS: ASOS 수집 후 전체 Bronze 검증을 완료했습니다.")
        if report["status"] == "WARNING":
            print("WARNING: 일부 지점·날짜 결측 또는 기온 논리 경고가 있습니다.")


if __name__ == "__main__":
    main()
