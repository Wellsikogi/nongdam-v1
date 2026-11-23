"""팀 분산 경매 Bronze를 검증하고 기존 로컬 Bronze에 안전하게 병합한다."""

import argparse
import hashlib
import json
import shutil
from calendar import monthrange
from pathlib import Path

from mvp_pipeline.bundle_auction_bronze import validate_partition
from mvp_pipeline.common import configure_utf8_stdio, now_seoul_iso, write_json
from mvp_pipeline.reference_data import (
    DEFAULT_AUCTION_COLLECTION_SCOPE,
    DEFAULT_AUCTION_MARKET_MASTER,
    DEFAULT_OPERATIONAL_ITEM_SCOPE,
    load_auction_collection_scope,
    load_auction_market_master,
)

BRONZE_START_MONTH = "2023-08"
BRONZE_END_MONTH = "2026-07"
LEGACY_COLLECTION_CODES = {"APPLE", "CABBAGE", "ONION", "STRAWBERRY"}


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input-root",
        type=Path,
        action="append",
        required=True,
        help="압축 해제한 팀원의 auction_output 폴더. 여러 번 지정 가능",
    )
    parser.add_argument(
        "--destination-root",
        type=Path,
        default=Path("data/mvp/bronze/auction"),
        help="기존 경매 Bronze 루트",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("data/mvp/quality/auction_team_merge_validation.json"),
    )
    parser.add_argument(
        "--market-config", type=Path, default=DEFAULT_AUCTION_MARKET_MASTER
    )
    parser.add_argument(
        "--collection-config", type=Path, default=DEFAULT_AUCTION_COLLECTION_SCOPE
    )
    parser.add_argument(
        "--operational-item-config",
        type=Path,
        default=DEFAULT_OPERATIONAL_ITEM_SCOPE,
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="검증과 충돌 확인만 하고 파일은 복사하지 않음",
    )
    parser.add_argument(
        "--start-month",
        default=BRONZE_START_MONTH,
        help=f"병합 허용 시작 월(기본값: {BRONZE_START_MONTH})",
    )
    parser.add_argument(
        "--end-month",
        default=BRONZE_END_MONTH,
        help=f"병합 허용 종료 월(기본값: {BRONZE_END_MONTH})",
    )
    return parser.parse_args()


