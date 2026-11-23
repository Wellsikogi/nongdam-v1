"""
경매원천 광주·전남 산지 표기 변경 검증.

2026-06-25와 2026-08-25의 서울가락시장 경매원천정보 전체를
페이지당 1,000건씩 조회한다. 산지코드와 산지명을 비교해 광주와
전남이 별도로 내려오는지, 통합지역명으로 바뀌었는지 확인한다.
"""

import json
import math
import os
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import requests

AUCTION_URL = "https://apis.data.go.kr/B552845/katOrigin/trades"
WHOLESALE_MARKET_CODE = "110001"
PAGE_SIZE = 1000
COMPARE_DATES = {
    "before": "2026-06-25",
    "recent": "2026-08-25",
}
ORIGIN_KEYWORDS = {"광주", "전남", "전라남도"}


def configure_utf8_stdio():
    """컨테이너의 표준출력과 표준에러를 UTF-8로 고정한다."""
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name)
        reconfigure = getattr(stream, "reconfigure", None)

        if reconfigure is not None:
            reconfigure(
                encoding="utf-8",
                errors="strict",
                line_buffering=True,
            )


def normalize_items(value):
    """단일 객체 또는 배열로 오는 item을 리스트로 변환한다."""
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        return [value]
    raise TypeError(f"예상하지 못한 item 타입: {type(value).__name__}")


def fetch_page(
    session,
    service_key,
    settlement_date,
    page_no,
):
    """특정 정산일자의 경매원천정보 한 페이지를 요청한다."""
    params = {
        "serviceKey": service_key,
        "pageNo": str(page_no),
        "numOfRows": str(PAGE_SIZE),
        "returnType": "json",
        "cond[trd_clcln_ymd::EQ]": settlement_date,
        "cond[whsl_mrkt_cd::EQ]": WHOLESALE_MARKET_CODE,
    }
    response = session.get(
        AUCTION_URL,
        params=params,
        timeout=60,
    )
    response.encoding = "utf-8"

    if response.status_code != 200:
        print("HTTP status:", response.status_code)
        print(response.text[:3000])
        raise RuntimeError(f"{settlement_date} {page_no}페이지 HTTP 요청 실패")

    try:
        payload = response.json()
    except requests.exceptions.JSONDecodeError:
        print("JSON이 아닌 응답입니다:")
        print(response.text[:3000])
        raise

    root = payload.get("response", payload)
    header = root.get("header", {})
    body = root.get("body", {})
    result_code = str(header.get("resultCode", ""))
    result_msg = header.get("resultMsg")

    if result_code not in {"0", "00", "INFO-0"}:
        raise RuntimeError(
            f"{settlement_date} {page_no}페이지 API 실패: {result_code} / {result_msg}"
        )

    items_container = body.get("items") or {}
    return body, normalize_items(items_container.get("item"))


def fetch_all_items(
    session,
    service_key,
    settlement_date,
):
    """특정 날짜의 경매원천정보 전체 페이지를 요청한다."""
    first_body, first_items = fetch_page(
        session=session,
        service_key=service_key,
        settlement_date=settlement_date,
        page_no=1,
    )
    total_count = int(first_body.get("totalCount", 0))
    total_pages = math.ceil(total_count / PAGE_SIZE)

    print()
    print("settlement date:", settlement_date)
    print("totalCount:", total_count)
    print("total pages:", total_pages)
    print(f"page 1/{total_pages}: {len(first_items)}건, 누적 {len(first_items)}건")

    all_items = list(first_items)
    for page_no in range(2, total_pages + 1):
        _, page_items = fetch_page(
            session=session,
            service_key=service_key,
            settlement_date=settlement_date,
            page_no=page_no,
        )
        all_items.extend(page_items)
        print(
            f"page {page_no}/{total_pages}: "
            f"{len(page_items)}건, 누적 {len(all_items)}건"
        )
        time.sleep(0.1)

    if len(all_items) != total_count:
        raise RuntimeError(
            f"{settlement_date}: totalCount와 실제 수신 건수가 다릅니다."
        )
    return all_items


