#!/usr/bin/env python3
"""프로젝트 패키지와 Docker 없이 실행하는 팀 분산 경매원천 수집기."""

import argparse
import getpass
import hashlib
import json
import math
import os
import sys
import time
from calendar import monthrange
from datetime import date, datetime, timedelta, timezone
from pathlib import Path


def configure_utf8_stdio():
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name)
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


# requests가 설치되지 않은 첫 실행의 안내도 Windows에서 한글이 깨지지 않게 한다.
configure_utf8_stdio()

try:
    import requests
    from requests.adapters import HTTPAdapter
    from urllib3.util.retry import Retry
except ModuleNotFoundError:
    print("requests 라이브러리가 없습니다.")
    print('먼저 실행하세요: python -m pip install "requests>=2.31,<3"')
    raise SystemExit(1) from None


API_URL = "https://apis.data.go.kr/B552845/katOrigin/trades"
BRONZE_VERSION = "auction_bronze_v2"
PAGE_SIZE = 1000
REQUEST_INTERVAL_SECONDS = 1.0
SEOUL_TZ = timezone(timedelta(hours=9), name="Asia/Seoul")

# 로컬에 이미 36개 수집분류로 완료된 9개월은 다시 수집하지 않는다.
COMPLETED_MONTHS = {
    "2023-08",
    "2023-09",
    "2023-10",
    "2024-08",
    "2024-09",
    "2024-10",
    "2025-08",
    "2025-09",
    "2025-10",
}

# 운영 학습기간의 남은 27개월은 A~F가 나누고, 데이터 담당자는 가격
# 가중치의 선행기간으로 필요한 2022년 추가 32개 수집분류도 Y2022로 받는다.
# 각 범위는 월 경계에 맞춘다.
ASSIGNMENTS = {
    "A": (("2023-11-01", "2024-03-31"),),
    "B": (("2024-04-01", "2024-07-31"),),
    "C": (("2024-11-01", "2025-03-31"),),
    "D": (("2025-04-01", "2025-07-31"),),
    "E": (("2025-11-01", "2026-03-31"),),
    "F": (("2026-04-01", "2026-07-31"),),
    "Y2022": (("2022-01-01", "2022-12-31"),),
    "Y22A": (("2022-01-01", "2022-12-31"),),
    "Y22B": (("2022-01-01", "2022-12-31"),),
    "Y22C": (("2022-01-01", "2022-12-31"),),
    "Y22D": (("2022-01-01", "2022-12-31"),),
    "Y22E": (("2022-01-01", "2022-12-31"),),
    "Y22F": (("2022-01-01", "2022-12-31"),),
}

# 2026-09-14에 검증된 2022년 완료 prefix는 1~4,627번이다. 남은 canonical
# 파티션 4,628~12,672를 사용자 포함 6명이 겹치지 않게 나눈다. 번호는
# 월 → MARKETS 순서 → COLLECTIONS 순서의 1-based index다.
Y2022_TEAM_PARTITION_BOUNDS = {
    "Y22A": (4628, 5968),
    "Y22B": (5969, 7309),
    "Y22C": (7310, 8650),
    "Y22D": (8651, 9991),
    "Y22E": (9992, 11332),
    "Y22F": (11333, 12672),
}

MARKETS = (
    ("110001", "서울가락"),
    ("110008", "서울강서"),
    ("210001", "부산엄궁"),
    ("210005", "부산국제수산"),
    ("210009", "부산반여"),
    ("220001", "대구북부"),
    ("230001", "인천남촌"),
    ("230003", "인천삼산"),
    ("240001", "광주각화"),
    ("240004", "광주서부"),
    ("250001", "대전오정"),
    ("250003", "대전노은"),
    ("310101", "수원"),
    ("310401", "안양"),
    ("310901", "안산"),
    ("311201", "구리"),
    ("320101", "춘천"),
    ("320201", "원주"),
    ("320301", "강릉"),
    ("330101", "청주"),
    ("330201", "충주"),
    ("340101", "천안"),
    ("350101", "전주"),
    ("350301", "익산"),
    ("350402", "정읍"),
    ("360301", "순천"),
    ("370101", "포항"),
    ("370401", "안동"),
    ("371501", "구미"),
    ("380101", "창원팔용"),
    ("380201", "울산"),
    ("380303", "창원내서"),
    ("380401", "진주"),
)

