"""
경매원천정보를 날짜 × 도매시장 × 활성 수집분류 단위로 수집한다.

최종 품목과 API 수집분류를 분리한다. 배추처럼 여러 분류를 합치는 품목과
애호박·쥬키니처럼 한 분류에서 나뉘는 품목도 같은 API 요청을 중복하지 않는다.

수집 시장:
- config/auction_market_master.csv에서 활성화된 전국 공영도매시장

저장 단위:
date=YYYY-MM-DD/market=시장코드/item=수집분류코드.json

API 원본 필드는 수정하지 않고 Bronze JSON으로 보존한다.
"""

import argparse
import math
import time
from datetime import datetime, timedelta
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from mvp_pipeline.auction_api_keys import (
    load_auction_service_keys,
    select_auction_service_key,
)
from mvp_pipeline.common import (
    clean,
    configure_utf8_stdio,
    now_seoul_iso,
    parse_openapi_payload,
    write_json,
)
from mvp_pipeline.reference_data import (
    DEFAULT_AUCTION_COLLECTION_SCOPE,
    DEFAULT_AUCTION_MARKET_MASTER,
    DEFAULT_OPERATIONAL_ITEM_SCOPE,
    load_auction_collection_scope,
    load_auction_market_master,
)

AUCTION_URL = "https://apis.data.go.kr/B552845/katOrigin/trades"

DEFAULT_OUTPUT_ROOT = Path("data/mvp/bronze/auction")


def parse_args():
    parser = argparse.ArgumentParser(
        description=("전국 공영도매시장 경매원천정보를 날짜·시장·품목별로 수집")
    )

    parser.add_argument(
        "--start-date",
        required=True,
        help="수집 시작일, 예: 2026-08-01",
    )

    parser.add_argument(
        "--end-date",
        required=True,
        help="수집 종료일, 예: 2026-08-31",
    )

    parser.add_argument(
        "--markets",
        nargs="+",
        help=("수집할 경매시장코드. 생략하면 활성 시장을 모두 수집"),
    )

    parser.add_argument(
        "--market-config",
        type=Path,
        default=DEFAULT_AUCTION_MARKET_MASTER,
        help="전국 공영도매시장 기준 CSV",
    )

    parser.add_argument(
        "--collections",
        "--items",
        dest="collections",
        nargs="+",
        help=(
            "수집할 경매 분류코드. 예: CABBAGE ONION APPLE. "
            "생략하면 활성 수집분류를 모두 수집"
        ),
    )

    parser.add_argument(
        "--collection-config",
        "--item-config",
        dest="collection_config",
        type=Path,
        default=DEFAULT_AUCTION_COLLECTION_SCOPE,
        help="경매 API 대·중분류 수집 기준 CSV",
    )

    parser.add_argument(
        "--operational-item-config",
        type=Path,
        default=DEFAULT_OPERATIONAL_ITEM_SCOPE,
        help="최종 운영 품목 기준 CSV",
    )

    parser.add_argument(
        "--page-size",
        type=int,
        default=1000,
        help="API 한 페이지의 행 수, 기본 1000",
    )

    parser.add_argument(
        "--request-interval",
        type=float,
        default=0.2,
        help="API 요청 사이의 대기시간(초), 기본 0.2초",
    )

    parser.add_argument(
        "--output-root",
        type=Path,
        default=DEFAULT_OUTPUT_ROOT,
        help="Bronze 저장 폴더",
    )

    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="이미 수집한 파일도 다시 수집",
    )

    return parser.parse_args()


def parse_date(value):
    """YYYY-MM-DD 문자열을 날짜 객체로 바꾼다."""
    return datetime.strptime(
        value,
        "%Y-%m-%d",
    ).date()


def iter_dates(start_date, end_date):
    """시작일부터 종료일까지 날짜를 하루씩 반환한다."""
    current_date = start_date

    while current_date <= end_date:
        yield current_date
        current_date += timedelta(days=1)


def create_session():
    """
    일시적인 API 오류가 발생하면 최대 5번 재시도하는
    requests 세션을 만든다.
    """
    retry = Retry(
        total=5,
        connect=5,
        read=5,
        status=5,
        backoff_factor=1.0,
        status_forcelist=(
            500,
            502,
            503,
            504,
        ),
        allowed_methods=frozenset({"GET"}),
        respect_retry_after_header=True,
    )

    adapter = HTTPAdapter(
        max_retries=retry,
        pool_connections=5,
        pool_maxsize=5,
    )

    session = requests.Session()
    session.mount("https://", adapter)

    return session


