"""확장 품목·시장 매핑에 필요한 농축수산물 표준코드 전체 Raw를 수집한다."""

import argparse
import hashlib
import json
import math
import os
import re
import time
from datetime import datetime
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from mvp_pipeline.common import (
    SEOUL_TZ,
    configure_utf8_stdio,
    now_seoul_iso,
    parse_openapi_payload,
    write_json,
)
from mvp_pipeline.contracts import STANDARD_CODE_BRONZE_VERSION

BASE_URL = "https://apis.data.go.kr/B552845/katCode"
DEFAULT_OUTPUT_ROOT = Path("data/mvp/bronze/reference/standard_codes")
ENDPOINTS = {
    "units": {"unit_cd", "unit_nm"},
    "sizes": {"sz_cd", "sz_nm"},
    "wholesaleMarkets": {"whsl_mrkt_cd", "whsl_mrkt_nm"},
    "corps": {"corp_cd", "corp_nm"},
    "placeOrigins": {"plor_cd", "plor_nm"},
    "packagings": {"pkg_cd", "pkg_nm"},
    "grades": {"grd_cd", "grd_nm"},
    "goods": {
        "gds_lclsf_cd",
        "gds_lclsf_nm",
        "gds_mclsf_cd",
        "gds_mclsf_nm",
        "gds_sclsf_cd",
        "gds_sclsf_nm",
    },
}


def parse_args():
    parser = argparse.ArgumentParser(
        description="농축수산물 표준코드 8종 전체 페이지 Raw Snapshot 수집"
    )
    parser.add_argument(
        "--snapshot-id",
        default=datetime.now(SEOUL_TZ).strftime("%Y%m%d"),
        help="저장 Snapshot 식별자, 기본값 YYYYMMDD",
    )
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--page-size", type=int, default=1000)
    parser.add_argument("--request-interval", type=float, default=0.20)
    parser.add_argument("--timeout-seconds", type=float, default=90.0)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


def validate_snapshot_id(snapshot_id):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", snapshot_id):
        raise ValueError("snapshot-id는 영문·숫자·밑줄·하이픈만 사용할 수 있습니다.")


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


def sha256_bytes(content):
    return hashlib.sha256(content).hexdigest()