# 완료된 분산 백필의 파티션 번호와 재현성을 위해 당시 수집 범위를 보존한다.
# 현재 비활성인 SESAME도 이 역사 범위에는 포함하지만 운영 일일 수집에서는 제외한다.
# 배추·사과·양파·딸기 대분류는 기존 36개월 원본에 있으므로 제외한다.
# CABBAGE_YOUNG은 기존 배추와 다른 API 중분류라 추가 수집 대상이다.
COLLECTIONS = (
    ("SOYBEAN", "콩", "03", "01", ("SOYBEAN",)),
    ("SESAME", "참깨", "16", "01", ("SESAME",)),
    ("RED_BEAN", "팥", "03", "02", ("RED_BEAN",)),
    ("PEANUT", "땅콩", "16", "03", ("PEANUT",)),
    ("MUNG_BEAN", "녹두", "03", "03", ("MUNG_BEAN",)),
    ("GARLIC", "마늘", "12", "09", ("GARLIC",)),
    ("SWEET_POTATO", "고구마", "05", "02", ("SWEET_POTATO",)),
    (
        "KING_OYSTER_MUSHROOM",
        "새송이버섯",
        "17",
        "11",
        ("KING_OYSTER_MUSHROOM",),
    ),
    ("CABBAGE_YOUNG", "얼갈이·알배기배추", "10", "02", ("CABBAGE",)),
    ("GINGER", "생강", "12", "10", ("GINGER",)),
    ("CHERRY_TOMATO", "방울토마토", "08", "06", ("CHERRY_TOMATO",)),
    ("WATER_PARSLEY", "미나리", "10", "09", ("WATER_PARSLEY",)),
    ("POTATO", "감자", "05", "01", ("POTATO",)),
    ("WATERMELON", "수박", "08", "01", ("WATERMELON",)),
    ("PERILLA_LEAF", "깻잎", "10", "11", ("PERILLA_LEAF",)),
    ("BROCCOLI", "브로콜리", "13", "06", ("BROCCOLI",)),
    ("OYSTER_MUSHROOM", "느타리버섯", "17", "01", ("OYSTER_MUSHROOM",)),
    ("PEAR", "배", "06", "02", ("PEAR",)),
    ("MELON", "멜론", "08", "05", ("MELON",)),
    ("ENOKI_MUSHROOM", "팽이버섯", "17", "05", ("ENOKI_MUSHROOM",)),
    ("PAPRIKA", "파프리카", "13", "26", ("PAPRIKA",)),
    ("CUCUMBER", "오이", "09", "01", ("CUCUMBER",)),
    ("PUMPKIN", "호박", "09", "02", ("AEHOBAK", "ZUCCHINI")),
    ("SPINACH", "시금치", "10", "08", ("SPINACH",)),
    ("GREEN_ONION", "대파", "12", "02", ("GREEN_ONION",)),
    ("SCALLION", "쪽파", "12", "03", ("SCALLION",)),
    ("CABBAGE_ROUND", "양배추", "10", "04", ("CABBAGE_ROUND",)),
    ("GREEN_PEPPER", "피망", "13", "02", ("GREEN_PEPPER",)),
    ("TOMATO", "토마토", "08", "03", ("TOMATO",)),
    ("RADISH", "무", "11", "01", ("RADISH",)),
    ("LETTUCE", "상추", "10", "05", ("LETTUCE",)),
    ("CARROT", "당근", "11", "03", ("CARROT",)),
)


class DailyQuotaExceeded(RuntimeError):
    """일일 호출 한도에 도달했을 때 안전하게 중단하기 위한 예외."""


class ApiResponseError(RuntimeError):
    """인증키가 포함된 URL을 노출하지 않는 API 응답 오류."""


