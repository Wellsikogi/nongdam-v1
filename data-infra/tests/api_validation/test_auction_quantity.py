"""
경매원천 전체 페이지의 물량·가격 계산 관계 검증

[요청]
- 거래정산일자 1일
- 도매시장 1곳
- 페이지당 1,000건
- 해당 조건의 전체 페이지

[검증]
- unit_qty × qty == unit_tot_qty
- scsbd_prc × qty == totprc
- 단위명과 포장명 분포
- kg 단위 행의 비율

이 테스트가 통과해도 모든 날짜와 시장에 같은 단위 규칙이 적용된다고
확정하지 않는다. 여러 시장·계절을 추가로 표본 검증해야 한다.
"""

import json
import math
import os
import sys
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

AUCTION_URL = "https://apis.data.go.kr/B552845/katOrigin/trades"
SETTLEMENT_DATE = os.getenv("AUCTION_VALIDATION_DATE", "2026-08-25")
WHOLESALE_MARKET_CODE = os.getenv("AUCTION_VALIDATION_MARKET", "110001")
ROWS_PER_PAGE = 1000
DECIMAL_TOLERANCE = Decimal("0.001")
USE_CACHED_RAW = os.getenv("AUCTION_USE_CACHED_RAW", "0").lower() in {
    "1",
    "true",
    "yes",
}


def configure_utf8_stdio():
    """컨테이너 표준출력을 UTF-8로 고정한다."""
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
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        return [value]
    raise TypeError(f"예상하지 못한 item 타입: {type(value).__name__}")


def to_decimal(value):
    if value is None or str(value).strip() in {"", "-", "null", "None"}:
        return None
    try:
        return Decimal(str(value).strip().replace(",", ""))
    except InvalidOperation:
        return None


def is_close(left, right):
    return abs(left - right) <= DECIMAL_TOLERANCE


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


def fetch_page(session, service_key, page_no):
    params = {
        "serviceKey": service_key,
        "pageNo": str(page_no),
        "numOfRows": str(ROWS_PER_PAGE),
        "returnType": "json",
        "cond[trd_clcln_ymd::EQ]": SETTLEMENT_DATE,
        "cond[whsl_mrkt_cd::EQ]": WHOLESALE_MARKET_CODE,
    }
    response = session.get(AUCTION_URL, params=params, timeout=90)
    response.encoding = "utf-8"

    if response.status_code != 200:
        print("API error response:")
        print(response.text[:3000])
        raise RuntimeError(f"HTTP 요청 실패: {response.status_code}")

    payload = response.json()
    root = payload.get("response", payload)
    header = root.get("header", {})
    result_code = str(header.get("resultCode", ""))
    result_msg = header.get("resultMsg")

    if result_code not in {"0", "00", "INFO-0"}:
        raise RuntimeError(f"API 요청 실패: {result_code} / {result_msg}")

    body = root.get("body", {})
    items_container = body.get("items") or {}
    items = normalize_items(items_container.get("item"))
    total_count = int(body.get("totalCount", 0))
    return items, total_count