def build_origin_summary(items):
    """산지코드·산지명별 건수를 집계하고 대상 지역을 찾는다."""
    origin_counts = Counter()
    for item in items:
        origin_code = str(item.get("plor_cd", "")).strip()
        origin_name = str(item.get("plor_nm", "")).strip()
        if origin_code and origin_name:
            origin_counts[(origin_code, origin_name)] += 1

    matched_origins = []
    for (origin_code, origin_name), count in sorted(origin_counts.items()):
        if any(keyword in origin_name for keyword in ORIGIN_KEYWORDS):
            matched_origins.append(
                {
                    "origin_code": origin_code,
                    "origin_name": origin_name,
                    "row_count": count,
                }
            )
    return origin_counts, matched_origins


def build_code_name_mapping(origin_counts):
    """산지코드별로 관측된 산지명 집합을 만든다."""
    mapping = defaultdict(set)
    for origin_code, origin_name in origin_counts:
        mapping[origin_code].add(origin_name)
    return mapping


def main():
    configure_utf8_stdio()
    service_key = os.getenv("PUBLIC_DATA_KEY")
    if not service_key:
        raise RuntimeError("PUBLIC_DATA_KEY가 없습니다.")

    print("stdout encoding:", sys.stdout.encoding)
    session = requests.Session()
    all_results = {}
    origin_counts_by_period = {}

    for period_name, settlement_date in COMPARE_DATES.items():
        items = fetch_all_items(
            session=session,
            service_key=service_key,
            settlement_date=settlement_date,
        )
        origin_counts, matched_origins = build_origin_summary(items)
        origin_counts_by_period[period_name] = origin_counts
        all_results[period_name] = {
            "settlement_date": settlement_date,
            "total_rows": len(items),
            "matched_origins": matched_origins,
        }

        print()
        print(f"--- {period_name}: {settlement_date} ---")
        print("광주·전남 관련 산지 수:", len(matched_origins))
        for origin in matched_origins:
            print(
                origin["origin_code"],
                origin["origin_name"],
                f"rows={origin['row_count']}",
            )

    before_mapping = build_code_name_mapping(origin_counts_by_period["before"])
    recent_mapping = build_code_name_mapping(origin_counts_by_period["recent"])
    changed_codes = []
    common_codes = set(before_mapping) & set(recent_mapping)

    for origin_code in sorted(common_codes):
        before_names = sorted(before_mapping[origin_code])
        recent_names = sorted(recent_mapping[origin_code])
        if before_names != recent_names:
            changed_codes.append(
                {
                    "origin_code": origin_code,
                    "before_names": before_names,
                    "recent_names": recent_names,
                }
            )

    all_results["changed_origin_codes"] = changed_codes
    print()
    print("--- Changed origin code names ---")
    print("changed code count:", len(changed_codes))
    for changed in changed_codes:
        print(
            changed["origin_code"],
            "before:",
            changed["before_names"],
            "recent:",
            changed["recent_names"],
        )

    recent_names = {
        row["origin_name"] for row in all_results["recent"]["matched_origins"]
    }
    # '경기도 광주시'를 광주광역시로 오인하지 않도록
    # 과거 광역 행정구역명의 접두어를 기준으로 판정한다.
    has_gwangju = any(name.startswith("광주광역시 ") for name in recent_names)
    has_jeonnam = any(
        name.startswith("전라남도 ") or name.startswith("전남 ")
        for name in recent_names
    )
    combined_names = sorted(
        name for name in recent_names if name.startswith("전남광주통합특별시 ")
    )

    print()
    print("--- Recent naming assessment ---")
    print("separate Gwangju found:", has_gwangju)
    print("separate Jeonnam found:", has_jeonnam)
    print("combined names:", combined_names)

    if has_gwangju and has_jeonnam and not combined_names:
        print("CASE 1 후보: 광주와 전남이 최근 데이터에서도 별도로 내려옵니다.")
    elif combined_names:
        print(
            "CASE 2/3 후보: 통합지역명이 발견됐습니다. "
            "하위 시군구와 산지코드를 확인해야 합니다."
        )
    else:
        print("INCOMPLETE: 해당 날짜·시장에서 광주·전남 산지를 충분히 찾지 못했습니다.")

    sample_dir = Path("sample_data")
    sample_dir.mkdir(parents=True, exist_ok=True)
    result_path = sample_dir / "auction_origin_history_validation.json"
    result_path.write_text(
        json.dumps(
            all_results,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print("validation result:", result_path.resolve())


if __name__ == "__main__":
    main()
