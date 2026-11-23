"""
여러 날짜·시장의 경매 물량 계산식 표본 검증

[요청]
- 부산·대구·광주·대전 시장의 최근 날짜
- 서울가락시장의 다른 계절과 과거 날짜
- 각 조건의 첫 1,000건
- 총 API 요청 6회

[검증]
- unit_qty × qty == unit_tot_qty
- 단위가 kg인지 확인
- scsbd_prc × qty == totprc는 참고용으로 확인
"""

import json
import os
import sys
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

AUCTION_URL = "https://apis.data.go.kr/B552845/katOrigin/trades"
ROWS_PER_REQUEST = 1000
TOLERANCE = Decimal("0.001")

SAMPLES = [
    ("2026-08-25", "210001", "부산엄궁"),
    ("2026-08-25", "220001", "대구북부"),
    ("2026-08-25", "240001", "광주각화"),
    ("2026-08-25", "250001", "대전오정"),
    ("2026-06-25", "110001", "서울가락-다른 계절"),
    ("2025-08-25", "110001", "서울가락-과거"),
]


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


def to_decimal(value):
    if value is None:
        return None

    text = str(value).strip().replace(",", "")

    if text in {"", "-", "null", "None"}:
        return None

    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def is_close(left, right):
    return abs(left - right) <= TOLERANCE


def fetch_sample(
    session,
    service_key,
    settlement_date,
    market_code,
):
    params = {
        "serviceKey": service_key,
        "pageNo": "1",
        "numOfRows": str(ROWS_PER_REQUEST),
        "returnType": "json",
        "cond[trd_clcln_ymd::EQ]": settlement_date,
        "cond[whsl_mrkt_cd::EQ]": market_code,
    }

    response = session.get(
        AUCTION_URL,
        params=params,
        timeout=90,
    )
    response.encoding = "utf-8"

    print("HTTP status:", response.status_code)

    if response.status_code != 200:
        print("API error response:")
        print(response.text[:3000])
        raise RuntimeError(f"HTTP 요청 실패: {response.status_code}")

    payload = response.json()
    root = payload.get("response", payload)
    header = root.get("header", {})
    body = root.get("body", {})

    result_code = str(header.get("resultCode", ""))
    result_message = header.get("resultMsg")

    print("API resultCode:", result_code)
    print("API resultMsg:", result_message)

    if result_code not in {"0", "00", "INFO-0"}:
        raise RuntimeError(f"API 요청 실패: {result_code} / {result_message}")

    items_container = body.get("items") or {}
    items = normalize_items(items_container.get("item"))
    total_count = int(body.get("totalCount", 0))

    return items, total_count


def validate_sample(items):
    unit_counter = Counter()

    quantity_comparable = 0
    quantity_matches = 0
    price_comparable = 0
    price_matches = 0

    invalid_quantity_rows = 0
    quantity_mismatch_samples = []
    price_mismatch_samples = []

    for index, item in enumerate(items):
        unit_code = str(item.get("unit_cd") or "<EMPTY>").strip()

        unit_name = str(item.get("unit_nm") or "<EMPTY>").strip()

        unit_counter[(unit_code, unit_name)] += 1

        unit_qty = to_decimal(item.get("unit_qty"))
        qty = to_decimal(item.get("qty"))
        unit_tot_qty = to_decimal(item.get("unit_tot_qty"))

        if unit_qty is None or qty is None or unit_tot_qty is None:
            invalid_quantity_rows += 1
        else:
            quantity_comparable += 1
            expected_quantity = unit_qty * qty

            if is_close(
                expected_quantity,
                unit_tot_qty,
            ):
                quantity_matches += 1
            elif len(quantity_mismatch_samples) < 5:
                quantity_mismatch_samples.append(
                    {
                        "index": index,
                        "unit_qty": str(unit_qty),
                        "qty": str(qty),
                        "expected": str(expected_quantity),
                        "actual": str(unit_tot_qty),
                    }
                )

        successful_bid_price = to_decimal(item.get("scsbd_prc"))
        total_price = to_decimal(item.get("totprc"))

        if (
            successful_bid_price is not None
            and qty is not None
            and total_price is not None
        ):
            price_comparable += 1
            expected_price = successful_bid_price * qty

            if is_close(expected_price, total_price):
                price_matches += 1
            elif len(price_mismatch_samples) < 5:
                price_mismatch_samples.append(
                    {
                        "index": index,
                        "scsbd_prc": str(successful_bid_price),
                        "qty": str(qty),
                        "expected": str(expected_price),
                        "actual": str(total_price),
                    }
                )

    quantity_pass = (
        invalid_quantity_rows == 0
        and quantity_comparable == len(items)
        and quantity_matches == quantity_comparable
    )

    return {
        "received_rows": len(items),
        "units": [
            {
                "unit_cd": code,
                "unit_nm": name,
                "count": count,
            }
            for (code, name), count in unit_counter.most_common()
        ],
        "quantity_comparable": quantity_comparable,
        "quantity_matches": quantity_matches,
        "invalid_quantity_rows": invalid_quantity_rows,
        "quantity_mismatch_samples": (quantity_mismatch_samples),
        "price_comparable": price_comparable,
        "price_matches": price_matches,
        "price_mismatch_samples": price_mismatch_samples,
        "quantity_pass": quantity_pass,
    }