def main():
    configure_utf8_stdio()
    service_key = os.getenv("PUBLIC_DATA_KEY")
    if not service_key and not USE_CACHED_RAW:
        raise RuntimeError("PUBLIC_DATA_KEY가 없습니다. data-infra/.env를 확인하세요.")

    sample_dir = Path("sample_data")
    sample_dir.mkdir(parents=True, exist_ok=True)
    raw_path = sample_dir / "auction_quantity_full_raw.json"

    print("검증 목적: 경매 물량과 가격 계산 관계 확인")
    print("settlement date:", SETTLEMENT_DATE)
    print("wholesale market code:", WHOLESALE_MARKET_CODE)
    print("rows per page:", ROWS_PER_PAGE)
    print("stdout encoding:", sys.stdout.encoding)

    if USE_CACHED_RAW:
        if not raw_path.exists():
            raise RuntimeError(f"캐시 원본이 없습니다: {raw_path.resolve()}")
        all_items = json.loads(raw_path.read_text(encoding="utf-8"))
        total_count = len(all_items)
        total_pages = max(1, math.ceil(total_count / ROWS_PER_PAGE))
        print("data source: cached raw JSON (API 요청 없음)")
        print("cached raw:", raw_path.resolve())
        print("totalCount:", total_count)
        print("original total pages:", total_pages)
    else:
        session = make_session()
        first_items, total_count = fetch_page(session, service_key, 1)
        total_pages = max(1, math.ceil(total_count / ROWS_PER_PAGE))
        all_items = list(first_items)

        print("data source: public API")
        print("totalCount:", total_count)
        print("total pages:", total_pages)
        print(f"page 1/{total_pages}: {len(first_items)}건")

        for page_no in range(2, total_pages + 1):
            items, page_total_count = fetch_page(session, service_key, page_no)
            if page_total_count != total_count:
                raise RuntimeError(
                    "페이지 조회 중 totalCount가 변경됐습니다: "
                    f"{total_count} -> {page_total_count}"
                )
            all_items.extend(items)
            print(
                f"page {page_no}/{total_pages}: {len(items)}건, 누적 {len(all_items)}건"
            )

    if len(all_items) != total_count:
        raise RuntimeError(
            f"전체 건수 불일치: expected={total_count}, received={len(all_items)}"
        )

    unit_counter = Counter()
    package_counter = Counter()
    quantity_comparable = 0
    quantity_matches = 0
    price_comparable = 0
    price_matches = 0
    kg_rows = 0
    invalid_numeric_rows = []
    quantity_mismatches = []
    price_mismatches = []

    for index, item in enumerate(all_items):
        unit_name = str(item.get("unit_nm") or "<EMPTY>").strip()
        unit_code = str(item.get("unit_cd") or "<EMPTY>").strip()
        package_name = str(item.get("pkg_nm") or "<EMPTY>").strip()
        package_code = str(item.get("pkg_cd") or "<EMPTY>").strip()
        unit_counter[(unit_code, unit_name)] += 1
        package_counter[(package_code, package_name)] += 1

        if unit_name.lower() in {"kg", "킬로그램"}:
            kg_rows += 1

        unit_qty = to_decimal(item.get("unit_qty"))
        qty = to_decimal(item.get("qty"))
        unit_tot_qty = to_decimal(item.get("unit_tot_qty"))
        successful_bid_price = to_decimal(item.get("scsbd_prc"))
        total_price = to_decimal(item.get("totprc"))

        numeric_values = (
            unit_qty,
            qty,
            unit_tot_qty,
            successful_bid_price,
            total_price,
        )
        if any(value is None for value in numeric_values):
            if len(invalid_numeric_rows) < 10:
                invalid_numeric_rows.append(
                    {
                        "index": index,
                        "unit_qty": item.get("unit_qty"),
                        "qty": item.get("qty"),
                        "unit_tot_qty": item.get("unit_tot_qty"),
                        "scsbd_prc": item.get("scsbd_prc"),
                        "totprc": item.get("totprc"),
                    }
                )
            continue

        quantity_comparable += 1
        expected_quantity = unit_qty * qty
        if is_close(expected_quantity, unit_tot_qty):
            quantity_matches += 1
        elif len(quantity_mismatches) < 10:
            quantity_mismatches.append(
                {
                    "index": index,
                    "unit": f"{unit_code}/{unit_name}",
                    "unit_qty": str(unit_qty),
                    "qty": str(qty),
                    "expected": str(expected_quantity),
                    "actual": str(unit_tot_qty),
                }
            )

        price_comparable += 1
        expected_price = successful_bid_price * qty
        if is_close(expected_price, total_price):
            price_matches += 1
        elif len(price_mismatches) < 10:
            price_mismatches.append(
                {
                    "index": index,
                    "scsbd_prc": str(successful_bid_price),
                    "qty": str(qty),
                    "expected": str(expected_price),
                    "actual": str(total_price),
                }
            )

    print()
    print("--- Unit distribution ---")
    for (code, name), count in unit_counter.most_common():
        print(f"unit {code}/{name}: {count}건")

    print()
    print("--- Package distribution (top 20) ---")
    for (code, name), count in package_counter.most_common(20):
        print(f"package {code}/{name}: {count}건")

    print()
    print("--- Formula validation ---")
    print("received rows:", len(all_items))
    print("kg unit rows:", kg_rows)
    print(
        "unit_qty × qty == unit_tot_qty:",
        f"{quantity_matches}/{quantity_comparable}",
    )
    print(
        "scsbd_prc × qty == totprc:",
        f"{price_matches}/{price_comparable}",
    )
    print("invalid numeric row samples:", invalid_numeric_rows)
    print("quantity mismatch samples:", quantity_mismatches)
    print("price mismatch samples:", price_mismatches)

    raw_path.write_text(
        json.dumps(all_items, ensure_ascii=False),
        encoding="utf-8",
    )

    report = {
        "settlement_date": SETTLEMENT_DATE,
        "wholesale_market_code": WHOLESALE_MARKET_CODE,
        "received_rows": len(all_items),
        "unit_distribution": [
            {"unit_cd": code, "unit_nm": name, "count": count}
            for (code, name), count in unit_counter.most_common()
        ],
        "kg_unit_rows": kg_rows,
        "quantity_formula": {
            "comparable": quantity_comparable,
            "matches": quantity_matches,
            "mismatch_samples": quantity_mismatches,
        },
        "price_formula": {
            "comparable": price_comparable,
            "matches": price_matches,
            "mismatch_samples": price_mismatches,
        },
        "invalid_numeric_row_samples": invalid_numeric_rows,
    }
    report_path = sample_dir / "auction_quantity_validation.json"
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    if invalid_numeric_rows:
        raise RuntimeError("물량 또는 가격 숫자 필드를 해석할 수 없는 행이 있습니다.")
    if quantity_matches != quantity_comparable:
        raise RuntimeError("unit_qty × qty와 unit_tot_qty가 다른 행이 있습니다.")
    print()
    print("PASS: 전체 페이지의 물량 계산 관계가 일치합니다.")
    if kg_rows == len(all_items):
        print(
            "PASS: 이번 날짜·시장의 모든 행에서 단위명이 kg입니다. "
            "unit_tot_qty를 kg 총물량 후보로 사용할 수 있습니다."
        )
    else:
        print(
            "주의: kg가 아닌 단위가 있습니다. 해당 행은 표준 단위코드와 "
            "환산 규칙을 추가 확인해야 합니다."
        )
    if price_matches == price_comparable:
        print("PASS: 전체 페이지의 가격 계산 관계가 일치합니다.")
    else:
        price_mismatch_count = price_comparable - price_matches
        price_mismatch_rate = (
            price_mismatch_count / price_comparable * 100 if price_comparable else 0
        )
        print(
            "WARNING: 가격 계산 관계가 다른 원본 행이 있습니다: "
            f"{price_mismatch_count}/{price_comparable} "
            f"({price_mismatch_rate:.3f}%)"
        )
        print(
            "가격 분석에서는 scsbd_prc × qty로 totprc를 임의 재계산하지 "
            "말고 두 원본 필드를 모두 보존한 뒤 별도 품질 규칙을 "
            "적용해야 합니다."
        )
    print(
        "주의: 다른 날짜·시장에도 같은 규칙이 적용되는지는 추가 표본 검증이 필요합니다."
    )
    print("raw sample:", raw_path.resolve())
    print("validation report:", report_path.resolve())


if __name__ == "__main__":
    main()