def fetch_page(
    session,
    service_key,
    settlement_date,
    market_code,
    item,
    page_no,
    page_size,
):
    """
    경매원천 API에서 특정 날짜·시장·품목의
    한 페이지를 요청한다.
    """
    params = {
        "serviceKey": service_key,
        "pageNo": str(page_no),
        "numOfRows": str(page_size),
        "returnType": "json",
        # 거래정산일자
        "cond[trd_clcln_ymd::EQ]": settlement_date,
        # 공영도매시장코드
        "cond[whsl_mrkt_cd::EQ]": market_code,
        # 품목 대분류코드
        "cond[gds_lclsf_cd::EQ]": (item["auction_lclsf_cd"]),
        # 품목 중분류코드
        "cond[gds_mclsf_cd::EQ]": (item["auction_mclsf_cd"]),
    }

    response = session.get(
        AUCTION_URL,
        params=params,
        timeout=(10, 90),
    )

    response.encoding = "utf-8"

    # raise_for_status를 그대로 쓰면 오류 메시지에
    # API 키가 포함된 URL이 출력될 수 있으므로 직접 처리한다.
    if response.status_code != 200:
        print("API error response:")
        print(response.text[:1000])

        raise RuntimeError(f"경매 API HTTP 오류: {response.status_code}")

    try:
        payload = response.json()
    except requests.exceptions.JSONDecodeError:
        print("JSON이 아닌 API 응답입니다:")
        print(response.text[:1000])
        raise

    body, rows = parse_openapi_payload(payload)

    total_count = int(body.get("totalCount", 0))

    return total_count, rows


def validate_partition_rows(
    rows,
    settlement_date,
    market_code,
    item,
):
    """
    API가 요청한 날짜·시장·품목과 다른 데이터를
    반환하지 않았는지 검사한다.
    """
    mismatches = []

    expected_large_code = item["auction_lclsf_cd"]
    expected_middle_code = item["auction_mclsf_cd"]

    for index, row in enumerate(rows):
        problems = []

        if clean(row.get("trd_clcln_ymd")) != settlement_date:
            problems.append("settlement_date")

        if clean(row.get("whsl_mrkt_cd")) != market_code:
            problems.append("market_code")

        if clean(row.get("gds_lclsf_cd")) != expected_large_code:
            problems.append("large_item_code")

        if clean(row.get("gds_mclsf_cd")) != expected_middle_code:
            problems.append("middle_item_code")

        if problems:
            mismatches.append(
                {
                    "row_index": index,
                    "problems": problems,
                    "actual": {
                        "trd_clcln_ymd": clean(row.get("trd_clcln_ymd")),
                        "whsl_mrkt_cd": clean(row.get("whsl_mrkt_cd")),
                        "gds_lclsf_cd": clean(row.get("gds_lclsf_cd")),
                        "gds_mclsf_cd": clean(row.get("gds_mclsf_cd")),
                    },
                }
            )

            if len(mismatches) >= 10:
                break

    if mismatches:
        raise RuntimeError(f"요청 조건과 다른 경매 행이 반환됐습니다: {mismatches}")


def collect_partition(
    session,
    service_key,
    settlement_date,
    market_code,
    market_name,
    item,
    page_size,
    request_interval,
):
    """
    특정 날짜·시장·품목의 전체 페이지를 수집한다.
    """
    first_total_count, first_rows = fetch_page(
        session=session,
        service_key=service_key,
        settlement_date=settlement_date,
        market_code=market_code,
        item=item,
        page_no=1,
        page_size=page_size,
    )

    if first_total_count == 0:
        total_pages = 0
    else:
        total_pages = math.ceil(first_total_count / page_size)

    all_rows = list(first_rows)

    print(f"  page 1/{max(total_pages, 1)}: {len(first_rows)}건")

    for page_no in range(
        2,
        total_pages + 1,
    ):
        if request_interval > 0:
            time.sleep(request_interval)

        page_total_count, page_rows = fetch_page(
            session=session,
            service_key=service_key,
            settlement_date=settlement_date,
            market_code=market_code,
            item=item,
            page_no=page_no,
            page_size=page_size,
        )

        if page_total_count != first_total_count:
            raise RuntimeError(
                "페이지 수집 중 totalCount가 "
                f"{first_total_count}에서 "
                f"{page_total_count}로 변경됐습니다."
            )

        all_rows.extend(page_rows)

        print(
            f"  page {page_no}/{total_pages}: "
            f"{len(page_rows)}건, "
            f"누적 {len(all_rows)}건"
        )

    if len(all_rows) != first_total_count:
        raise RuntimeError(
            "경매원천 수집 건수가 일치하지 않습니다: "
            f"totalCount={first_total_count}, "
            f"received={len(all_rows)}"
        )

    validate_partition_rows(
        rows=all_rows,
        settlement_date=settlement_date,
        market_code=market_code,
        item=item,
    )

    api_request_count = max(
        1,
        total_pages,
    )

    payload = {
        "metadata": {
            "settlement_date": settlement_date,
            "market_code": market_code,
            "market_name": market_name,
            "item_code": item["collection_code"],
            "item_name": item["collection_name"],
            "collection_code": item["collection_code"],
            "collection_name": item["collection_name"],
            "target_item_codes": list(item["target_item_codes"]),
            "auction_lclsf_cd": (item["auction_lclsf_cd"]),
            "auction_mclsf_cd": (item["auction_mclsf_cd"]),
            "total_count": first_total_count,
            "total_pages": total_pages,
            "api_request_count": api_request_count,
            "collected_at": now_seoul_iso(),
            "timezone": "Asia/Seoul",
        },
        "rows": all_rows,
    }

    return payload


