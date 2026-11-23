"""
경매원천 데이터의 지연 등록·수정 여부를 반복 스냅샷으로 검증한다.

같은 거래정산일자를 D+1부터 D+7까지 매일 다시 조회해서 다음을 비교한다.

- 전체 행 수와 신규·삭제 행 수
- 동일 기본키 행의 원본 내용 변경
- 품목·시장별 총물량 변화
- 원본 수정시각(mdfcn_dt) 변화

실행할 때 AUCTION_DELAY_SETTLEMENT_DATE를 같은 날짜로 유지해야 한다.
스냅샷과 비교 보고서는 sample_data 아래에 저장되며 Git에 포함하지 않는다.
"""

import hashlib
import json
import math
import os
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

AUCTION_URL = "https://apis.data.go.kr/B552845/katOrigin/trades"
ROWS_PER_PAGE = 1000
SEOUL_TZ = ZoneInfo("Asia/Seoul")

MARKETS = {
    "110001": "서울가락",
    "210001": "부산엄궁",
    "220001": "대구북부",
    "240001": "광주각화",
    "250001": "대전오정",
}

ITEMS = {
    ("10", "01"): "배추",
    ("12", "01"): "양파",
    ("06", "01"): "사과",
    ("08", "04"): "딸기",
}

PRIMARY_KEY_FIELDS = (
    "trd_clcln_ymd",
    "whsl_mrkt_cd",
    "corp_cd",
    "spm_no",
    "auctn_seq",
    "auctn_seq2",
)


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


