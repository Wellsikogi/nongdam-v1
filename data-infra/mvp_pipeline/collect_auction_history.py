"""
활성 경매 수집분류의 과거 원천을 월 × 시장 × 분류 단위로 수집한다.

기본 수집 범위:
- 분류: config/auction_collection_scope.csv의 활성 대·중분류
- 시장: 전국 공영도매시장 33개
- 기간: 실행할 때 시작일과 종료일 입력

저장 구조:
data/mvp/bronze/auction/
  year=YYYY/
    month=MM/
      market=시장코드/
        item=품목코드.json
"""

import argparse
import calendar
import json
import math
import os
import time
from datetime import date, datetime
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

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


class AuctionApiError(RuntimeError):
    def __init__(self, status_code):
        self.status_code = int(status_code)
        super().__init__(f"경매 API HTTP 오류: {self.status_code}")


def transient_error_category(error):
    """인증키가 포함될 수 있는 전체 URL을 출력하지 않고 재시도 유형만 판별한다."""
    status_code = getattr(error, "status_code", None)
    rate_limited = status_code == 429 or "429" in str(error)
    if rate_limited:
        return "RATE_LIMIT"
    if isinstance(error, requests.RequestException) or (
        status_code is not None and status_code >= 500
    ):
        return "NETWORK_OR_5XX"
    return None


def parse_args():
    parser = argparse.ArgumentParser(
        description=("MVP 품목의 과거 경매원천을 월·시장·품목별로 수집")
    )

    parser.add_argument(
        "--start-date",
        required=True,
        help="수집 시작일, 예: 2020-01-01",
    )

    parser.add_argument(
        "--end-date",
        required=True,
        help="수집 종료일, 예: 2026-08-26",
    )

    parser.add_argument(
        "--markets",
        nargs="+",
        help=("특정 시장만 수집할 경우 시장코드 입력. 생략하면 전국 33개 시장 수집"),
    )

    parser.add_argument(
        "--collections",
        "--items",
        dest="collections",
        nargs="+",
        help=(
            "특정 경매 분류만 수집할 경우 분류코드 입력. 생략하면 전체 활성 분류 수집"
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
        "--market-master",
        type=Path,
        default=DEFAULT_AUCTION_MARKET_MASTER,
        help="전국 공영도매시장 기준 CSV(과거 JSON Snapshot도 호환)",
    )

    parser.add_argument(
        "--output-root",
        type=Path,
        default=DEFAULT_OUTPUT_ROOT,
        help="Bronze 저장 폴더",
    )

    parser.add_argument(
        "--page-size",
        type=int,
        default=1000,
        help="API 한 페이지 행 수",
    )

    parser.add_argument(
        "--request-interval",
        type=float,
        default=0.2,
        help="API 요청 사이 대기시간(초)",
    )

    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="이미 저장된 파일도 다시 수집",
    )

    parser.add_argument(
        "--wait-on-transient-error",
        action="store_true",
        help="429·5xx·네트워크 오류에서 종료하지 않고 대기 후 같은 파티션 재시도",
    )
    parser.add_argument(
        "--transient-error-wait-seconds",
        type=float,
        default=300.0,
        help="Timeout·5xx 재시도 소진 후 대기시간(초)",
    )
    parser.add_argument(
        "--rate-limit-wait-seconds",
        type=float,
        default=3600.0,
        help="HTTP 429 재시도 소진 후 대기시간(초)",
    )

    return parser.parse_args()


def parse_iso_date(value):
    """YYYY-MM-DD 문자열을 날짜로 변환한다."""
    return datetime.strptime(
        value,
        "%Y-%m-%d",
    ).date()


def next_month(value):
    """다음 달 1일을 반환한다."""
    if value.month == 12:
        return date(
            value.year + 1,
            1,
            1,
        )

    return date(
        value.year,
        value.month + 1,
        1,
    )


def iter_month_ranges(start_date, end_date):
    """
    전체 수집 기간을 월 단위로 나눈다.

    예:
    2026-08-20 ~ 2026-09-05

    결과:
    2026-08-20 ~ 2026-08-31
    2026-09-01 ~ 2026-09-05
    """
    current_month = date(
        start_date.year,
        start_date.month,
        1,
    )

    while current_month <= end_date:
        last_day = calendar.monthrange(
            current_month.year,
            current_month.month,
        )[1]

        month_start = current_month

        month_end = date(
            current_month.year,
            current_month.month,
            last_day,
        )

        request_start = max(
            start_date,
            month_start,
        )

        request_end = min(
            end_date,
            month_end,
        )

        yield request_start, request_end

        current_month = next_month(current_month)