def main():
    configure_utf8_stdio()
    args = parse_args()

    service_keys = load_auction_service_keys()

    if not service_keys:
        raise RuntimeError(
            "경매 API 키가 없습니다. AUCTION_PUBLIC_DATA_KEYS 또는 "
            "PUBLIC_DATA_KEY를 data-infra/.env에 설정하세요."
        )

    start_date = parse_date(args.start_date)
    end_date = parse_date(args.end_date)

    if start_date > end_date:
        raise ValueError("start-date는 end-date보다 늦을 수 없습니다.")

    if not 1 <= args.page_size <= 1000:
        raise ValueError("page-size는 1~1000이어야 합니다.")

    if args.request_interval < 0:
        raise ValueError("request-interval은 0 이상이어야 합니다.")

    configured_items = load_auction_collection_scope(
        args.collection_config,
        item_scope_path=args.operational_item_config,
    )
    item_index = {item["collection_code"]: item for item in configured_items}

    configured_markets = load_auction_market_master(args.market_config)
    market_index = {market["market_code"]: market for market in configured_markets}

    selected_item_codes = args.collections if args.collections else list(item_index)

    selected_market_codes = args.markets if args.markets else list(market_index)

    unknown_items = sorted(set(selected_item_codes) - set(item_index))

    if unknown_items:
        raise ValueError(f"알 수 없는 경매 수집분류코드: {unknown_items}")

    unknown_markets = sorted(set(selected_market_codes) - set(market_index))

    if unknown_markets:
        raise ValueError(f"알 수 없는 시장코드: {unknown_markets}")

    session = create_session()

    saved_partition_count = 0
    skipped_partition_count = 0
    empty_partition_count = 0
    total_saved_rows = 0
    total_api_requests = 0

    dates = list(iter_dates(start_date, end_date))

    expected_partition_count = (
        len(dates) * len(selected_market_codes) * len(selected_item_codes)
    )

    print("경매원천 월별 수집")
    print(
        "date range:",
        args.start_date,
        "~",
        args.end_date,
    )
    print(
        "markets:",
        selected_market_codes,
    )
    print(
        "items:",
        selected_item_codes,
    )
    print(
        "expected partitions:",
        expected_partition_count,
    )
    print("request mode: sequential")
    print("auction API key count:", len(service_keys))
    print(
        "request interval:",
        args.request_interval,
        "seconds",
    )

    partition_number = 0

    for settlement_date_object in dates:
        settlement_date = settlement_date_object.isoformat()
        service_key, key_slot = select_auction_service_key(
            settlement_date_object,
            service_keys,
        )
        print("auction API key slot:", key_slot + 1, "/", len(service_keys))

        for market_code in selected_market_codes:
            market = market_index[market_code]

            for item_code in selected_item_codes:
                item = item_index[item_code]

                partition_number += 1

                output_path = (
                    args.output_root
                    / f"year={settlement_date[:4]}"
                    / f"month={settlement_date[5:7]}"
                    / f"date={settlement_date}"
                    / f"market={market_code}"
                    / f"item={item_code}.json"
                )

                print()
                print(f"[{partition_number}/{expected_partition_count}]")
                print(
                    "date:",
                    settlement_date,
                )
                print(
                    "market:",
                    market_code,
                    market["market_name"],
                )
                print(
                    "item:",
                    item_code,
                    item["collection_name"],
                )

                if output_path.exists() and not args.overwrite:
                    skipped_partition_count += 1

                    print("SKIP: 이미 수집한 파일이 있습니다.")
                    print(
                        "existing:",
                        output_path.resolve(),
                    )

                    continue

                payload = collect_partition(
                    session=session,
                    service_key=service_key,
                    settlement_date=settlement_date,
                    market_code=market_code,
                    market_name=market["market_name"],
                    item=item,
                    page_size=args.page_size,
                    request_interval=(args.request_interval),
                )

                write_json(
                    output_path,
                    payload,
                )

                row_count = payload["metadata"]["total_count"]

                api_request_count = payload["metadata"]["api_request_count"]

                saved_partition_count += 1
                total_saved_rows += row_count
                total_api_requests += api_request_count

                if row_count == 0:
                    empty_partition_count += 1

                print(
                    "saved rows:",
                    row_count,
                )
                print(
                    "output:",
                    output_path.resolve(),
                )

                if args.request_interval > 0:
                    time.sleep(args.request_interval)

    print()
    print("=" * 60)
    print("경매원천 수집 결과")
    print(
        "expected partitions:",
        expected_partition_count,
    )
    print(
        "saved partitions:",
        saved_partition_count,
    )
    print(
        "skipped partitions:",
        skipped_partition_count,
    )
    print(
        "empty partitions:",
        empty_partition_count,
    )
    print(
        "saved rows:",
        total_saved_rows,
    )
    print(
        "API request count:",
        total_api_requests,
    )
    print(
        "output root:",
        args.output_root.resolve(),
    )

    print("PASS: 경매원천을 날짜·시장·품목별 Bronze JSON으로 저장했습니다.")


if __name__ == "__main__":
    main()