def sha256_file(path, chunk_size=1024 * 1024):
    digest = hashlib.sha256()
    with Path(path).open("rb") as file:
        while chunk := file.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def rows_sha256(rows):
    content = json.dumps(
        rows,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(content).hexdigest()


def load_json(path, label):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(f"{label} JSON을 읽을 수 없습니다: {path}") from error


def parse_partition_path(root, path):
    try:
        relative = path.relative_to(root)
    except ValueError as error:
        raise RuntimeError(f"입력 파일이 입력 루트 밖에 있습니다: {path}") from error
    parts = relative.parts
    if len(parts) != 4:
        raise RuntimeError(f"경매 팀 파일 경로 깊이가 잘못됐습니다: {relative}")
    year_part, month_part, market_part, item_file = parts
    if (
        not year_part.startswith("year=")
        or not month_part.startswith("month=")
        or not market_part.startswith("market=")
        or not item_file.startswith("item=")
        or path.suffix != ".json"
    ):
        raise RuntimeError(f"경매 팀 파일 경로 형식이 잘못됐습니다: {relative}")
    try:
        year = int(year_part.removeprefix("year="))
        month = int(month_part.removeprefix("month="))
    except ValueError as error:
        raise RuntimeError(f"연월 경로가 숫자가 아닙니다: {relative}") from error
    if not 1 <= month <= 12:
        raise RuntimeError(f"월 경로 범위가 잘못됐습니다: {relative}")
    market_code = market_part.removeprefix("market=")
    collection_code = path.stem.removeprefix("item=")
    return year, month, market_code, collection_code


def expected_month_range(year, month):
    end_day = monthrange(year, month)[1]
    return f"{year:04d}-{month:02d}-01", f"{year:04d}-{month:02d}-{end_day:02d}"


def validate_done_marker(path):
    marker_path = path.with_suffix(".done")
    marker = load_json(marker_path, "완료 표식") if marker_path.is_file() else None
    if marker is None:
        raise RuntimeError(f"경매 팀 파일 완료 표식이 없습니다: {marker_path}")
    if marker.get("file_size") != path.stat().st_size:
        raise RuntimeError(f"경매 팀 파일 크기가 완료 표식과 다릅니다: {path}")
    actual_sha256 = sha256_file(path)
    if marker.get("sha256") != actual_sha256:
        raise RuntimeError(f"경매 팀 파일 SHA-256이 다릅니다: {path}")
    return marker, actual_sha256


def validate_team_status(root):
    status_paths = sorted(root.glob("worker_*_status.json"))
    if len(status_paths) != 1:
        raise RuntimeError(
            "auction_output에는 담당 상태 보고서가 정확히 하나 있어야 합니다: "
            f"root={root}, count={len(status_paths)}"
        )
    status = load_json(status_paths[0], "담당 상태 보고서")
    if status.get("status") != "PASS":
        raise RuntimeError(
            f"완료되지 않은 담당 결과는 병합할 수 없습니다: {status_paths[0]}"
        )
    if status.get("completed_partitions") != status.get("expected_partitions"):
        raise RuntimeError(f"담당 완료 파티션 수가 다릅니다: {status_paths[0]}")
    return status_paths[0], status


def validate_team_partition(
    root,
    path,
    *,
    market_codes,
    collection_codes,
    start_month=BRONZE_START_MONTH,
    end_month=BRONZE_END_MONTH,
):
    year, month, market_code, collection_code = parse_partition_path(root, path)
    month_label = f"{year:04d}-{month:02d}"
    if not start_month <= month_label <= end_month:
        raise RuntimeError(f"계약 기간 밖의 경매 팀 파일입니다: {path}")
    if market_code not in market_codes:
        raise RuntimeError(f"운영 기준에 없는 시장코드입니다: {path}")
    if collection_code not in collection_codes:
        raise RuntimeError(f"운영 기준에 없는 수집분류입니다: {path}")
    if collection_code in LEGACY_COLLECTION_CODES:
        raise RuntimeError(f"이미 확보된 4개 분류가 팀 결과에 포함됐습니다: {path}")

    marker, file_sha256 = validate_done_marker(path)
    payload = load_json(path, "경매 팀 원본")
    row_count = validate_partition(payload, path, market_code, collection_code)
    metadata = payload["metadata"]
    expected_start, expected_end = expected_month_range(year, month)
    if metadata.get("request_start_date") != expected_start:
        raise RuntimeError(f"요청 시작일이 월 경로와 다릅니다: {path}")
    if metadata.get("request_end_date") != expected_end:
        raise RuntimeError(f"요청 종료일이 월 경로와 다릅니다: {path}")
    marker_checks = (
        marker.get("request_start_date") == expected_start,
        marker.get("request_end_date") == expected_end,
        marker.get("market_code") == market_code,
        marker.get("collection_code") == collection_code,
    )
    if not all(marker_checks):
        raise RuntimeError(f"완료 표식의 파티션 정보가 경로와 다릅니다: {path}")
    return {
        "key": (year, month, market_code, collection_code),
        "source": path,
        "file_sha256": file_sha256,
        "rows_sha256": rows_sha256(payload["rows"]),
        "row_count": row_count,
        "size_bytes": path.stat().st_size,
    }


def destination_path(root, key):
    year, month, market_code, collection_code = key
    return (
        Path(root)
        / f"year={year:04d}"
        / f"month={month:02d}"
        / f"market={market_code}"
        / f"item={collection_code}.json"
    )


def validate_existing_destination(path, source_record):
    year, month, market_code, collection_code = source_record["key"]
    payload = load_json(path, "기존 경매 Bronze")
    row_count = validate_partition(payload, path, market_code, collection_code)
    expected_start, expected_end = expected_month_range(year, month)
    metadata = payload["metadata"]
    if (
        metadata.get("request_start_date") != expected_start
        or metadata.get("request_end_date") != expected_end
    ):
        raise RuntimeError(f"기존 경매 Bronze의 요청 월이 경로와 다릅니다: {path}")
    return {
        "row_count": row_count,
        "rows_sha256": rows_sha256(payload["rows"]),
    }


def copy_atomic(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(".json.merge_tmp")
    shutil.copy2(source, temporary)
    temporary.replace(destination)
    marker_source = source.with_suffix(".done")
    marker_destination = destination.with_suffix(".done")
    marker_temporary = marker_destination.with_suffix(".done.merge_tmp")
    shutil.copy2(marker_source, marker_temporary)
    marker_temporary.replace(marker_destination)


def plan_merge(
    input_roots,
    destination_root,
    market_codes,
    collection_codes,
    *,
    start_month=BRONZE_START_MONTH,
    end_month=BRONZE_END_MONTH,
):
    if start_month > end_month:
        raise ValueError("start_month는 end_month보다 늦을 수 없습니다.")
    records = []
    worker_reports = []
    keys = {}
    for root in input_roots:
        root = Path(root).resolve()
        if not root.is_dir():
            raise RuntimeError(f"팀 경매 결과 폴더가 없습니다: {root}")
        status_path, status = validate_team_status(root)
        worker_reports.append(
            {
                "worker": status.get("worker"),
                "root": str(root),
                "status_report": str(status_path),
                "expected_partitions": status.get("expected_partitions"),
            }
        )
        for path in sorted(root.glob("year=*/month=*/market=*/item=*.json")):
            record = validate_team_partition(
                root,
                path,
                market_codes=market_codes,
                collection_codes=collection_codes,
                start_month=start_month,
                end_month=end_month,
            )
            key = record["key"]
            if key in keys:
                raise RuntimeError(
                    "서로 다른 팀 결과에 중복 파티션이 있습니다: "
                    f"key={key}, first={keys[key]}, second={path}"
                )
            keys[key] = path
            records.append(record)

    if sum(row["expected_partitions"] for row in worker_reports) != len(records):
        raise RuntimeError(
            "팀 상태 보고서의 완료 파티션 합과 실제 JSON 수가 다릅니다: "
            f"declared={sum(row['expected_partitions'] for row in worker_reports)}, "
            f"actual={len(records)}"
        )

    additions = []
    identical = []
    conflicts = []
    for record in records:
        target = destination_path(destination_root, record["key"])
        record["destination"] = target
        if not target.exists():
            additions.append(record)
            continue
        existing = validate_existing_destination(target, record)
        if (
            existing["row_count"] == record["row_count"]
            and existing["rows_sha256"] == record["rows_sha256"]
        ):
            identical.append(record)
        else:
            conflicts.append(
                {
                    **record,
                    "existing_row_count": existing["row_count"],
                    "existing_rows_sha256": existing["rows_sha256"],
                }
            )
    return worker_reports, additions, identical, conflicts


def report_record(record):
    year, month, market_code, collection_code = record["key"]
    return {
        "month": f"{year:04d}-{month:02d}",
        "market_code": market_code,
        "collection_code": collection_code,
        "source": str(record["source"]),
        "destination": str(record["destination"]),
        "row_count": record["row_count"],
        "size_bytes": record["size_bytes"],
        "file_sha256": record["file_sha256"],
        "rows_sha256": record["rows_sha256"],
    }


def merge_team_outputs(
    input_roots,
    destination_root,
    *,
    market_codes,
    collection_codes,
    dry_run=False,
    start_month=BRONZE_START_MONTH,
    end_month=BRONZE_END_MONTH,
):
    worker_reports, additions, identical, conflicts = plan_merge(
        input_roots,
        destination_root,
        market_codes,
        collection_codes,
        start_month=start_month,
        end_month=end_month,
    )
    if conflicts:
        return {
            "status": "FAIL_CONFLICT",
            "created_at": now_seoul_iso(),
            "dry_run": dry_run,
            "allowed_month_range": [start_month, end_month],
            "workers": worker_reports,
            "source_partition_count": len(additions) + len(identical) + len(conflicts),
            "new_partition_count": len(additions),
            "identical_existing_partition_count": len(identical),
            "conflict_partition_count": len(conflicts),
            "copied_partition_count": 0,
            "conflict_samples": [report_record(row) for row in conflicts[:20]],
        }
    if not dry_run:
        for record in additions:
            copy_atomic(record["source"], record["destination"])
    return {
        "status": "DRY_RUN_PASS" if dry_run else "PASS",
        "created_at": now_seoul_iso(),
        "dry_run": dry_run,
        "allowed_month_range": [start_month, end_month],
        "workers": worker_reports,
        "source_partition_count": len(additions) + len(identical),
        "new_partition_count": len(additions),
        "identical_existing_partition_count": len(identical),
        "conflict_partition_count": 0,
        "copied_partition_count": 0 if dry_run else len(additions),
        "total_source_rows": sum(row["row_count"] for row in additions + identical),
        "total_source_bytes": sum(row["size_bytes"] for row in additions + identical),
    }


def main():
    configure_utf8_stdio()
    args = parse_args()
    markets = load_auction_market_master(args.market_config)
    collections = load_auction_collection_scope(
        args.collection_config,
        item_scope_path=args.operational_item_config,
    )
    report = merge_team_outputs(
        args.input_root,
        args.destination_root,
        market_codes={row["market_code"] for row in markets},
        collection_codes={row["collection_code"] for row in collections},
        dry_run=args.dry_run,
        start_month=args.start_month,
        end_month=args.end_month,
    )
    write_json(args.report, report)
    print("team workers:", [row["worker"] for row in report["workers"]])
    print("source partitions:", report["source_partition_count"])
    print("new partitions:", report["new_partition_count"])
    print("identical existing:", report["identical_existing_partition_count"])
    print("conflicts:", report["conflict_partition_count"])
    print("copied partitions:", report["copied_partition_count"])
    print("report:", args.report.resolve())
    if report["status"] == "FAIL_CONFLICT":
        raise RuntimeError("기존 Bronze와 내용이 다른 팀 파티션이 있습니다.")
    print(f"PASS: 경매 팀 결과 병합 검증을 완료했습니다: {report['status']}")


if __name__ == "__main__":
    main()
