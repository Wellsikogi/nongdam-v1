"""기간별 소매·중도매 가격 API의 전체 페이지를 Bronze JSON으로 수집한다."""

import argparse
import math
import os
import time
from datetime import datetime
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from mvp_pipeline.common import (
    configure_utf8_stdio,
    now_seoul_iso,
    parse_openapi_payload,
    write_json,
)
from mvp_pipeline.reference_data import (
    DEFAULT_OPERATIONAL_ITEM_SCOPE,
    load_operational_item_scope,
)

ENDPOINTS = {
    "retail": "https://apis.data.go.kr/B552845/periodRetail/price",
    "wholesale": "https://apis.data.go.kr/B552845/periodWholesale/price",
}
PRICE_SOURCES = tuple(ENDPOINTS)
DEFAULT_PRICE_SOURCES = ("wholesale",)


def add_sources_argument(parser):
    parser.add_argument(
        "--sources",
        nargs="+",
        choices=PRICE_SOURCES,
        default=list(DEFAULT_PRICE_SOURCES),
        help="수집할 가격 출처. 기본은 중도매(wholesale)만 수집",
    )


def normalize_sources(sources):
    selected = tuple(source for source in PRICE_SOURCES if source in set(sources))
    if not selected:
        raise ValueError("sources에 retail 또는 wholesale 중 하나 이상이 필요합니다.")
    return selected


def parse_args():
    parser = argparse.ArgumentParser(
        description="aT 소매·중도매 가격 원본 전체 페이지 수집"
    )
    parser.add_argument("--start-date", required=True, help="YYYYMMDD")
    parser.add_argument("--end-date", required=True, help="YYYYMMDD")
    parser.add_argument("--page-size", type=int, default=1000)
    parser.add_argument("--request-interval", type=float, default=0.15)
    parser.add_argument("--output", type=Path)
    add_sources_argument(parser)
    parser.add_argument(
        "--operational-item-config",
        type=Path,
        default=DEFAULT_OPERATIONAL_ITEM_SCOPE,
        help="최종 운영 품목 기준 CSV",
    )
    return parser.parse_args()


def validate_date_range(start_date, end_date):
    start = datetime.strptime(start_date, "%Y%m%d").date()
    end = datetime.strptime(end_date, "%Y%m%d").date()
    if start > end:
        raise ValueError("start-date는 end-date보다 늦을 수 없습니다.")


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
    session.mount("https://", HTTPAdapter(max_retries=retry))
    return session


def fetch_page(
    session,
    endpoint,
    service_key,
    start_date,
    end_date,
    page_no,
    page_size,
):
    response = session.get(
        endpoint,
        params={
            "serviceKey": service_key,
            "pageNo": str(page_no),
            "numOfRows": str(page_size),
            "cond[exmn_ymd::GTE]": start_date,
            "cond[exmn_ymd::LTE]": end_date,
            "returnType": "JSON",
        },
        timeout=(10, 60),
    )
    response.encoding = "utf-8"
    if response.status_code != 200:
        print("API error response:")
        print(response.text[:1000])
        raise RuntimeError(f"가격 API HTTP 오류: {response.status_code}")

    try:
        payload = response.json()
    except requests.exceptions.JSONDecodeError:
        print("JSON이 아닌 API 응답입니다:")
        print(response.text[:1000])
        raise
    body, items = parse_openapi_payload(payload)
    return int(body.get("totalCount", 0)), items


def collect_source(
    session,
    source,
    service_key,
    start_date,
    end_date,
    page_size,
    request_interval,
):
    endpoint = ENDPOINTS[source]
    total_count, first_items = fetch_page(
        session,
        endpoint,
        service_key,
        start_date,
        end_date,
        1,
        page_size,
    )
    total_pages = math.ceil(total_count / page_size) if total_count else 0
    rows = list(first_items)
    print(f"{source} page 1/{max(total_pages, 1)}: {len(first_items)}건")

    for page_no in range(2, total_pages + 1):
        if request_interval > 0:
            time.sleep(request_interval)
        page_total, page_items = fetch_page(
            session,
            endpoint,
            service_key,
            start_date,
            end_date,
            page_no,
            page_size,
        )
        if page_total != total_count:
            raise RuntimeError(
                f"{source} 수집 중 totalCount가 "
                f"{total_count}에서 {page_total}로 바뀌었습니다."
            )
        rows.extend(page_items)
        print(
            f"{source} page {page_no}/{total_pages}: "
            f"{len(page_items)}건, 누적 {len(rows)}건"
        )

    if len(rows) != total_count:
        raise RuntimeError(
            f"{source} 건수 불일치: totalCount={total_count}, received={len(rows)}"
        )
    return rows


def main():
    configure_utf8_stdio()
    args = parse_args()
    validate_date_range(args.start_date, args.end_date)
    if args.page_size < 1 or args.page_size > 1000:
        raise ValueError("page-size는 1~1000이어야 합니다.")

    service_key = os.getenv("PUBLIC_DATA_KEY")
    if not service_key:
        raise RuntimeError(
            "PUBLIC_DATA_KEY가 없습니다. Docker 실행 시 data-infra/.env를 연결하세요."
        )

    output_path = args.output or Path(
        f"data/mvp/bronze/prices/prices_{args.start_date}_{args.end_date}.json"
    )
    operational_items = load_operational_item_scope(args.operational_item_config)
    active_price_item_codes = sorted(
        {
            price_item_code
            for item in operational_items
            for price_item_code in item["price_item_codes"]
        }
    )
    session = create_session()
    sources = normalize_sources(args.sources)
    # 미수집 출처도 빈 배열로 남겨 기존 Bronze 형식을 읽는 코드와 호환한다.
    collected = {f"{source}_rows": [] for source in PRICE_SOURCES}
    for source in sources:
        collected[f"{source}_rows"] = collect_source(
            session=session,
            source=source,
            service_key=service_key,
            start_date=args.start_date,
            end_date=args.end_date,
            page_size=args.page_size,
            request_interval=args.request_interval,
        )

    payload = {
        "metadata": {
            "start_date": args.start_date,
            "end_date": args.end_date,
            "collected_at": now_seoul_iso(),
            "timezone": "Asia/Seoul",
            "page_size": args.page_size,
            "sources": list(sources),
            "retail_count": len(collected["retail_rows"]),
            "wholesale_count": len(collected["wholesale_rows"]),
            "active_item_count": len(operational_items),
            "active_item_codes": [item["item_code"] for item in operational_items],
            "active_price_item_codes": active_price_item_codes,
        },
        **collected,
    }
    write_json(output_path, payload)
    print("PASS: 소매·중도매 가격 원본 수집을 완료했습니다.")
    print("raw output:", output_path.resolve())


if __name__ == "__main__":
    main()