def parse_args():
    parser = argparse.ArgumentParser(description="팀 분산용 과거 경매원천 수집기")
    parser.add_argument(
        "worker",
        choices=tuple(ASSIGNMENTS),
        help="담당 코드. 2022년 6명 분산수집은 Y22A~Y22F 사용",
    )
    parser.add_argument(
        "--status-only",
        action="store_true",
        help="API를 호출하지 않고 저장분의 SHA-256까지 검증",
    )
    parser.add_argument(
        "--output-root",
        type=Path,
        default=None,
        help="결과 폴더. 일반 팀원은 지정하지 않음",
    )
    return parser.parse_args()


def default_output_root():
    return Path(__file__).resolve().parent / "auction_output"


def parse_date(value):
    return datetime.strptime(value, "%Y-%m-%d").date()


def iter_month_ranges(ranges):
    for start_text, end_text in ranges:
        current = parse_date(start_text)
        end = parse_date(end_text)
        while current <= end:
            last_day = monthrange(current.year, current.month)[1]
            month_end = date(current.year, current.month, last_day)
            yield current, min(month_end, end)
            if current.month == 12:
                current = date(current.year + 1, 1, 1)
            else:
                current = date(current.year, current.month + 1, 1)


def collection_record(row):
    code, name, large_code, middle_code, targets = row
    return {
        "collection_code": code,
        "collection_name": name,
        "auction_lclsf_cd": large_code,
        "auction_mclsf_cd": middle_code,
        "target_item_codes": targets,
    }


def output_path(output_root, request_start, market_code, collection_code):
    return (
        output_root
        / f"year={request_start.year:04d}"
        / f"month={request_start.month:02d}"
        / f"market={market_code}"
        / f"item={collection_code}.json"
    )


def marker_path(path):
    return path.with_suffix(".done")


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def completed_partition(path, expected, verify_hash=False):
    done_path = marker_path(path)
    if not path.is_file() or not done_path.is_file():
        return False
    try:
        marker = json.loads(done_path.read_text(encoding="utf-8"))
        stat = path.stat()
    except (OSError, json.JSONDecodeError):
        return False
    checks = (
        marker.get("bronze_version") == BRONZE_VERSION,
        marker.get("request_start_date") == str(expected["request_start"]),
        marker.get("request_end_date") == str(expected["request_end"]),
        marker.get("market_code") == expected["market_code"],
        marker.get("collection_code") == expected["collection_code"],
        marker.get("file_size") == stat.st_size,
        isinstance(marker.get("sha256"), str),
    )
    if not all(checks):
        return False
    return not verify_hash or marker["sha256"] == sha256_file(path)


