"""
경매원천 코드와 농축수산물 표준코드 교차검증

[요청]
표준코드 8개 API의 전체 페이지를 수집한다.

[검증]
경매원천에서 사용된 다음 코드가 표준코드에 존재하는지 확인한다.

- 단위코드
- 크기코드
- 도매시장코드
- 법인코드
- 산지코드
- 포장코드
- 등급코드
- 상품 대·중·소분류 코드

이미 저장한 경매 표본 JSON을 사용하므로 경매 API는 다시 호출하지 않는다.
"""

import json
import math
import os
import sys
import time
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

STANDARD_CODE_BASE_URL = "https://apis.data.go.kr/B552845/katCode"

ROWS_PER_PAGE = 1000

ENDPOINTS = [
    "units",
    "sizes",
    "wholesaleMarkets",
    "corps",
    "placeOrigins",
    "packagings",
    "grades",
    "goods",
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


def normalize_code(value):
    if value is None:
        return ""

    return str(value).strip()


def fetch_page(
    session,
    service_key,
    endpoint,
    page_no,
):
    url = f"{STANDARD_CODE_BASE_URL}/{endpoint}"

    params = {
        "serviceKey": service_key,
        "pageNo": str(page_no),
        "numOfRows": str(ROWS_PER_PAGE),
        "returnType": "json",
    }

    response = session.get(
        url,
        params=params,
        timeout=90,
    )
    response.encoding = "utf-8"

    if response.status_code != 200:
        print("API error response:")
        print(response.text[:3000])

        raise RuntimeError(f"{endpoint} HTTP 요청 실패: {response.status_code}")

    payload = response.json()
    root = payload.get("response", payload)
    header = root.get("header", {})
    body = root.get("body", {})

    result_code = str(header.get("resultCode", ""))
    result_message = header.get("resultMsg")

    if result_code not in {"0", "00", "INFO-0"}:
        raise RuntimeError(
            f"{endpoint} API 요청 실패: {result_code} / {result_message}"
        )

    items_container = body.get("items") or {}
    items = normalize_items(items_container.get("item"))

    total_count = int(body.get("totalCount", 0))

    return items, total_count


def fetch_all_codes(
    session,
    service_key,
    endpoint,
):
    first_items, total_count = fetch_page(
        session,
        service_key,
        endpoint,
        1,
    )

    total_pages = max(
        1,
        math.ceil(total_count / ROWS_PER_PAGE),
    )

    all_items = list(first_items)

    print()
    print("=" * 60)
    print("endpoint:", endpoint)
    print("totalCount:", total_count)
    print("total pages:", total_pages)
    print(f"page 1/{total_pages}: {len(first_items)}건")

    for page_no in range(2, total_pages + 1):
        time.sleep(0.1)

        items, page_total_count = fetch_page(
            session,
            service_key,
            endpoint,
            page_no,
        )

        if page_total_count != total_count:
            raise RuntimeError(
                f"{endpoint}의 totalCount가 페이지 조회 중 변경됐습니다."
            )

        all_items.extend(items)

        print(f"page {page_no}/{total_pages}: {len(items)}건, 누적 {len(all_items)}건")

    if len(all_items) != total_count:
        raise RuntimeError(
            f"{endpoint} 전체 건수 불일치: "
            f"expected={total_count}, "
            f"received={len(all_items)}"
        )

    return all_items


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
                "WARNING: 경매 표본 파일이 없습니다:",
                source_path.resolve(),
            )
            continue

        payload = json.loads(source_path.read_text(encoding="utf-8"))

        if isinstance(payload, list):
            rows = payload
        elif isinstance(payload, dict):
            rows = []

            for sample_rows in payload.values():
                if isinstance(sample_rows, list):
                    rows.extend(sample_rows)
        else:
            raise TypeError(f"지원하지 않는 경매 원본 형식: {source_path}")

        all_rows.extend(rows)

        print(
            "loaded auction rows:",
            source_path.name,
            len(rows),
        )

    if not all_rows:
        raise RuntimeError("교차검증할 경매원천 표본이 없습니다.")

    return all_rows


def get_used_single_codes(rows, field):
    return {
        normalize_code(row.get(field)) for row in rows if normalize_code(row.get(field))
    }


def get_master_single_codes(rows, field):
    return {
        normalize_code(row.get(field)) for row in rows if normalize_code(row.get(field))
    }


def get_used_goods_codes(rows):
    result = set()

    for row in rows:
        key = (
            normalize_code(row.get("gds_lclsf_cd")),
            normalize_code(row.get("gds_mclsf_cd")),
            normalize_code(row.get("gds_sclsf_cd")),
        )

        if all(key):
            result.add(key)

    return result


def get_master_goods_codes(rows):
    result = set()

    for row in rows:
        key = (
            normalize_code(row.get("gds_lclsf_cd")),
            normalize_code(row.get("gds_mclsf_cd")),
            normalize_code(row.get("gds_sclsf_cd")),
        )

        if all(key):
            result.add(key)

    return result


