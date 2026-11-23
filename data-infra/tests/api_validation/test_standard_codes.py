"""
농축수산물 표준코드 API 연결 검증

[API 요청]
Base URL:
https://apis.data.go.kr/B552845/katCode

다음 8개 API에 각각 GET 요청을 보낸다.

1. /units
   → 단위코드, 단위명

2. /sizes
   → 크기코드, 크기명

3. /wholesaleMarkets
   → 도매시장코드, 도매시장명

4. /corps
   → 도매시장 법인코드, 법인명

5. /placeOrigins
   → 산지코드, 산지명

6. /packagings
   → 포장코드, 포장명

7. /grades
   → 등급코드, 등급명

8. /goods
   → 상품 대분류·중분류·소분류 코드와 명칭

[현재 검증 범위]
- 각 API가 HTTP 200을 반환하는지 확인
- API 결과코드가 정상인지 확인
- 데이터가 최소 1건 이상 존재하는지 확인
- 명세에 정의된 필드가 응답에 존재하는지 확인
- 각 API에서 최대 100건만 Sample로 받는다

[아직 하지 않는 검증]
- 경매원천 코드와 실제 Cross Check
- 전체 표준코드 페이지 수집
- 산지코드를 프로젝트 16개 지역으로 변환
"""

import json
import os
from pathlib import Path

import requests

BASE_URL = "https://apis.data.go.kr/B552845/katCode"

# 각 Endpoint가 어떤 데이터를 요청하고,
# 응답에서 어떤 필드를 받아야 하는지 정의한다.
ENDPOINTS = {
    "units": {
        "description": "단위코드",
        "required_fields": {
            "unit_cd",
            "unit_nm",
        },
    },
    "sizes": {
        "description": "크기코드",
        "required_fields": {
            "sz_cd",
            "sz_nm",
        },
    },
    "wholesaleMarkets": {
        "description": "도매시장코드",
        "required_fields": {
            "whsl_mrkt_cd",
            "whsl_mrkt_nm",
        },
    },
    "corps": {
        "description": "법인코드",
        "required_fields": {
            "corp_cd",
            "corp_nm",
        },
    },
    "placeOrigins": {
        "description": "산지코드",
        "required_fields": {
            "plor_cd",
            "plor_nm",
        },
    },
    "packagings": {
        "description": "포장코드",
        "required_fields": {
            "pkg_cd",
            "pkg_nm",
        },
    },
    "grades": {
        "description": "등급코드",
        "required_fields": {
            "grd_cd",
            "grd_nm",
        },
    },
    "goods": {
        "description": "품목 대·중·소분류 코드",
        "required_fields": {
            "gds_lclsf_cd",
            "gds_lclsf_nm",
            "gds_mclsf_cd",
            "gds_mclsf_nm",
            "gds_sclsf_cd",
            "gds_sclsf_nm",
        },
    },
}


def normalize_items(value):
    """API item을 항상 리스트 형태로 변환한다."""
    if value is None:
        return []

    if isinstance(value, list):
        return value

    if isinstance(value, dict):
        return [value]

    raise TypeError(f"예상하지 못한 item 타입: {type(value).__name__}")


def main():
    service_key = os.getenv("PUBLIC_DATA_KEY")

    if not service_key:
        raise RuntimeError("PUBLIC_DATA_KEY가 없습니다. data-infra/.env를 확인하세요.")

    session = requests.Session()

    # 인증키는 저장하지 않고 API 응답만 저장한다.
    saved_responses = {}

    failed_endpoints = []

    for endpoint, config in ENDPOINTS.items():
        url = f"{BASE_URL}/{endpoint}"

        # 각 표준코드 API의 첫 100건을 JSON으로 요청한다.
        params = {
            "serviceKey": service_key,
            "pageNo": "1",
            "numOfRows": "100",
            "returnType": "json",
        }

        print()
        print("=" * 60)
        print("API:", config["description"])
        print("Endpoint:", endpoint)
        print("Request URL:", url)
        print("Request page:", 1)
        print("Request rows:", 100)

        response = session.get(
            url,
            params=params,
            timeout=60,
        )

        print("HTTP status:", response.status_code)
        print(
            "Content-Type:",
            response.headers.get("Content-Type"),
        )

        if response.status_code != 200:
            print("Error response:")
            print(response.text[:3000])

            failed_endpoints.append(
                {
                    "endpoint": endpoint,
                    "reason": f"HTTP {response.status_code}",
                }
            )

            continue

        try:
            payload = response.json()
        except requests.exceptions.JSONDecodeError:
            print("JSON이 아닌 응답입니다:")
            print(response.text[:3000])

            failed_endpoints.append(
                {
                    "endpoint": endpoint,
                    "reason": "JSON decode error",
                }
            )

            continue

        saved_responses[endpoint] = payload

        # 표준코드 API는 response 아래에 header와 body가 있다.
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

            failed_endpoints.append(
                {
                    "endpoint": endpoint,
                    "reason": (f"API {result_code}: {result_msg}"),
                }
            )

            continue

        items_container = body.get("items") or {}
        items = normalize_items(items_container.get("item"))

        total_count = int(body.get("totalCount", 0))

        print("totalCount:", total_count)
        print("received item count:", len(items))

        if not items:
            print("FAIL: 데이터가 한 건도 없습니다.")

            failed_endpoints.append(
                {
                    "endpoint": endpoint,
                    "reason": "empty items",
                }
            )

            continue

        required_fields = config["required_fields"]

        rows_with_missing_fields = []

        for index, item in enumerate(items):
            missing_fields = sorted(required_fields - set(item.keys()))

            if missing_fields:
                rows_with_missing_fields.append(
                    {
                        "index": index,
                        "missing_fields": missing_fields,
                    }
                )

        print(
            "sample fields:",
            sorted(items[0].keys()),
        )
        print(
            "rows with missing required fields:",
            len(rows_with_missing_fields),
        )

        print("sample rows:")

        for item in items[:3]:
            print(
                json.dumps(
                    item,
                    ensure_ascii=False,
                )
            )

        if rows_with_missing_fields:
            failed_endpoints.append(
                {
                    "endpoint": endpoint,
                    "reason": "missing required fields",
                }
            )

            continue

        print(f"PASS: {config['description']} API에서 데이터를 정상적으로 받았습니다.")

    sample_dir = Path("sample_data")
    sample_dir.mkdir(parents=True, exist_ok=True)

    raw_path = sample_dir / "standard_codes_raw.json"

    # 8개 표준코드 API 응답을 하나의 JSON에 Endpoint별로 저장한다.
    raw_document = {
        "base_url": BASE_URL,
        "requested_page": 1,
        "requested_rows_per_endpoint": 100,
        "responses": saved_responses,
    }

    with raw_path.open("w", encoding="utf-8") as file:
        json.dump(
            raw_document,
            file,
            ensure_ascii=False,
            indent=2,
        )

    print()
    print("=" * 60)
    print("tested endpoint count:", len(ENDPOINTS))
    print(
        "successful endpoint count:",
        len(ENDPOINTS) - len(failed_endpoints),
    )
    print("failed endpoints:", failed_endpoints)
    print("raw sample:", raw_path.resolve())

    if failed_endpoints:
        raise RuntimeError("일부 표준코드 API 검증에 실패했습니다.")

    print("PASS: 농축수산물 표준코드 8개 API에서 모두 데이터를 정상적으로 받았습니다.")


if __name__ == "__main__":
    main()
