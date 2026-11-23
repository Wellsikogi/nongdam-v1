"""수집 완료된 경매 Bronze의 구조와 요청 범위를 월 단위로 검증한다."""

import argparse
import hashlib
import json
import math
import re
from datetime import date, datetime
from pathlib import Path

from mvp_pipeline.common import configure_utf8_stdio, now_seoul_iso, write_json
from mvp_pipeline.reference_data import (
    DEFAULT_AUCTION_COLLECTION_SCOPE,
    DEFAULT_OPERATIONAL_ITEM_SCOPE,
    load_auction_collection_scope,
)

DEFAULT_INPUT_ROOT = Path("data/mvp/bronze/auction")
DEFAULT_REPORT_PATH = Path("data/mvp/quality/auction_bronze_validation.json")
PARTITION_PATTERN = re.compile(
    r"year=(?P<year>\d{4})/month=(?P<month>\d{2})/"
    r"market=(?P<market>\d+)/item=(?P<item>[A-Z0-9_]+)\.json$"
)
REQUIRED_ROW_FIELDS = {
    "trd_clcln_ymd",
    "whsl_mrkt_cd",
    "gds_lclsf_cd",
    "gds_mclsf_cd",
    "unit_qty",
    "qty",
    "unit_tot_qty",
    "scsbd_prc",
    "totprc",
    "plor_cd",
}
MAX_ERROR_SAMPLES = 100


def parse_args():
    parser = argparse.ArgumentParser(
        description="경매 Bronze 전체 파일의 JSON·메타데이터·행 범위를 검증"
    )
    parser.add_argument("--start-month", required=True, help="시작 월: YYYY-MM")
    parser.add_argument("--end-month", required=True, help="종료 월: YYYY-MM")
    parser.add_argument("--input-root", type=Path, default=DEFAULT_INPUT_ROOT)
    parser.add_argument(
        "--collection-config",
        type=Path,
        default=DEFAULT_AUCTION_COLLECTION_SCOPE,
    )
    parser.add_argument(
        "--operational-item-config",
        type=Path,
        default=DEFAULT_OPERATIONAL_ITEM_SCOPE,
    )
    parser.add_argument("--expected-market-count", type=int, default=33)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT_PATH)
    return parser.parse_args()


def parse_month(value):
    try:
        return datetime.strptime(value, "%Y-%m").date().replace(day=1)
    except ValueError as error:
        raise ValueError(f"잘못된 월 형식입니다: {value!r}, YYYY-MM 필요") from error


def next_month(value):
    if value.month == 12:
        return date(value.year + 1, 1, 1)
    return date(value.year, value.month + 1, 1)


def iter_months(start_month, end_month):
    if start_month > end_month:
        raise ValueError("start-month는 end-month보다 늦을 수 없습니다.")
    current = start_month
    while current <= end_month:
        yield current
        current = next_month(current)


def add_error(errors, message):
    if len(errors) < MAX_ERROR_SAMPLES:
        errors.append(message)


