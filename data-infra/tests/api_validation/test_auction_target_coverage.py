"""
경매원천의 MVP 5개 품목 커버리지 검증

[기존 Raw 검증]
- 배추
- 양파
- 쌀
- 사과
- 딸기

[추가 API 검증]
- 품목 분류코드 필터가 실제로 적용되는지 확인
- 전국 33개 시장과 대표 날짜 3개에서 쌀 검색
- 쌀의 품종·산지·kg 물량 존재 여부 확인

경매 API는 날짜와 시장이 필수이므로 시장별로 요청한다.
"""

import json
import os
import sys
import time
from decimal import Decimal, InvalidOperation
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

AUCTION_URL = "https://apis.data.go.kr/B552845/katOrigin/trades"

ROWS_PER_REQUEST = 10

SCAN_DATES = [
    "2026-01-15",
    "2026-04-15",
    "2026-08-25",
]

TARGETS = {
    "배추": ("10", "01"),
    "양파": ("12", "01"),
    "쌀": ("01", "03"),
    "사과": ("06", "01"),
    "딸기": ("08", "04"),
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


def clean(value):
    if value is None:
        return ""

    return str(value).strip()


def parse_decimal(value):
    text = clean(value).replace(",", "")

    if text in {"", "-", "null", "None"}:
        return None

    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def load_auction_rows():
    sample_dir = Path("sample_data")

    source_paths = [
        sample_dir / "auction_quantity_full_raw.json",
        sample_dir / "auction_quantity_multimarket_raw.json",
    ]

    all_rows = []

    for source_path in source_paths:
        if not source_path.exists():
            print(
                "WARNING: 파일이 없습니다:",
                source_path.resolve(),
            )
            continue

        payload = json.loads(source_path.read_text(encoding="utf-8"))

        if isinstance(payload, list):
            rows = payload
        elif isinstance(payload, dict):
            rows = []

            for value in payload.values():
                if isinstance(value, list):
                    rows.extend(value)
        else:
            raise TypeError(f"지원하지 않는 JSON 구조: {source_path}")

        all_rows.extend(rows)

        print(
            "loaded auction rows:",
            source_path.name,
            len(rows),
        )

    if not all_rows:
        raise RuntimeError("검증할 경매 원본이 없습니다.")

    return all_rows


def load_markets():
    path = Path("sample_data/standard_codes_full_raw.json")

    if not path.exists():
        raise RuntimeError(f"전체 표준코드 파일이 없습니다: {path.resolve()}")

    payload = json.loads(path.read_text(encoding="utf-8"))

    rows = payload.get("wholesaleMarkets", [])

    markets = []

    for row in rows:
        market_code = clean(row.get("whsl_mrkt_cd"))

        market_name = clean(row.get("whsl_mrkt_nm"))

        if market_code:
            markets.append(
                {
                    "market_code": market_code,
                    "market_name": market_name,
                }
            )

    if not markets:
        raise RuntimeError("도매시장 표준코드를 찾을 수 없습니다.")

    return markets


def cached_target_coverage(rows):
    reports = {}

    print()
    print("=" * 60)
    print("기존 경매 Raw의 대상 품목 커버리지")

    for target_name, codes in TARGETS.items():
        large_code, middle_code = codes

        matches = [
            row
            for row in rows
            if (
                clean(row.get("gds_lclsf_cd")) == large_code
                and clean(row.get("gds_mclsf_cd")) == middle_code
            )
        ]

        varieties = sorted(
            {
                (
                    clean(row.get("gds_sclsf_cd")),
                    clean(row.get("gds_sclsf_nm")),
                )
                for row in matches
            }
        )

        origins = {
            (
                clean(row.get("plor_cd")),
                clean(row.get("plor_nm")),
            )
            for row in matches
            if clean(row.get("plor_cd"))
        }

        valid_kg_rows = [
            row
            for row in matches
            if (
                clean(row.get("unit_nm")).lower() == "kg"
                and parse_decimal(row.get("unit_tot_qty")) is not None
            )
        ]

        print()
        print("target:", target_name)
        print(
            "classification code:",
            f"{large_code}-{middle_code}",
        )
        print("row count:", len(matches))
        print("variety count:", len(varieties))
        print(
            "varieties:",
            varieties[:30],
        )
        print("origin count:", len(origins))
        print(
            "valid kg quantity rows:",
            len(valid_kg_rows),
        )

        reports[target_name] = {
            "classification_code": [
                large_code,
                middle_code,
            ],
            "row_count": len(matches),
            "varieties": [list(value) for value in varieties],
            "origin_count": len(origins),
            "valid_kg_quantity_rows": len(valid_kg_rows),
        }

    return reports


def fetch_filtered_item(
    session,
    service_key,
    settlement_date,
    market_code,
    large_code,
    middle_code,
):
    params = {
        "serviceKey": service_key,
        "pageNo": "1",
        "numOfRows": str(ROWS_PER_REQUEST),
        "returnType": "json",
        "cond[trd_clcln_ymd::EQ]": (settlement_date),
        "cond[whsl_mrkt_cd::EQ]": market_code,
        # 상품 대분류와 중분류 검색조건
        "cond[gds_lclsf_cd::EQ]": large_code,
        "cond[gds_mclsf_cd::EQ]": middle_code,
    }

    response = session.get(
        AUCTION_URL,
        params=params,
        timeout=90,
    )
    response.encoding = "utf-8"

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

    if result_code not in {"0", "00", "INFO-0"}:
        raise RuntimeError(f"API 요청 실패: {result_code} / {result_message}")

    items_container = body.get("items") or {}

    items = normalize_items(items_container.get("item"))

    total_count = int(body.get("totalCount", 0))

    return items, total_count


def validate_filter_support(
    session,
    service_key,
):
    print()
    print("=" * 60)
    print("품목 필터 동작 확인")

    # 기존 원본에서 배추가 존재함을 확인한 조건
    items, total_count = fetch_filtered_item(
        session=session,
        service_key=service_key,
        settlement_date="2026-08-25",
        market_code="110001",
        large_code="10",
        middle_code="01",
    )

    print("control target: 배추")
    print("totalCount:", total_count)
    print("received rows:", len(items))

    if total_count == 0 or not items:
        raise RuntimeError(
            "배추 필터 결과가 없습니다. 품목 검색조건을 확인해야 합니다."
        )

    mismatches = [
        {
            "large_code": clean(row.get("gds_lclsf_cd")),
            "middle_code": clean(row.get("gds_mclsf_cd")),
            "item_name": clean(row.get("gds_mclsf_nm")),
        }
        for row in items
        if (
            clean(row.get("gds_lclsf_cd")) != "10"
            or clean(row.get("gds_mclsf_cd")) != "01"
        )
    ]

    print("filter mismatch rows:", mismatches)

    if mismatches:
        raise RuntimeError("품목 검색조건이 적용되지 않았습니다.")

    print("PASS: 상품 대·중분류 필터가 정상적으로 적용됩니다.")


def scan_rice(
    session,
    service_key,
    markets,
):
    rice_large_code, rice_middle_code = TARGETS["쌀"]

    findings = []
    request_count = 0

    print()
    print("=" * 60)
    print("전국 시장 쌀 경매 데이터 검색")
    print("scan dates:", SCAN_DATES)
    print("market count:", len(markets))
    print(
        "expected request count:",
        len(SCAN_DATES) * len(markets),
    )

    for settlement_date in SCAN_DATES:
        print()
        print("--- date:", settlement_date, "---")

        date_found_count = 0

        for market in markets:
            time.sleep(0.1)
            request_count += 1

            market_code = market["market_code"]
            market_name = market["market_name"]

            items, total_count = fetch_filtered_item(
                session=session,
                service_key=service_key,
                settlement_date=settlement_date,
                market_code=market_code,
                large_code=rice_large_code,
                middle_code=rice_middle_code,
            )

            mismatches = [
                row
                for row in items
                if (
                    clean(row.get("gds_lclsf_cd")) != rice_large_code
                    or clean(row.get("gds_mclsf_cd")) != rice_middle_code
                )
            ]

            if mismatches:
                raise RuntimeError("쌀 검색 중 품목 필터와 다른 데이터가 반환됐습니다.")

            if total_count == 0:
                continue

            date_found_count += total_count

            varieties = sorted(
                {
                    (
                        clean(row.get("gds_sclsf_cd")),
                        clean(row.get("gds_sclsf_nm")),
                    )
                    for row in items
                }
            )

            origins = sorted(
                {
                    (
                        clean(row.get("plor_cd")),
                        clean(row.get("plor_nm")),
                    )
                    for row in items
                    if clean(row.get("plor_cd"))
                }
            )

            valid_kg_rows = sum(
                1
                for row in items
                if (
                    clean(row.get("unit_nm")).lower() == "kg"
                    and parse_decimal(row.get("unit_tot_qty")) is not None
                )
            )

            finding = {
                "date": settlement_date,
                "market_code": market_code,
                "market_name": market_name,
                "total_count": total_count,
                "received_sample_rows": len(items),
                "varieties": [list(value) for value in varieties],
                "origins": [list(value) for value in origins],
                "valid_kg_sample_rows": (valid_kg_rows),
            }

            findings.append(finding)

            print(
                "FOUND:",
                settlement_date,
                market_code,
                market_name,
                "totalCount=",
                total_count,
                "varieties=",
                varieties,
            )

        print(
            "date total rice rows:",
            date_found_count,
        )

    return findings, request_count


def main():
    configure_utf8_stdio()

    service_key = os.getenv("PUBLIC_DATA_KEY")

    if not service_key:
        raise RuntimeError("PUBLIC_DATA_KEY가 없습니다. data-infra/.env를 확인하세요.")

    print("검증 목적: 경매원천 MVP 5개 품목 커버리지 확인")
    print("stdout encoding:", sys.stdout.encoding)

    auction_rows = load_auction_rows()
    markets = load_markets()

    print(
        "cached auction row count:",
        len(auction_rows),
    )
    print("standard market count:", len(markets))

    cached_reports = cached_target_coverage(auction_rows)

    session = make_session()

    validate_filter_support(
        session,
        service_key,
    )

    rice_findings, rice_request_count = scan_rice(
        session,
        service_key,
        markets,
    )

    sample_dir = Path("sample_data")
    sample_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    report_path = sample_dir / "auction_target_coverage_validation.json"

    report = {
        "cached_target_coverage": cached_reports,
        "rice_scan": {
            "dates": SCAN_DATES,
            "market_count": len(markets),
            "request_count": rice_request_count,
            "findings": rice_findings,
        },
    }

    report_path.write_text(
        json.dumps(
            report,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print()
    print("=" * 60)
    print(
        "rice scan request count:",
        rice_request_count,
    )
    print(
        "rice market-date findings:",
        len(rice_findings),
    )
    print(
        "validation report:",
        report_path.resolve(),
    )

    cached_available = {
        target_name
        for target_name, value in cached_reports.items()
        if value["row_count"] > 0
    }

    print(
        "targets found in cached raw:",
        sorted(cached_available),
    )

    if rice_findings:
        print("PASS: 경매원천에서 쌀 데이터를 제공하는 시장과 날짜를 확인했습니다.")
        print("PASS: MVP 5개 품목의 경매 데이터 활용 가능성을 확인했습니다.")
    else:
        print(
            "COVERAGE NOT FOUND: 대표 날짜 3개와 "
            "전국 33개 시장에서 쌀 경매 데이터를 "
            "찾지 못했습니다."
        )
        print(
            "쌀의 지역별 반입량은 이 경매 API로 "
            "만들 수 없을 가능성이 있으므로 "
            "대체 데이터가 필요합니다."
        )


if __name__ == "__main__":
    main()