def write_completion_marker(path, expected, content_sha256=None):
    if content_sha256 is None:
        content_sha256 = sha256_file(path)
    marker = {
        "bronze_version": BRONZE_VERSION,
        "request_start_date": str(expected["request_start"]),
        "request_end_date": str(expected["request_end"]),
        "market_code": expected["market_code"],
        "collection_code": expected["collection_code"],
        "file_size": path.stat().st_size,
        "sha256": content_sha256,
    }
    marker_temporary = marker_path(path).with_suffix(".done.tmp")
    marker_temporary.write_text(
        json.dumps(marker, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    marker_temporary.replace(marker_path(path))


def write_payload_atomic(path, payload, expected):
    path.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    temporary_path = path.with_suffix(".json.tmp")
    temporary_path.write_bytes(content)
    temporary_path.replace(path)
    write_completion_marker(
        path,
        expected,
        content_sha256=hashlib.sha256(content).hexdigest(),
    )


def adopt_existing_partition(path, expected):
    """기존 프로젝트 수집기가 만든 완전한 JSON에 완료 표식을 추가한다."""
    if not path.is_file() or marker_path(path).exists():
        return False
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        metadata = payload.get("metadata") or {}
        rows = payload.get("rows")
        total_count = int(metadata.get("total_count"))
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return False
    collection = expected["collection"]
    checks = (
        isinstance(rows, list),
        len(rows) == total_count if isinstance(rows, list) else False,
        str(metadata.get("request_start_date", "")) == str(expected["request_start"]),
        str(metadata.get("request_end_date", "")) == str(expected["request_end"]),
        str(metadata.get("market_code", "")) == expected["market_code"],
        str(metadata.get("collection_code", metadata.get("item_code", "")))
        == collection["collection_code"],
        str(metadata.get("auction_lclsf_cd", "")) == collection["auction_lclsf_cd"],
        str(metadata.get("auction_mclsf_cd", "")) == collection["auction_mclsf_cd"],
    )
    if not all(checks):
        return False
    validate_rows(rows, expected)
    write_completion_marker(path, expected)
    return True


def create_session():
    retry = Retry(
        total=4,
        connect=4,
        read=4,
        status=4,
        backoff_factor=1.0,
        status_forcelist=(500, 502, 503, 504),
        allowed_methods=frozenset({"GET"}),
        respect_retry_after_header=True,
    )
    adapter = HTTPAdapter(max_retries=retry, pool_connections=2, pool_maxsize=2)
    session = requests.Session()
    session.mount("https://", adapter)
    return session


def normalized_items(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        return [value]
    raise ApiResponseError(f"예상하지 못한 item 형식: {type(value).__name__}")


def parse_api_payload(payload):
    if not isinstance(payload, dict):
        raise ApiResponseError(f"예상하지 못한 API 응답 형식: {type(payload).__name__}")
    root = payload.get("response", payload)
    header = root.get("header") or {}
    body = root.get("body") or {}
    result_code = str(header.get("resultCode", "")).strip()
    result_message = str(header.get("resultMsg", "")).strip()

    service_error = payload.get("OpenAPI_ServiceResponse") or {}
    common_header = service_error.get("cmmMsgHeader") or {}
    reason_code = str(common_header.get("returnReasonCode", "")).strip()
    auth_message = str(common_header.get("returnAuthMsg", "")).strip()
    error_message = " ".join((result_message, auth_message)).upper()

    if result_code not in {"0", "00", "INFO-0"}:
        if result_code == "22" or reason_code == "22" or "LIMIT" in error_message:
            raise DailyQuotaExceeded("공공데이터포털 일일 호출 한도에 도달했습니다.")
        raise ApiResponseError(
            f"공공데이터 API 오류: {result_code or reason_code or 'UNKNOWN'} / "
            f"{result_message or auth_message or '메시지 없음'}"
        )

    items_container = body.get("items") or {}
    try:
        total_count = int(body.get("totalCount", 0))
    except (TypeError, ValueError) as error:
        raise ApiResponseError("API totalCount를 정수로 해석할 수 없습니다.") from error
    return total_count, normalized_items(items_container.get("item"))


def fetch_page(session, service_key, expected, page_no):
    collection = expected["collection"]
    params = {
        "serviceKey": service_key,
        "pageNo": str(page_no),
        "numOfRows": str(PAGE_SIZE),
        "returnType": "json",
        "cond[trd_clcln_ymd::GTE]": str(expected["request_start"]),
        "cond[trd_clcln_ymd::LTE]": str(expected["request_end"]),
        "cond[whsl_mrkt_cd::EQ]": expected["market_code"],
        "cond[gds_lclsf_cd::EQ]": collection["auction_lclsf_cd"],
        "cond[gds_mclsf_cd::EQ]": collection["auction_mclsf_cd"],
    }
    try:
        response = session.get(API_URL, params=params, timeout=(10, 90))
    except requests.exceptions.RequestException:
        # requests 예외에는 서비스키가 포함된 최종 URL이 들어갈 수 있으므로
        # 원본 예외를 연결하지 않고 안전한 메시지만 외부에 전달한다.
        raise ApiResponseError(
            "경매 API 네트워크 요청에 실패했습니다. 인터넷 연결 후 다시 실행하세요."
        ) from None
    if response.status_code == 429:
        raise DailyQuotaExceeded("HTTP 429: 호출 한도에 도달했습니다.")
    if response.status_code != 200:
        try:
            parse_api_payload(response.json())
        except DailyQuotaExceeded:
            raise
        except ApiResponseError as error:
            raise ApiResponseError(
                f"경매 API HTTP 오류 {response.status_code}: {error}"
            ) from None
        except requests.exceptions.JSONDecodeError:
            pass
        raise ApiResponseError(f"경매 API HTTP 오류: {response.status_code}")
    try:
        return parse_api_payload(response.json())
    except requests.exceptions.JSONDecodeError as error:
        raise ApiResponseError("경매 API가 JSON이 아닌 응답을 반환했습니다.") from error


def validate_rows(rows, expected):
    collection = expected["collection"]
    start_text = str(expected["request_start"])
    end_text = str(expected["request_end"])
    for index, row in enumerate(rows):
        actual_date = str(row.get("trd_clcln_ymd", "")).strip()
        checks = (
            start_text <= actual_date <= end_text,
            str(row.get("whsl_mrkt_cd", "")).strip() == expected["market_code"],
            str(row.get("gds_lclsf_cd", "")).strip() == collection["auction_lclsf_cd"],
            str(row.get("gds_mclsf_cd", "")).strip() == collection["auction_mclsf_cd"],
        )
        if not all(checks):
            raise ApiResponseError(
                f"요청 범위와 다른 경매 행이 있습니다: row_index={index}"
            )


def collect_partition(session, service_key, expected):
    total_count, first_rows = fetch_page(session, service_key, expected, 1)
    total_pages = math.ceil(total_count / PAGE_SIZE) if total_count else 0
    rows = list(first_rows)
    for page_no in range(2, total_pages + 1):
        time.sleep(REQUEST_INTERVAL_SECONDS)
        page_total, page_rows = fetch_page(session, service_key, expected, page_no)
        if page_total != total_count:
            raise ApiResponseError(
                f"페이지 수집 중 totalCount 변경: {total_count} -> {page_total}"
            )
        rows.extend(page_rows)
    if len(rows) != total_count:
        raise ApiResponseError(
            f"수집 건수 불일치: totalCount={total_count}, received={len(rows)}"
        )
    validate_rows(rows, expected)
    collection = expected["collection"]
    return {
        "metadata": {
            "bronze_version": BRONZE_VERSION,
            "request_start_date": str(expected["request_start"]),
            "request_end_date": str(expected["request_end"]),
            "market_code": expected["market_code"],
            "market_name": expected["market_name"],
            "item_code": collection["collection_code"],
            "item_name": collection["collection_name"],
            "collection_code": collection["collection_code"],
            "collection_name": collection["collection_name"],
            "target_item_codes": list(collection["target_item_codes"]),
            "auction_lclsf_cd": collection["auction_lclsf_cd"],
            "auction_mclsf_cd": collection["auction_mclsf_cd"],
            "total_count": total_count,
            "total_pages": total_pages,
            "api_request_count": max(1, total_pages),
            "collected_at": datetime.now(SEOUL_TZ).isoformat(timespec="seconds"),
            "timezone": "Asia/Seoul",
            "collector": "collect_auction_standalone.py",
        },
        "rows": rows,
    }


def iter_expected_partitions(worker):
    bounds = Y2022_TEAM_PARTITION_BOUNDS.get(worker)
    canonical_index = 0
    for request_start, request_end in iter_month_ranges(ASSIGNMENTS[worker]):
        for market_code, market_name in MARKETS:
            for row in COLLECTIONS:
                canonical_index += 1
                if bounds and not bounds[0] <= canonical_index <= bounds[1]:
                    continue
                collection = collection_record(row)
                yield {
                    "request_start": request_start,
                    "request_end": request_end,
                    "market_code": market_code,
                    "market_name": market_name,
                    "collection_code": collection["collection_code"],
                    "collection": collection,
                }


def write_status(output_root, worker, verify_hash):
    expected = list(iter_expected_partitions(worker))
    completed = 0
    invalid_samples = []
    for partition in expected:
        path = output_path(
            output_root,
            partition["request_start"],
            partition["market_code"],
            partition["collection_code"],
        )
        if completed_partition(path, partition, verify_hash=verify_hash):
            completed += 1
        elif len(invalid_samples) < 10:
            invalid_samples.append(str(path.relative_to(output_root)))
    report = {
        "worker": worker,
        "expected_partitions": len(expected),
        "completed_partitions": completed,
        "remaining_partitions": len(expected) - completed,
        "completion_rate": round(completed / len(expected), 6),
        "content_hash_verified": verify_hash,
        "invalid_or_missing_samples": invalid_samples,
        "status": "PASS" if completed == len(expected) else "INCOMPLETE",
    }
    report_path = output_root / f"worker_{worker}_status.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("=" * 60)
    print(f"담당 코드: {worker}")
    print(f"완료 파티션: {completed}/{len(expected)}")
    print(f"남은 파티션: {len(expected) - completed}")
    print(f"진행률: {report['completion_rate'] * 100:.2f}%")
    print(f"상태 보고서: {report_path}")
    if report["status"] == "PASS":
        print("PASS: 담당 범위 수집이 모두 완료됐습니다.")
    else:
        print("INCOMPLETE: 같은 명령을 다시 실행하면 이어서 수집합니다.")
    return report


def read_service_key():
    key = os.getenv("PUBLIC_DATA_KEY", "").strip()
    if not key:
        key = getpass.getpass(
            "본인의 공공데이터포털 경매원천 API 서비스키를 붙여넣고 Enter: "
        ).strip()
    if not key:
        raise ApiResponseError("서비스키가 비어 있습니다.")
    return key


def main():
    configure_utf8_stdio()
    args = parse_args()
    output_root = (args.output_root or default_output_root()).resolve()
    if args.status_only:
        write_status(output_root, args.worker, verify_hash=True)
        return 0

    service_key = read_service_key()
    partitions = list(iter_expected_partitions(args.worker))
    print("=" * 60)
    print("전국 공영도매시장 경매원천 팀 분산 수집")
    print(f"담당 코드: {args.worker}")
    print(f"담당 기간: {ASSIGNMENTS[args.worker]}")
    bounds = Y2022_TEAM_PARTITION_BOUNDS.get(args.worker)
    if bounds:
        print(f"2022 canonical 담당 번호: {bounds[0]}~{bounds[1]}")
    print(f"시장 수: {len(MARKETS)}")
    print(f"추가 수집분류 수: {len(COLLECTIONS)}")
    print(f"예상 파티션 수: {len(partitions)}")
    print(f"저장 위치: {output_root}")
    print("기존 완료 파일은 자동으로 건너뜁니다.")
    print("=" * 60)

    session = create_session()
    newly_saved = 0
    try:
        for number, partition in enumerate(partitions, start=1):
            path = output_path(
                output_root,
                partition["request_start"],
                partition["market_code"],
                partition["collection_code"],
            )
            if not marker_path(path).exists() and path.exists():
                if adopt_existing_partition(path, partition):
                    print(f"ADOPT: 기존 정상 파일을 이어받았습니다: {path}")
                else:
                    raise ApiResponseError(
                        f"기존 JSON을 정상 완료 파일로 확인할 수 없습니다: {path}"
                    )
            if completed_partition(path, partition):
                continue
            print(
                f"[{number}/{len(partitions)}] "
                f"{partition['request_start']:%Y-%m} / "
                f"{partition['market_name']} / "
                f"{partition['collection']['collection_name']}"
            )
            payload = collect_partition(session, service_key, partition)
            write_payload_atomic(path, payload, partition)
            newly_saved += 1
            print(
                f"  SAVED: rows={payload['metadata']['total_count']}, "
                f"requests={payload['metadata']['api_request_count']}"
            )
            time.sleep(REQUEST_INTERVAL_SECONDS)
    except DailyQuotaExceeded:
        print()
        print("오늘의 API 호출 한도에 도달했습니다. 정상적으로 중단합니다.")
        print(
            f"다음 날 `python collect_auction_standalone.py {args.worker}`를 "
            "다시 실행하세요."
        )
        write_status(output_root, args.worker, verify_hash=False)
        return 0
    except KeyboardInterrupt:
        print()
        print("사용자가 중단했습니다. 같은 명령을 실행하면 이어서 수집합니다.")
        write_status(output_root, args.worker, verify_hash=False)
        return 130
    except ApiResponseError as error:
        print()
        print(f"ERROR: {error}")
        print(
            "저장 완료된 파티션은 유지됩니다. 원인을 해결한 뒤 같은 명령을 실행하세요."
        )
        write_status(output_root, args.worker, verify_hash=False)
        return 1
    finally:
        session.close()
        service_key = ""
        os.environ.pop("PUBLIC_DATA_KEY", None)

    print(f"이번 실행에서 새로 저장한 파티션: {newly_saved}")
    write_status(output_root, args.worker, verify_hash=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