def create_session():
    """일시적인 API 오류가 발생하면 재시도한다."""
    retry = Retry(
        total=5,
        connect=5,
        read=5,
        status=5,
        backoff_factor=1.0,
        status_forcelist=(
            429,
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

    session.mount(
        "https://",
        adapter,
    )

    return session


def load_markets(path):
    """버전 관리 CSV 또는 과거 표준코드 JSON에서 33개 시장을 불러온다."""
    if not path.exists():
        raise RuntimeError(f"공영도매시장 표준코드 원본이 없습니다: {path.resolve()}")

    if path.suffix.lower() == ".csv":
        rows = load_auction_market_master(path)
        return {
            row["market_code"]: {
                "market_code": row["market_code"],
                "market_name": row["market_name"],
            }
            for row in rows
        }

    payload = json.loads(path.read_text(encoding="utf-8"))

    market_rows = payload.get(
        "wholesaleMarkets",
        [],
    )

    markets = {}

    for row in market_rows:
        market_code = clean(row.get("whsl_mrkt_cd"))

        market_name = clean(row.get("whsl_mrkt_nm"))

        if not market_code:
            continue

        markets[market_code] = {
            "market_code": market_code,
            "market_name": market_name,
        }

    if len(markets) != 33:
        raise RuntimeError(f"공영도매시장 개수가 33개가 아닙니다: {len(markets)}개")

    return markets


def select_markets(args, all_markets):
    """실행 옵션에 맞는 시장을 선택한다."""
    if not args.markets:
        return all_markets

    unknown_markets = sorted(set(args.markets) - set(all_markets))

    if unknown_markets:
        raise ValueError(f"표준코드에 없는 시장입니다: {unknown_markets}")

    return {code: all_markets[code] for code in args.markets}


def select_items(args, configured_items):
    """실행 옵션에 맞는 활성 경매 수집분류를 선택한다."""
    item_index = {item["collection_code"]: item for item in configured_items}
    requested = getattr(args, "collections", None)
    if requested is None:
        requested = getattr(args, "items", None)

    if not requested:
        return item_index

    unknown_items = sorted(set(requested) - set(item_index))

    if unknown_items:
        raise ValueError(f"활성 경매 수집 기준에 없는 분류코드입니다: {unknown_items}")

    return {code: item_index[code] for code in requested}


def fetch_page(
    session,
    service_key,
    request_start,
    request_end,
    market_code,
    item,
    page_no,
    page_size,
):
    """경매원천 API 한 페이지를 요청한다."""
    params = {
        "serviceKey": service_key,
        "pageNo": str(page_no),
        "numOfRows": str(page_size),
        "returnType": "json",
        # 거래정산일자 시작일
        "cond[trd_clcln_ymd::GTE]": (request_start),
        # 거래정산일자 종료일
        "cond[trd_clcln_ymd::LTE]": (request_end),
        # 공영도매시장
        "cond[whsl_mrkt_cd::EQ]": (market_code),
        # 상품 대분류
        "cond[gds_lclsf_cd::EQ]": (item["auction_lclsf_cd"]),
        # 상품 중분류
        "cond[gds_mclsf_cd::EQ]": (item["auction_mclsf_cd"]),
    }

    response = session.get(
        AUCTION_URL,
        params=params,
        timeout=(10, 90),
    )

    response.encoding = "utf-8"

    # raise_for_status는 오류 URL에 API 키를 표시할 수 있어
    # 상태코드를 직접 확인한다.
    if response.status_code != 200:
        print("API error response:")
        print(response.text[:1000])

        raise AuctionApiError(response.status_code)

    try:
        payload = response.json()
    except requests.exceptions.JSONDecodeError:
        print("JSON이 아닌 API 응답입니다:")
        print(response.text[:1000])
        raise

    body, rows = parse_openapi_payload(payload)

    total_count = int(body.get("totalCount", 0))

    return total_count, rows


def validate_rows(
    rows,
    request_start,
    request_end,
    market_code,
    item,
):
    """요청 범위와 응답 행의 코드가 일치하는지 검사한다."""
    start_text = str(request_start)
    end_text = str(request_end)

    expected_large_code = item["auction_lclsf_cd"]

    expected_middle_code = item["auction_mclsf_cd"]

    mismatches = []

    for index, row in enumerate(rows):
        settlement_date = clean(row.get("trd_clcln_ymd"))

        row_market_code = clean(row.get("whsl_mrkt_cd"))

        large_code = clean(row.get("gds_lclsf_cd"))

        middle_code = clean(row.get("gds_mclsf_cd"))

        problems = []

        if not (start_text <= settlement_date <= end_text):
            problems.append("settlement_date")

        if row_market_code != market_code:
            problems.append("market_code")

        if large_code != expected_large_code:
            problems.append("large_item_code")

        if middle_code != expected_middle_code:
            problems.append("middle_item_code")

        if problems:
            mismatches.append(
                {
                    "row_index": index,
                    "problems": problems,
                    "actual": {
                        "trd_clcln_ymd": (settlement_date),
                        "whsl_mrkt_cd": (row_market_code),
                        "gds_lclsf_cd": (large_code),
                        "gds_mclsf_cd": (middle_code),
                    },
                }
            )

        if len(mismatches) >= 10:
            break

    if mismatches:
        raise RuntimeError(f"요청 범위와 다른 경매 행이 있습니다: {mismatches}")


def collect_partition(
    session,
    service_key,
    request_start,
    request_end,
    market,
    item,
    page_size,
    request_interval,
):
    """특정 월·시장·품목의 모든 페이지를 수집한다."""
    start_text = str(request_start)
    end_text = str(request_end)

    total_count, first_rows = fetch_page(
        session=session,
        service_key=service_key,
        request_start=start_text,
        request_end=end_text,
        market_code=market["market_code"],
        item=item,
        page_no=1,
        page_size=page_size,
    )

    if total_count:
        total_pages = math.ceil(total_count / page_size)
    else:
        total_pages = 0

    all_rows = list(first_rows)

    print(f"  page 1/{max(total_pages, 1)}: {len(first_rows)}건")

    for page_no in range(
        2,
        total_pages + 1,
    ):
        if request_interval > 0:
            time.sleep(request_interval)

        page_total, page_rows = fetch_page(
            session=session,
            service_key=service_key,
            request_start=start_text,
            request_end=end_text,
            market_code=market["market_code"],
            item=item,
            page_no=page_no,
            page_size=page_size,
        )

        if page_total != total_count:
            raise RuntimeError(
                f"수집 중 totalCount가 변경됐습니다: {total_count} → {page_total}"
            )

        all_rows.extend(page_rows)

        print(
            f"  page {page_no}/{total_pages}: "
            f"{len(page_rows)}건, "
            f"누적 {len(all_rows)}건"
        )

    if len(all_rows) != total_count:
        raise RuntimeError(
            "수집 건수가 일치하지 않습니다: "
            f"totalCount={total_count}, "
            f"received={len(all_rows)}"
        )

    validate_rows(
        rows=all_rows,
        request_start=request_start,
        request_end=request_end,
        market_code=market["market_code"],
        item=item,
    )

    return {
        "metadata": {
            "request_start_date": start_text,
            "request_end_date": end_text,
            "market_code": (market["market_code"]),
            "market_name": (market["market_name"]),
            "item_code": (item["collection_code"]),
            "item_name": (item["collection_name"]),
            "collection_code": (item["collection_code"]),
            "collection_name": (item["collection_name"]),
            "target_item_codes": list(item["target_item_codes"]),
            "auction_lclsf_cd": (item["auction_lclsf_cd"]),
            "auction_mclsf_cd": (item["auction_mclsf_cd"]),
            "total_count": total_count,
            "total_pages": total_pages,
            "api_request_count": max(
                1,
                total_pages,
            ),
            "collected_at": (now_seoul_iso()),
            "timezone": "Asia/Seoul",
        },
        "rows": all_rows,
    }


def main():
    configure_utf8_stdio()
    args = parse_args()

    service_key = os.getenv("PUBLIC_DATA_KEY")

    if not service_key:
        raise RuntimeError(
            "PUBLIC_DATA_KEY가 없습니다. Docker 실행 시 .env를 연결하세요."
        )

    start_date = parse_iso_date(args.start_date)

    end_date = parse_iso_date(args.end_date)

    if start_date > end_date:
        raise ValueError("start-date는 end-date보다 늦을 수 없습니다.")

    if not 1 <= args.page_size <= 1000:
        raise ValueError("page-size는 1~1000이어야 합니다.")

    if args.request_interval < 0:
        raise ValueError("request-interval은 0 이상이어야 합니다.")
    if args.transient_error_wait_seconds < 0 or args.rate_limit_wait_seconds < 0:
        raise ValueError("오류 대기시간은 0 이상이어야 합니다.")

    all_markets = load_markets(args.market_master)

    selected_markets = select_markets(
        args,
        all_markets,
    )

    configured_items = load_auction_collection_scope(
        args.collection_config,
        item_scope_path=args.operational_item_config,
    )
    selected_items = select_items(args, configured_items)

    month_ranges = list(
        iter_month_ranges(
            start_date,
            end_date,
        )
    )

    expected_partitions = (
        len(month_ranges) * len(selected_markets) * len(selected_items)
    )

    print("과거 경매원천 수집")
    print(
        "date range:",
        start_date,
        "~",
        end_date,
    )
    print(
        "month count:",
        len(month_ranges),
    )
    print(
        "market count:",
        len(selected_markets),
    )
    print(
        "item count:",
        len(selected_items),
    )
    print(
        "expected partitions:",
        expected_partitions,
    )

    session = create_session()

    partition_number = 0
    saved_partitions = 0
    skipped_partitions = 0
    empty_partitions = 0
    saved_rows = 0
    api_request_count = 0

    for request_start, request_end in month_ranges:
        year = request_start.year
        month = request_start.month

        for market_code in sorted(selected_markets):
            market = selected_markets[market_code]

            for item_code in sorted(selected_items):
                item = selected_items[item_code]

                partition_number += 1

                output_path = (
                    args.output_root
                    / f"year={year:04d}"
                    / f"month={month:02d}"
                    / f"market={market_code}"
                    / f"item={item_code}.json"
                )

                print()
                print(f"[{partition_number}/{expected_partitions}]")
                print(
                    "range:",
                    request_start,
                    "~",
                    request_end,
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
                    skipped_partitions += 1

                    print("SKIP: 이미 저장된 파일입니다.")

                    continue

                while True:
                    try:
                        payload = collect_partition(
                            session=session,
                            service_key=service_key,
                            request_start=request_start,
                            request_end=request_end,
                            market=market,
                            item=item,
                            page_size=args.page_size,
                            request_interval=(args.request_interval),
                        )
                        break
                    except (requests.RequestException, AuctionApiError) as error:
                        category = transient_error_category(error)
                        if not args.wait_on_transient_error or category is None:
                            raise
                        wait_seconds = (
                            args.rate_limit_wait_seconds
                            if category == "RATE_LIMIT"
                            else args.transient_error_wait_seconds
                        )
                        print(
                            "DEFER:",
                            category,
                            f"{wait_seconds:g}초 뒤 현재 파티션부터 재시도합니다.",
                        )
                        # RetryError 문자열에는 인증키가 포함된 URL이 있을 수 있으므로
                        # 원본 예외 문자열은 운영 로그에 출력하지 않는다.
                        session.close()
                        time.sleep(wait_seconds)
                        session = create_session()

                write_json(
                    output_path,
                    payload,
                )

                row_count = payload["metadata"]["total_count"]

                request_count = payload["metadata"]["api_request_count"]

                saved_partitions += 1
                saved_rows += row_count
                api_request_count += request_count

                if row_count == 0:
                    empty_partitions += 1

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
        expected_partitions,
    )
    print(
        "saved partitions:",
        saved_partitions,
    )
    print(
        "skipped partitions:",
        skipped_partitions,
    )
    print(
        "empty partitions:",
        empty_partitions,
    )
    print(
        "saved rows:",
        saved_rows,
    )
    print(
        "API request count:",
        api_request_count,
    )
    print(
        "output root:",
        args.output_root.resolve(),
    )

    print("PASS: 월·시장·품목 단위 경매원천 수집을 완료했습니다.")


if __name__ == "__main__":
    main()