def main():
    configure_utf8_stdio()

    service_key = os.getenv("PUBLIC_DATA_KEY")

    if not service_key:
        raise RuntimeError("PUBLIC_DATA_KEY가 없습니다. data-infra/.env를 확인하세요.")

    print("검증 목적: 여러 날짜·시장 물량 공식 표본 검증")
    print("API request count:", len(SAMPLES))
    print("rows per request:", ROWS_PER_REQUEST)
    print("stdout encoding:", sys.stdout.encoding)

    session = make_session()
    reports = []
    raw_samples = {}
    failed_samples = []

    for settlement_date, market_code, label in SAMPLES:
        print()
        print("=" * 60)
        print("sample:", label)
        print("settlement date:", settlement_date)
        print("market code:", market_code)

        items, total_count = fetch_sample(
            session,
            service_key,
            settlement_date,
            market_code,
        )

        print("totalCount:", total_count)
        print("received sample rows:", len(items))

        if not items:
            print("FAIL: 표본 데이터가 없습니다.")

            failed_samples.append(
                {
                    "date": settlement_date,
                    "market_code": market_code,
                    "reason": "empty response",
                }
            )
            continue

        result = validate_sample(items)

        print("unit distribution:", result["units"])
        print(
            "unit_qty × qty == unit_tot_qty:",
            f"{result['quantity_matches']}/{result['quantity_comparable']}",
        )
        print(
            "scsbd_prc × qty == totprc:",
            f"{result['price_matches']}/{result['price_comparable']}",
        )
        print(
            "invalid quantity rows:",
            result["invalid_quantity_rows"],
        )
        print(
            "quantity mismatch samples:",
            result["quantity_mismatch_samples"],
        )
        print(
            "price mismatch samples:",
            result["price_mismatch_samples"],
        )

        if result["quantity_pass"]:
            print("PASS: 물량 계산 관계가 일치합니다.")
        else:
            print("FAIL: 물량 계산 관계를 확인해야 합니다.")

            failed_samples.append(
                {
                    "date": settlement_date,
                    "market_code": market_code,
                    "reason": "quantity formula mismatch",
                }
            )

        report = {
            "settlement_date": settlement_date,
            "market_code": market_code,
            "label": label,
            "total_count": total_count,
            **result,
        }

        reports.append(report)

        raw_key = f"{settlement_date}_{market_code}"
        raw_samples[raw_key] = items

    sample_dir = Path("sample_data")
    sample_dir.mkdir(parents=True, exist_ok=True)

    raw_path = sample_dir / "auction_quantity_multimarket_raw.json"

    raw_path.write_text(
        json.dumps(
            raw_samples,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    report_path = sample_dir / "auction_quantity_multimarket_validation.json"

    report_path.write_text(
        json.dumps(
            {
                "reports": reports,
                "failed_samples": failed_samples,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print()
    print("=" * 60)
    print("tested sample count:", len(SAMPLES))
    print("successful sample count:", len(reports))
    print("failed samples:", failed_samples)
    print("raw sample:", raw_path.resolve())
    print("validation report:", report_path.resolve())

    if failed_samples:
        raise RuntimeError("물량 계산 검증에 실패한 날짜·시장이 있습니다.")

    print("PASS: 여러 날짜·시장의 표본에서 경매 물량 계산 관계를 확인했습니다.")
    print("주의: 가격 계산 불일치는 경고 대상이며 물량 검증 실패로 처리하지 않습니다.")


if __name__ == "__main__":
    main()