def validate_partition(path, input_root, item_index):
    relative_path = path.relative_to(input_root).as_posix()
    match = PARTITION_PATTERN.fullmatch(relative_path)
    errors = []
    if not match:
        return None, [f"파티션 경로 형식 오류: {relative_path}"]

    raw_bytes = path.read_bytes()
    try:
        payload = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        return None, [f"UTF-8 JSON 파싱 실패: {relative_path}: {error}"]

    metadata = payload.get("metadata")
    rows = payload.get("rows")
    if not isinstance(metadata, dict) or not isinstance(rows, list):
        return None, [f"metadata 또는 rows 구조 오류: {relative_path}"]

    year = int(match.group("year"))
    month = int(match.group("month"))
    path_market = match.group("market")
    path_item = match.group("item")
    configured_item = item_index.get(path_item)
    if configured_item is None:
        add_error(errors, f"비활성/미등록 품목 파티션: {relative_path}")

    expected_start = date(year, month, 1)
    expected_end = next_month(expected_start)
    request_start_text = metadata.get("request_start_date")
    request_end_text = metadata.get("request_end_date")
    try:
        request_start = date.fromisoformat(request_start_text)
        request_end = date.fromisoformat(request_end_text)
    except (TypeError, ValueError):
        request_start = None
        request_end = None
        add_error(errors, f"요청 날짜 메타데이터 오류: {relative_path}")

    if request_start and request_start != expected_start:
        add_error(
            errors,
            f"요청 시작일/파티션 불일치: {relative_path}: {request_start}",
        )
    if request_end and not (expected_start <= request_end < expected_end):
        add_error(
            errors,
            f"요청 종료일/파티션 불일치: {relative_path}: {request_end}",
        )
    if metadata.get("market_code") != path_market:
        add_error(errors, f"시장 메타데이터/경로 불일치: {relative_path}")
    if metadata.get("item_code") != path_item:
        add_error(errors, f"품목 메타데이터/경로 불일치: {relative_path}")

    total_count = metadata.get("total_count")
    if total_count != len(rows):
        add_error(
            errors,
            f"행 수 불일치: {relative_path}: metadata={total_count}, rows={len(rows)}",
        )

    total_pages = metadata.get("total_pages")
    api_request_count = metadata.get("api_request_count")
    expected_pages = math.ceil(len(rows) / 1000) if rows else 0
    if total_pages != expected_pages:
        add_error(
            errors,
            f"페이지 수 불일치: {relative_path}: metadata={total_pages}, expected={expected_pages}",
        )
    expected_requests = max(1, expected_pages)
    if api_request_count != expected_requests:
        add_error(
            errors,
            f"API 요청 수 불일치: {relative_path}: metadata={api_request_count}, expected={expected_requests}",
        )

    for row_number, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            add_error(errors, f"행 객체 형식 오류: {relative_path} row={row_number}")
            continue
        missing_fields = REQUIRED_ROW_FIELDS - set(row)
        if missing_fields:
            add_error(
                errors,
                f"필수 필드 누락: {relative_path} row={row_number} fields={sorted(missing_fields)}",
            )

        transaction_text = row.get("trd_clcln_ymd")
        try:
            transaction_date = date.fromisoformat(transaction_text)
        except (TypeError, ValueError):
            add_error(
                errors,
                f"거래일 형식 오류: {relative_path} row={row_number}: {transaction_text!r}",
            )
            continue
        if (
            request_start
            and request_end
            and not (request_start <= transaction_date <= request_end)
        ):
            add_error(
                errors,
                f"거래일 요청범위 이탈: {relative_path} row={row_number}: {transaction_date}",
            )
        if row.get("whsl_mrkt_cd") != path_market:
            add_error(
                errors,
                f"행 시장코드 불일치: {relative_path} row={row_number}",
            )
        if configured_item and (
            row.get("gds_lclsf_cd") != configured_item["auction_lclsf_cd"]
            or row.get("gds_mclsf_cd") != configured_item["auction_mclsf_cd"]
        ):
            add_error(
                errors,
                f"행 품목분류 불일치: {relative_path} row={row_number}",
            )

    return {
        "relative_path": relative_path,
        "market_code": path_market,
        "item_code": path_item,
        "row_count": len(rows),
        "byte_size": len(raw_bytes),
        "sha256": hashlib.sha256(raw_bytes).hexdigest(),
    }, errors