def validate_single_code(
    label,
    auction_rows,
    master_rows,
    auction_field,
    master_field,
):
    used_codes = get_used_single_codes(
        auction_rows,
        auction_field,
    )

    master_codes = get_master_single_codes(
        master_rows,
        master_field,
    )

    missing_codes = sorted(used_codes - master_codes)

    print()
    print(f"--- {label} ---")
    print("auction distinct codes:", len(used_codes))
    print("master distinct codes:", len(master_codes))
    print(
        "mapped codes:",
        len(used_codes) - len(missing_codes),
        "/",
        len(used_codes),
    )
    print("missing codes:", missing_codes[:30])

    return {
        "label": label,
        "auction_distinct_codes": len(used_codes),
        "master_distinct_codes": len(master_codes),
        "missing_codes": missing_codes,
        "passed": not missing_codes,
    }


def main():
    configure_utf8_stdio()

    service_key = os.getenv("PUBLIC_DATA_KEY")

    if not service_key:
        raise RuntimeError("PUBLIC_DATA_KEY가 없습니다. data-infra/.env를 확인하세요.")

    print("검증 목적: 경매원천과 표준코드 교차검증")
    print("rows per page:", ROWS_PER_PAGE)
    print("stdout encoding:", sys.stdout.encoding)

    auction_rows = load_auction_rows()

    print(
        "total auction sample rows:",
        len(auction_rows),
    )

    session = make_session()
    standard_codes = {}

    for endpoint in ENDPOINTS:
        standard_codes[endpoint] = fetch_all_codes(
            session,
            service_key,
            endpoint,
        )

    reports = []

    reports.append(
        validate_single_code(
            "단위코드",
            auction_rows,
            standard_codes["units"],
            "unit_cd",
            "unit_cd",
        )
    )

    reports.append(
        validate_single_code(
            "크기코드",
            auction_rows,
            standard_codes["sizes"],
            "sz_cd",
            "sz_cd",
        )
    )

    reports.append(
        validate_single_code(
            "도매시장코드",
            auction_rows,
            standard_codes["wholesaleMarkets"],
            "whsl_mrkt_cd",
            "whsl_mrkt_cd",
        )
    )

    reports.append(
        validate_single_code(
            "법인코드",
            auction_rows,
            standard_codes["corps"],
            "corp_cd",
            "corp_cd",
        )
    )

    reports.append(
        validate_single_code(
            "산지코드",
            auction_rows,
            standard_codes["placeOrigins"],
            "plor_cd",
            "plor_cd",
        )
    )

    reports.append(
        validate_single_code(
            "포장코드",
            auction_rows,
            standard_codes["packagings"],
            "pkg_cd",
            "pkg_cd",
        )
    )

    reports.append(
        validate_single_code(
            "등급코드",
            auction_rows,
            standard_codes["grades"],
            "grd_cd",
            "grd_cd",
        )
    )

    used_goods = get_used_goods_codes(auction_rows)
    master_goods = get_master_goods_codes(standard_codes["goods"])

    missing_goods = sorted(used_goods - master_goods)

    print()
    print("--- 품목·품종 분류코드 ---")
    print(
        "auction distinct code combinations:",
        len(used_goods),
    )
    print(
        "master distinct code combinations:",
        len(master_goods),
    )
    print(
        "mapped combinations:",
        len(used_goods) - len(missing_goods),
        "/",
        len(used_goods),
    )
    print(
        "missing combinations:",
        missing_goods[:30],
    )

    reports.append(
        {
            "label": "품목·품종 분류코드",
            "auction_distinct_codes": len(used_goods),
            "master_distinct_codes": len(master_goods),
            "missing_codes": [list(code) for code in missing_goods],
            "passed": not missing_goods,
        }
    )

    sample_dir = Path("sample_data")

    standard_raw_path = sample_dir / "standard_codes_full_raw.json"

    standard_raw_path.write_text(
        json.dumps(
            standard_codes,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    report_path = sample_dir / "auction_standard_code_crosscheck.json"

    failed_reports = [report for report in reports if not report["passed"]]

    report_path.write_text(
        json.dumps(
            {
                "auction_sample_rows": len(auction_rows),
                "reports": reports,
                "failed_reports": failed_reports,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print()
    print("=" * 60)
    print("tested code groups:", len(reports))
    print(
        "passed code groups:",
        len(reports) - len(failed_reports),
    )
    print(
        "failed code groups:",
        [report["label"] for report in failed_reports],
    )
    print(
        "standard code raw:",
        standard_raw_path.resolve(),
    )
    print(
        "validation report:",
        report_path.resolve(),
    )

    if failed_reports:
        raise RuntimeError("표준코드에서 찾을 수 없는 경매원천 코드가 있습니다.")

    print("PASS: 경매원천의 모든 표본 코드가 표준코드에 존재합니다.")


if __name__ == "__main__":
    main()
