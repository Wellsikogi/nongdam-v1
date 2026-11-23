"""
전국 공영도매시장 경매원천정보 API 연결 검증

[API 요청]
GET https://apis.data.go.kr/B552845/katOrigin/trades

필수 검색 조건:
- 거래정산일자: 2026-08-25
- 도매시장코드: 110001

추가 조건:
- 첫 번째 페이지
- 최대 100건
- JSON 응답

[받아오는 데이터]
- 거래정산일자
- 도매시장과 법인
- 상품 대·중·소분류
- 법인 자체 품목·품종명
- 단위, 포장, 크기, 등급
- 물량과 단위총물량
- 낙찰가와 총가격
- 산지코드와 산지명
- 낙찰일시

[현재 검증 목표]
- API 호출 성공
- 데이터 최소 1건 수신
- 공식 응답 필드 존재
- 한글 품목·시장·산지명 정상
- 물량 관련 필드가 실제로 포함되는지 확인

[아직 판단하지 않는 것]
- qty가 상자 수인지 수량인지
- unit_tot_qty가 kg인지 여부
- 지역별 월 출하량 계산
- 표준코드 Cross Check
"""

import json
import os
import sys
from pathlib import Path

import requests

AUCTION_URL = "https://apis.data.go.kr/B552845/katOrigin/trades"

SETTLEMENT_DATE = "2026-08-25"
WHOLESALE_MARKET_CODE = "110001"

REQUIRED_FIELDS = {
    "trd_clcln_ymd",  # 거래정산일자
    "whsl_mrkt_cd",  # 도매시장코드
    "whsl_mrkt_nm",  # 도매시장명
    "corp_cd",  # 법인코드
    "corp_nm",  # 법인명
    "spm_no",  # 원표번호
    "auctn_seq",  # 경매순서
    "auctn_seq2",  # 경매순서2
    "trd_se",  # 매매구분
    "gds_lclsf_cd",  # 상품 대분류코드
    "gds_lclsf_nm",  # 상품 대분류명
    "gds_mclsf_cd",  # 상품 중분류코드
    "gds_mclsf_nm",  # 상품 중분류명
    "gds_sclsf_cd",  # 상품 소분류코드
    "gds_sclsf_nm",  # 상품 소분류명
    "corp_gds_cd",  # 법인상품코드
    "corp_gds_item_nm",  # 법인상품 품목명
    "corp_gds_vrty_nm",  # 법인상품 품종명
    "unit_qty",  # 단위물량
    "unit_cd",  # 단위코드
    "unit_nm",  # 단위명
    "pkg_cd",  # 포장코드
    "pkg_nm",  # 포장명
    "sz_cd",  # 크기코드
    "sz_nm",  # 크기명
    "grd_cd",  # 등급코드
    "grd_nm",  # 등급명
    "qty",  # 물량
    "scsbd_prc",  # 낙찰가
    "plor_cd",  # 산지코드
    "plor_nm",  # 산지명
    "spmt_se",  # 출하구분
    "unit_tot_qty",  # 단위총물량
    "totprc",  # 총가격
    "scsbd_dt",  # 낙찰일시
}

IMPORTANT_VALUE_FIELDS = {
    "trd_clcln_ymd",
    "whsl_mrkt_cd",
    "whsl_mrkt_nm",
    "gds_lclsf_cd",
    "gds_mclsf_cd",
    "gds_sclsf_cd",
    "unit_qty",
    "unit_cd",
    "qty",
    "plor_cd",
    "unit_tot_qty",
}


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
    """단일 객체 또는 배열로 오는 item을 항상 리스트로 변환한다."""
    if value is None:
        return []

    if isinstance(value, list):
        return value

    if isinstance(value, dict):
        return [value]

    raise TypeError(f"예상하지 못한 item 타입: {type(value).__name__}")


def has_value(value):
    """필드가 비어 있지 않은지 확인한다."""
    return value is not None and str(value).strip() not in {"", "-", "null", "None"}