def fetch_page(
    session,
    service_key,
    settlement_date,
    market_code,
    large_code,
    middle_code,
    page_no,
):
    params = {
        "serviceKey": service_key,
        "pageNo": str(page_no),
        "numOfRows": str(ROWS_PER_PAGE),
        "returnType": "json",
        "cond[trd_clcln_ymd::EQ]": settlement_date,
        "cond[whsl_mrkt_cd::EQ]": market_code,
        "cond[gds_lclsf_cd::EQ]": large_code,
        "cond[gds_mclsf_cd::EQ]": middle_code,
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
    body = root.get("body", {})
    result_code = str(header.get("resultCode", ""))
    result_message = header.get("resultMsg")

    if result_code not in {"0", "00", "INFO-0"}:
        raise RuntimeError(f"API 요청 실패: {result_code} / {result_message}")

    items_container = body.get("items") or {}
    items = normalize_items(items_container.get("item"))
    total_count = int(body.get("totalCount", 0))
    return items, total_count


def fetch_all(
    session,
    service_key,
    settlement_date,
    market_code,
    large_code,
    middle_code,
):
    first_items, total_count = fetch_page(
        session,
        service_key,
        settlement_date,
        market_code,
        large_code,
        middle_code,
        1,
    )
    total_pages = max(1, math.ceil(total_count / ROWS_PER_PAGE))
    all_items = list(first_items)

    for page_no in range(2, total_pages + 1):
        items, page_total = fetch_page(
            session,
            service_key,
            settlement_date,
            market_code,
            large_code,
            middle_code,
            page_no,
        )
        if page_total != total_count:
            raise RuntimeError(
                "페이지 조회 중 totalCount가 변경됐습니다: "
                f"{total_count} -> {page_total}"
            )
        all_items.extend(items)

    if len(all_items) != total_count:
        raise RuntimeError(
            f"전체 건수 불일치: expected={total_count}, received={len(all_items)}"
        )

    return all_items, total_pages


def primary_key(row):
    values = tuple(str(row.get(field) or "").strip() for field in PRIMARY_KEY_FIELDS)
    if any(not value for value in values):
        raise RuntimeError(
            "기본키 필드가 비어 있는 행이 있습니다: "
            f"{dict(zip(PRIMARY_KEY_FIELDS, values, strict=True))}"
        )
    return "|".join(values)


def content_hash(row, include_modified_at):
    normalized = dict(row)
    if not include_modified_at:
        normalized.pop("mdfcn_dt", None)
    encoded = json.dumps(
        normalized,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def build_index(rows):
    index = {}
    for row in rows:
        key = primary_key(row)
        if key in index:
            raise RuntimeError(f"중복 기본키가 있습니다: {key}")
        index[key] = row
    return index


def summarize(rows):
    grouped = defaultdict(
        lambda: {
            "rows": 0,
            "quantity_kg": Decimal("0"),
            "invalid_quantity_rows": 0,
        }
    )
    total_quantity = Decimal("0")
    invalid_quantity_rows = 0

    for row in rows:
        market_code = str(row.get("whsl_mrkt_cd") or "").strip()
        item_key = (
            str(row.get("gds_lclsf_cd") or "").strip(),
            str(row.get("gds_mclsf_cd") or "").strip(),
        )
        item_name = ITEMS.get(item_key, "미매핑")
        group = grouped[(market_code, item_name)]
        group["rows"] += 1

        quantity = to_decimal(row.get("unit_tot_qty"))
        if quantity is None:
            group["invalid_quantity_rows"] += 1
            invalid_quantity_rows += 1
        else:
            group["quantity_kg"] += quantity
            total_quantity += quantity

    groups = []
    for (market_code, item_name), values in sorted(grouped.items()):
        groups.append(
            {
                "market_code": market_code,
                "market_name": MARKETS.get(market_code, "미매핑"),
                "item_name": item_name,
                "rows": values["rows"],
                "quantity_kg": str(values["quantity_kg"]),
                "invalid_quantity_rows": values["invalid_quantity_rows"],
            }
        )

    return {
        "rows": len(rows),
        "quantity_kg": str(total_quantity),
        "invalid_quantity_rows": invalid_quantity_rows,
        "groups": groups,
    }


def compare_snapshots(previous_rows, current_rows):
    previous = build_index(previous_rows)
    current = build_index(current_rows)
    previous_keys = set(previous)
    current_keys = set(current)
    added_keys = sorted(current_keys - previous_keys)
    removed_keys = sorted(previous_keys - current_keys)
    common_keys = previous_keys & current_keys
    content_changed_keys = []
    modified_at_only_keys = []

    for key in sorted(common_keys):
        previous_row = previous[key]
        current_row = current[key]
        if content_hash(previous_row, False) != content_hash(current_row, False):
            content_changed_keys.append(key)
        elif content_hash(previous_row, True) != content_hash(current_row, True):
            modified_at_only_keys.append(key)

    previous_summary = summarize(previous_rows)
    current_summary = summarize(current_rows)
    previous_quantity = Decimal(previous_summary["quantity_kg"])
    current_quantity = Decimal(current_summary["quantity_kg"])

    return {
        "previous_rows": len(previous_rows),
        "current_rows": len(current_rows),
        "row_delta": len(current_rows) - len(previous_rows),
        "added_rows": len(added_keys),
        "removed_rows": len(removed_keys),
        "content_changed_rows": len(content_changed_keys),
        "modified_at_only_rows": len(modified_at_only_keys),
        "previous_quantity_kg": str(previous_quantity),
        "current_quantity_kg": str(current_quantity),
        "quantity_delta_kg": str(current_quantity - previous_quantity),
        "added_key_samples": added_keys[:20],
        "removed_key_samples": removed_keys[:20],
        "content_changed_key_samples": content_changed_keys[:20],
        "modified_at_only_key_samples": modified_at_only_keys[:20],
    }


def load_snapshot(path):
    payload = json.loads(path.read_text(encoding="utf-8"))
    rows = payload.get("items")
    if not isinstance(rows, list):
        raise RuntimeError(f"스냅샷 items가 배열이 아닙니다: {path}")
    return payload, rows


def main():
    configure_utf8_stdio()
    service_key = os.getenv("PUBLIC_DATA_KEY", "").strip()
    if not service_key:
        raise RuntimeError("PUBLIC_DATA_KEY가 없습니다. data-infra/.env를 확인하세요.")

    now = datetime.now(SEOUL_TZ)
    default_date = (now.date() - timedelta(days=1)).isoformat()
    settlement_date = os.getenv("AUCTION_DELAY_SETTLEMENT_DATE", default_date).strip()
    try:
        settlement_day = date.fromisoformat(settlement_date)
    except ValueError as error:
        raise RuntimeError(
            "AUCTION_DELAY_SETTLEMENT_DATE는 YYYY-MM-DD 형식이어야 합니다."
        ) from error

    if settlement_day >= now.date():
        raise RuntimeError("정산일은 오늘보다 이전 날짜여야 합니다.")

    delay_day = (now.date() - settlement_day).days
    run_id = now.strftime("%Y%m%dT%H%M%S%z")
    sample_dir = Path("sample_data")
    snapshot_dir = sample_dir / "auction_delay_snapshots" / settlement_date
    report_dir = sample_dir / "auction_delay_reports" / settlement_date
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    report_dir.mkdir(parents=True, exist_ok=True)

    previous_paths = sorted(snapshot_dir.glob("*.json"))
    previous_path = previous_paths[-1] if previous_paths else None

    print("검증 목적: 경매원천 D+1~D+7 지연 등록·수정 비교")
    print("settlement date:", settlement_date)
    print("delay day:", f"D+{delay_day}")
    print("run time:", now.isoformat())
    print("market count:", len(MARKETS))
    print("item count:", len(ITEMS))
    print("previous snapshot:", previous_path or "없음")
    print("stdout encoding:", sys.stdout.encoding)

    session = make_session()
    all_items = []
    request_count = 0
    query_reports = []

    for market_code, market_name in MARKETS.items():
        for (large_code, middle_code), item_name in ITEMS.items():
            items, page_count = fetch_all(
                session,
                service_key,
                settlement_date,
                market_code,
                large_code,
                middle_code,
            )
            request_count += page_count
            all_items.extend(items)
            query_reports.append(
                {
                    "market_code": market_code,
                    "market_name": market_name,
                    "item_name": item_name,
                    "rows": len(items),
                    "pages": page_count,
                }
            )
            print(f"{market_name} / {item_name}: {len(items)}건, {page_count}페이지")

    build_index(all_items)
    current_summary = summarize(all_items)
    snapshot_payload = {
        "run_id": run_id,
        "run_at": now.isoformat(),
        "settlement_date": settlement_date,
        "delay_day": delay_day,
        "request_count": request_count,
        "query_reports": query_reports,
        "summary": current_summary,
        "items": all_items,
    }
    snapshot_path = snapshot_dir / f"{run_id}.json"
    snapshot_path.write_text(
        json.dumps(snapshot_payload, ensure_ascii=False),
        encoding="utf-8",
    )

    comparison = None
    previous_run_id = None
    if previous_path is not None:
        previous_payload, previous_rows = load_snapshot(previous_path)
        previous_run_id = previous_payload.get("run_id")
        comparison = compare_snapshots(previous_rows, all_items)

    report = {
        "run_id": run_id,
        "run_at": now.isoformat(),
        "settlement_date": settlement_date,
        "delay_day": delay_day,
        "previous_run_id": previous_run_id,
        "request_count": request_count,
        "current_summary": current_summary,
        "comparison": comparison,
        "snapshot_path": str(snapshot_path.resolve()),
    }
    report_path = report_dir / f"{run_id}.json"
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print()
    print("=" * 60)
    print("API request count:", request_count)
    print("current rows:", current_summary["rows"])
    print("current quantity kg:", current_summary["quantity_kg"])
    if comparison is None:
        print("BASELINE: 첫 스냅샷을 저장했습니다.")
    else:
        print("row delta:", comparison["row_delta"])
        print("added rows:", comparison["added_rows"])
        print("removed rows:", comparison["removed_rows"])
        print(
            "content changed rows:",
            comparison["content_changed_rows"],
        )
        print(
            "modified-at only rows:",
            comparison["modified_at_only_rows"],
        )
        print("quantity delta kg:", comparison["quantity_delta_kg"])
        if any(
            comparison[field]
            for field in (
                "added_rows",
                "removed_rows",
                "content_changed_rows",
                "modified_at_only_rows",
            )
        ):
            print("CHANGE DETECTED: 이전 스냅샷과 차이가 있습니다.")
        else:
            print("NO CHANGE: 이전 스냅샷과 동일합니다.")

    print("snapshot:", snapshot_path.resolve())
    print("validation report:", report_path.resolve())
    print(
        "주의: D+1~D+7 동안 같은 AUCTION_DELAY_SETTLEMENT_DATE로 "
        "매일 실행해야 지연 분포를 판단할 수 있습니다."
    )


if __name__ == "__main__":
    main()
