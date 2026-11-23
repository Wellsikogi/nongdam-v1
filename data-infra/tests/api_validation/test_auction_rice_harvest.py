"""
쌀 수확기 공영도매시장 경매 데이터 검증

1차:
- 2025년 10월·11월
- 전국 33개 시장
- 미곡류(01) > 쌀(03) 검색

2차:
- 정확한 쌀이 없으면 전체 미곡류(01) 검색
- 벼, 찹쌀, 현미 등 인접 분류 확인
"""

import json
import os
import sys
import time
from collections import Counter
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

AUCTION_URL = "https://apis.data.go.kr/B552845/katOrigin/trades"

HARVEST_DATES = [
    "2025-10-15",
    "2025-11-12",
]

PAGE_SIZE = 1000

GRAIN_LARGE_CODE = "01"
RICE_MIDDLE_CODE = "03"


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


def clean(value):
    if value is None:
        return ""

    return str(value).strip()


def normalize_items(value):
    if value is None:
        return []

    if isinstance(value, list):
        return value

    if isinstance(value, dict):
        return [value]

    raise TypeError(f"예상하지 못한 item 타입: {type(value).__name__}")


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


def load_markets():
    path = Path("sample_data/standard_codes_full_raw.json")

    if not path.exists():
        raise RuntimeError(f"표준코드 전체 파일이 없습니다: {path.resolve()}")

    payload = json.loads(path.read_text(encoding="utf-8"))

    market_rows = payload.get(
        "wholesaleMarkets",
        [],
    )

    markets = []

    for row in market_rows:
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
        raise RuntimeError("도매시장 표준코드가 없습니다.")

    return markets


def fetch_filtered(
    session,
    service_key,
    settlement_date,
    market_code,
    middle_code=None,
):
    params = {
        "serviceKey": service_key,
        "pageNo": "1",
        "numOfRows": str(PAGE_SIZE),
        "returnType": "json",
        "cond[trd_clcln_ymd::EQ]": (settlement_date),
        "cond[whsl_mrkt_cd::EQ]": market_code,
        "cond[gds_lclsf_cd::EQ]": (GRAIN_LARGE_CODE),
    }

    if middle_code is not None:
        params["cond[gds_mclsf_cd::EQ]"] = middle_code

    response = session.get(
        AUCTION_URL,
        params=params,
        timeout=90,
    )
    response.encoding = "utf-8"

    if response.status_code != 200:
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


def scan_markets(
    session,
    service_key,
    markets,
    middle_code,
    scan_name,
):
    findings = []
    request_count = 0

    print()
    print("=" * 60)
    print("scan:", scan_name)
    print("dates:", HARVEST_DATES)
    print("market count:", len(markets))

    for settlement_date in HARVEST_DATES:
        date_total_count = 0

        print()
        print("--- date:", settlement_date, "---")

        for market in markets:
            time.sleep(0.1)
            request_count += 1

            items, total_count = fetch_filtered(
                session=session,
                service_key=service_key,
                settlement_date=settlement_date,
                market_code=(market["market_code"]),
                middle_code=middle_code,
            )

            if total_count == 0:
                continue

            # 필터가 제대로 적용됐는지 확인한다.
            filter_mismatches = []

            for row in items:
                large_code = clean(row.get("gds_lclsf_cd"))
                row_middle_code = clean(row.get("gds_mclsf_cd"))

                if large_code != GRAIN_LARGE_CODE:
                    filter_mismatches.append(row)
                    continue

                if middle_code is not None and row_middle_code != middle_code:
                    filter_mismatches.append(row)

            if filter_mismatches:
                raise RuntimeError("미곡류 검색조건과 다른 데이터가 반환됐습니다.")

            date_total_count += total_count

            categories = Counter(
                (
                    clean(row.get("gds_mclsf_cd")),
                    clean(row.get("gds_mclsf_nm")),
                )
                for row in items
            )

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

            finding = {
                "date": settlement_date,
                "market_code": (market["market_code"]),
                "market_name": (market["market_name"]),
                "total_count": total_count,
                "received_sample_rows": len(items),
                "categories": [
                    {
                        "middle_code": code,
                        "middle_name": name,
                        "sample_count": count,
                    }
                    for (code, name), count in categories.most_common()
                ],
                "varieties": [list(value) for value in varieties],
                "origin_sample_count": len(origins),
                "origins": [list(value) for value in origins[:20]],
            }

            findings.append(finding)

            print(
                "FOUND:",
                settlement_date,
                market["market_code"],
                market["market_name"],
                "totalCount=",
                total_count,
                "categories=",
                list(categories.items()),
            )

        print(
            "date total rows:",
            date_total_count,
        )

    return findings, request_count


def main():
    configure_utf8_stdio()

    service_key = os.getenv("PUBLIC_DATA_KEY")

    if not service_key:
        raise RuntimeError("PUBLIC_DATA_KEY가 없습니다. data-infra/.env를 확인하세요.")

    print("검증 목적: 수확기 쌀·미곡류 경매 데이터 확인")
    print("stdout encoding:", sys.stdout.encoding)

    markets = load_markets()

    print("standard market count:", len(markets))
    print(
        "maximum API request count:",
        len(markets) * len(HARVEST_DATES) * 2,
    )

    session = make_session()

    rice_findings, rice_requests = scan_markets(
        session=session,
        service_key=service_key,
        markets=markets,
        middle_code=RICE_MIDDLE_CODE,
        scan_name="쌀(01-03)",
    )

    grain_findings = []
    grain_requests = 0

    if not rice_findings:
        print()
        print("정확한 쌀 데이터가 없어 전체 미곡류를 추가 검색합니다.")

        grain_findings, grain_requests = scan_markets(
            session=session,
            service_key=service_key,
            markets=markets,
            middle_code=None,
            scan_name="전체 미곡류(01)",
        )

    report = {
        "harvest_dates": HARVEST_DATES,
        "market_count": len(markets),
        "rice_findings": rice_findings,
        "grain_findings": grain_findings,
        "request_count": (rice_requests + grain_requests),
    }

    sample_dir = Path("sample_data")
    sample_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    report_path = sample_dir / "auction_rice_harvest_validation.json"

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
        "API request count:",
        rice_requests + grain_requests,
    )
    print(
        "rice market-date findings:",
        len(rice_findings),
    )
    print(
        "grain market-date findings:",
        len(grain_findings),
    )
    print(
        "validation report:",
        report_path.resolve(),
    )

    if rice_findings:
        print("PASS: 수확기 공영도매시장에서 쌀 경매 데이터를 확인했습니다.")
    elif grain_findings:
        print(
            "RICE NOT FOUND: 정확한 쌀 거래는 없지만 다른 미곡류 거래는 확인했습니다."
        )
        print("벼·현미·찹쌀을 쌀과 동일하게 사용하면 안 되므로 별도 판단이 필요합니다.")
    else:
        print(
            "RICE/GRAIN NOT FOUND: 수확기에도 "
            "공영도매시장에서 쌀과 미곡류 "
            "거래를 찾지 못했습니다."
        )
        print("쌀 지역별 반입량은 별도의 RPC·생산량 데이터가 필요합니다.")


if __name__ == "__main__":
    main()