def main():
    configure_utf8_stdio()

    service_key = os.getenv("PUBLIC_DATA_KEY")

    if not service_key:
        raise RuntimeError("PUBLIC_DATA_KEY가 없습니다. data-infra/.env를 확인하세요.")

    params = {
        "serviceKey": service_key,
        "pageNo": "1",
        "numOfRows": "100",
        "returnType": "json",
        # 공식 명세상 필수 조건이며 YYYY-MM-DD 형식이다.
        "cond[trd_clcln_ymd::EQ]": SETTLEMENT_DATE,
        # 공식 명세상 도매시장코드도 필수다.
        "cond[whsl_mrkt_cd::EQ]": WHOLESALE_MARKET_CODE,
    }

    print("Request URL:", AUCTION_URL)
    print("settlement date:", SETTLEMENT_DATE)
    print("wholesale market code:", WHOLESALE_MARKET_CODE)
    print("request page:", 1)
    print("request rows:", 100)

    response = requests.get(
        AUCTION_URL,
        params=params,
        timeout=60,
    )

    # 서버 명세와 관계없이 JSON 본문을 UTF-8로 해석한다.
    response.encoding = "utf-8"

    print("stdout encoding:", sys.stdout.encoding)
    print("HTTP status:", response.status_code)
    print(
        "Content-Type:",
        response.headers.get("Content-Type"),
    )

    if response.status_code != 200:
        print("API error response:")
        print(response.text[:3000])

        raise RuntimeError(f"HTTP 요청 실패: {response.status_code}")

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

    print("API resultCode:", result_code)
    print("API resultMsg:", result_msg)

    if result_code not in {"0", "00", "INFO-0"}:
        print("API error response:")
        print(
            json.dumps(
                payload,
                ensure_ascii=False,
                indent=2,
            )
        )

        raise RuntimeError(f"API 요청 실패: {result_code} / {result_msg}")

    items_container = body.get("items") or {}
    items = normalize_items(items_container.get("item"))

    print("totalCount:", body.get("totalCount"))
    print("received item count:", len(items))

    if not items:
        raise RuntimeError(
            "조건에 해당하는 경매원천정보가 없습니다. "
            "정산일자 또는 도매시장코드를 변경해야 합니다."
        )

    # 원본 응답을 인증키 없이 UTF-8 JSON으로 저장한다.
    sample_dir = Path("sample_data")
    sample_dir.mkdir(parents=True, exist_ok=True)

    raw_path = sample_dir / "auction_raw.json"
    raw_path.write_text(
        json.dumps(
            payload,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    rows_with_missing_fields = []

    for index, item in enumerate(items):
        missing_fields = sorted(REQUIRED_FIELDS - set(item.keys()))

        if missing_fields:
            rows_with_missing_fields.append(
                {
                    "index": index,
                    "missing_fields": missing_fields,
                }
            )

    print("sample fields:", sorted(items[0].keys()))
    print(
        "rows with missing required fields:",
        len(rows_with_missing_fields),
    )

    print()
    print("--- Important field population ---")

    for field in sorted(IMPORTANT_VALUE_FIELDS):
        populated_count = sum(1 for item in items if has_value(item.get(field)))

        print(f"{field}: {populated_count}/{len(items)} rows populated")

    market_names = sorted(
        {
            str(item.get("whsl_mrkt_nm", "")).strip()
            for item in items
            if has_value(item.get("whsl_mrkt_nm"))
        }
    )

    corporation_names = sorted(
        {
            str(item.get("corp_nm", "")).strip()
            for item in items
            if has_value(item.get("corp_nm"))
        }
    )

    origin_names = sorted(
        {
            str(item.get("plor_nm", "")).strip()
            for item in items
            if has_value(item.get("plor_nm"))
        }
    )

    unit_names = sorted(
        {
            str(item.get("unit_nm", "")).strip()
            for item in items
            if has_value(item.get("unit_nm"))
        }
    )

    print()
    print("--- Distinct values in sample ---")
    print("market names:", market_names)
    print("corporation names:", corporation_names)
    print("sample origin names:", origin_names[:30])
    print("unit names:", unit_names)

    print()
    print("--- Auction row samples ---")

    for item in items[:10]:
        print(
            json.dumps(
                {
                    "settlement_date": item.get("trd_clcln_ymd"),
                    "market": item.get("whsl_mrkt_nm"),
                    "corporation": item.get("corp_nm"),
                    "category": item.get("gds_lclsf_nm"),
                    "item": item.get("gds_mclsf_nm"),
                    "variety": item.get("gds_sclsf_nm"),
                    "corporation_item": item.get("corp_gds_item_nm"),
                    "corporation_variety": item.get("corp_gds_vrty_nm"),
                    "origin_code": item.get("plor_cd"),
                    "origin_name": item.get("plor_nm"),
                    "unit_qty": item.get("unit_qty"),
                    "unit_code": item.get("unit_cd"),
                    "unit_name": item.get("unit_nm"),
                    "quantity": item.get("qty"),
                    "unit_total_quantity": item.get("unit_tot_qty"),
                    "successful_bid_price": item.get("scsbd_prc"),
                    "total_price": item.get("totprc"),
                    "successful_bid_datetime": item.get("scsbd_dt"),
                },
                ensure_ascii=False,
            )
        )

    if rows_with_missing_fields:
        raise RuntimeError("공식 명세의 필드가 누락된 응답 행이 있습니다.")

    print()
    print("PASS: 전국 공영도매시장 경매원천정보에서 데이터를 정상적으로 받았습니다.")
    print("주의: 물량 필드의 의미와 kg 환산 공식은 아직 확정하지 않았습니다.")
    print("raw sample:", raw_path.resolve())


if __name__ == "__main__":
    main()