def parse_page_bytes(content, endpoint):
    try:
        payload = json.loads(content.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise RuntimeError(f"{endpoint} 응답이 UTF-8 JSON이 아닙니다.") from error
    body, items = parse_openapi_payload(payload)
    total_count = int(body.get("totalCount", 0))
    page_no = int(body.get("pageNo", 0) or 0)
    required_fields = ENDPOINTS[endpoint]
    missing_rows = [
        index for index, item in enumerate(items) if required_fields - set(item.keys())
    ]
    if missing_rows:
        raise RuntimeError(
            f"{endpoint} 필수 필드 누락 행이 있습니다: {missing_rows[:10]}"
        )
    return {
        "payload": payload,
        "items": items,
        "total_count": total_count,
        "page_no": page_no,
    }


def artifact_paths(output_root, snapshot_id, endpoint, page_no):
    directory = Path(output_root) / f"snapshot={snapshot_id}" / f"endpoint={endpoint}"
    stem = f"page={page_no:04d}"
    return directory / f"{stem}.json", directory / f"{stem}.metadata.json"


def completed_page(raw_path, metadata_path, endpoint, page_no):
    if not raw_path.exists() or not metadata_path.exists():
        return False
    try:
        content = raw_path.read_bytes()
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return all(
        (
            metadata.get("bronze_version") == STANDARD_CODE_BRONZE_VERSION,
            metadata.get("endpoint") == endpoint,
            metadata.get("page_no") == page_no,
            metadata.get("response_sha256") == sha256_bytes(content),
        )
    )


def write_bytes_atomic(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_suffix(path.suffix + ".tmp")
    temporary_path.write_bytes(content)
    temporary_path.replace(path)


def fetch_page(session, service_key, endpoint, page_no, page_size, timeout):
    response = session.get(
        f"{BASE_URL}/{endpoint}",
        params={
            "serviceKey": service_key,
            "pageNo": str(page_no),
            "numOfRows": str(page_size),
            "returnType": "json",
        },
        timeout=(10, timeout),
    )
    if response.status_code != 200:
        preview = response.content[:500].decode("utf-8", errors="replace")
        raise RuntimeError(f"{endpoint} HTTP {response.status_code}: {preview!r}")
    parsed = parse_page_bytes(response.content, endpoint)
    return response.content, parsed


def load_or_fetch_page(
    session,
    service_key,
    output_root,
    snapshot_id,
    endpoint,
    page_no,
    args,
):
    raw_path, metadata_path = artifact_paths(
        output_root, snapshot_id, endpoint, page_no
    )
    if not args.overwrite and completed_page(
        raw_path, metadata_path, endpoint, page_no
    ):
        content = raw_path.read_bytes()
        return parse_page_bytes(content, endpoint), False
    if (raw_path.exists() or metadata_path.exists()) and not args.overwrite:
        raise RuntimeError(
            "표준코드 Raw와 메타데이터가 불일치합니다. 확인 후 --overwrite를 "
            f"사용하세요: {raw_path}"
        )
    content, parsed = fetch_page(
        session,
        service_key,
        endpoint,
        page_no,
        args.page_size,
        args.timeout_seconds,
    )
    write_bytes_atomic(raw_path, content)
    write_json(
        metadata_path,
        {
            "bronze_version": STANDARD_CODE_BRONZE_VERSION,
            "snapshot_id": snapshot_id,
            "endpoint": endpoint,
            "page_no": page_no,
            "page_size": args.page_size,
            "received_item_count": len(parsed["items"]),
            "total_count": parsed["total_count"],
            "response_byte_size": len(content),
            "response_sha256": sha256_bytes(content),
            "collected_at": now_seoul_iso(),
        },
    )
    return parsed, True


def collect_endpoint(session, service_key, snapshot_id, endpoint, args):
    first, fetched = load_or_fetch_page(
        session,
        service_key,
        args.output_root,
        snapshot_id,
        endpoint,
        1,
        args,
    )
    total_count = first["total_count"]
    total_pages = max(1, math.ceil(total_count / args.page_size))
    received_count = len(first["items"])
    fetched_count = int(fetched)
    print(f"{endpoint}: page 1/{total_pages}, rows={received_count}")
    for page_no in range(2, total_pages + 1):
        if args.request_interval > 0:
            time.sleep(args.request_interval)
        parsed, fetched = load_or_fetch_page(
            session,
            service_key,
            args.output_root,
            snapshot_id,
            endpoint,
            page_no,
            args,
        )
        if parsed["total_count"] != total_count:
            raise RuntimeError(f"{endpoint} totalCount가 페이지 중 변경됐습니다.")
        received_count += len(parsed["items"])
        fetched_count += int(fetched)
        print(f"{endpoint}: page {page_no}/{total_pages}, cumulative={received_count}")
    if received_count != total_count:
        raise RuntimeError(
            f"{endpoint} 전체 건수 불일치: "
            f"expected={total_count}, actual={received_count}"
        )
    return {
        "endpoint": endpoint,
        "total_count": total_count,
        "total_pages": total_pages,
        "fetched_page_count": fetched_count,
        "skipped_page_count": total_pages - fetched_count,
    }


def main():
    configure_utf8_stdio()
    args = parse_args()
    validate_snapshot_id(args.snapshot_id)
    if not 1 <= args.page_size <= 1000:
        raise ValueError("page-size는 1~1000이어야 합니다.")
    if args.request_interval < 0 or args.timeout_seconds <= 0:
        raise ValueError("요청 간격은 0 이상, timeout은 0보다 커야 합니다.")
    print("농축수산물 표준코드 전체 Raw Snapshot 수집")
    print("snapshot id:", args.snapshot_id)
    print("endpoint count:", len(ENDPOINTS))
    print("output root:", args.output_root.resolve())
    if args.dry_run:
        print("DRY RUN: 최소 8건 요청, 실제 페이지 수는 첫 응답 후 결정합니다.")
        return

    service_key = os.getenv("PUBLIC_DATA_KEY", "").strip()
    if not service_key:
        raise RuntimeError(
            "PUBLIC_DATA_KEY가 없습니다. Docker 실행 시 data-infra/.env를 연결하세요."
        )
    session = make_session()
    results = [
        collect_endpoint(session, service_key, args.snapshot_id, endpoint, args)
        for endpoint in ENDPOINTS
    ]
    manifest_path = args.output_root / f"snapshot={args.snapshot_id}" / "manifest.json"
    write_json(
        manifest_path,
        {
            "status": "PASS",
            "bronze_version": STANDARD_CODE_BRONZE_VERSION,
            "snapshot_id": args.snapshot_id,
            "endpoint_count": len(results),
            "total_item_count": sum(result["total_count"] for result in results),
            "total_page_count": sum(result["total_pages"] for result in results),
            "fetched_page_count": sum(
                result["fetched_page_count"] for result in results
            ),
            "endpoints": results,
            "completed_at": now_seoul_iso(),
        },
    )
    print("PASS: 표준코드 8종의 전체 페이지 Raw를 수집했습니다.")
    print("manifest:", manifest_path.resolve())


if __name__ == "__main__":
    main()