def validate_history(
    input_root,
    start_month,
    end_month,
    item_rows,
    expected_market_count,
):
    item_index = {
        row.get("collection_code") or row["item_code"]: row for row in item_rows
    }
    expected_item_codes = set(item_index)
    expected_partitions_per_month = expected_market_count * len(expected_item_codes)
    errors = []
    file_results = []
    month_results = []

    for month in iter_months(start_month, end_month):
        month_path = input_root / f"year={month.year:04d}" / f"month={month.month:02d}"
        paths = sorted(month_path.glob("market=*/item=*.json"))
        if len(paths) != expected_partitions_per_month:
            add_error(
                errors,
                f"월 파티션 수 불일치: {month:%Y-%m}: actual={len(paths)}, expected={expected_partitions_per_month}",
            )

        month_files = []
        for path in paths:
            result, partition_errors = validate_partition(path, input_root, item_index)
            errors.extend(partition_errors[: max(0, MAX_ERROR_SAMPLES - len(errors))])
            if result:
                file_results.append(result)
                month_files.append(result)

        markets = {row["market_code"] for row in month_files}
        item_codes = {row["item_code"] for row in month_files}
        if len(markets) != expected_market_count:
            add_error(
                errors,
                f"월 시장 수 불일치: {month:%Y-%m}: actual={len(markets)}, expected={expected_market_count}",
            )
        if item_codes != expected_item_codes:
            add_error(
                errors,
                f"월 품목 집합 불일치: {month:%Y-%m}: actual={sorted(item_codes)}, expected={sorted(expected_item_codes)}",
            )

        month_results.append(
            {
                "month": month.strftime("%Y-%m"),
                "file_count": len(month_files),
                "market_count": len(markets),
                "item_codes": sorted(item_codes),
                "row_count": sum(row["row_count"] for row in month_files),
                "empty_file_count": sum(row["row_count"] == 0 for row in month_files),
                "byte_size": sum(row["byte_size"] for row in month_files),
            }
        )

    aggregate_hash = hashlib.sha256()
    for row in sorted(file_results, key=lambda value: value["relative_path"]):
        aggregate_hash.update(row["relative_path"].encode("utf-8"))
        aggregate_hash.update(row["sha256"].encode("ascii"))

    return {
        "status": "PASS" if not errors else "FAIL",
        "input_root": str(input_root),
        "start_month": start_month.strftime("%Y-%m"),
        "end_month": end_month.strftime("%Y-%m"),
        "expected_market_count": expected_market_count,
        "expected_item_codes": sorted(expected_item_codes),
        "expected_partitions_per_month": expected_partitions_per_month,
        "file_count": len(file_results),
        "row_count": sum(row["row_count"] for row in file_results),
        "empty_file_count": sum(row["row_count"] == 0 for row in file_results),
        "byte_size": sum(row["byte_size"] for row in file_results),
        "aggregate_sha256": aggregate_hash.hexdigest(),
        "months": month_results,
        "validation_error_count": len(errors),
        "validation_error_samples": errors,
        "validated_at": now_seoul_iso(),
    }


def main():
    configure_utf8_stdio()
    args = parse_args()
    if args.expected_market_count <= 0:
        raise ValueError("expected-market-count는 0보다 커야 합니다.")
    report = validate_history(
        input_root=args.input_root,
        start_month=parse_month(args.start_month),
        end_month=parse_month(args.end_month),
        item_rows=load_auction_collection_scope(
            args.collection_config,
            item_scope_path=args.operational_item_config,
        ),
        expected_market_count=args.expected_market_count,
    )
    write_json(args.report, report)

    print("=" * 60)
    print("경매 Bronze 전체 검증 결과")
    print("status:", report["status"])
    print("file count:", report["file_count"])
    print("row count:", report["row_count"])
    print("empty file count:", report["empty_file_count"])
    print("data size (GiB):", round(report["byte_size"] / (1024**3), 3))
    print("aggregate SHA-256:", report["aggregate_sha256"])
    print("report:", args.report)
    if report["validation_error_count"]:
        for error in report["validation_error_samples"][:10]:
            print("ERROR:", error)
        raise RuntimeError("경매 Bronze 무결성 검증에 실패했습니다.")
    print("PASS: 경매 Bronze의 파일·JSON·요청 범위·시장·품목·행 수를 확인했습니다.")


if __name__ == "__main__":
    main()
