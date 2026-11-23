"""완성된 경매 월만 시장 단위로 묶어 HDFS Bronze에 안전하게 발행한다.

수집 중인 월은 건드리지 않는다. 기준 CSV의 모든 활성 시장 × 수집분류
파티션이 존재할 때만 번들링하고, HDFS 업로드 manifest가 마지막에 기록된
월만 발행 완료로 판단한다.
"""

import argparse
import time
from datetime import date
from pathlib import Path, PurePosixPath

from mvp_pipeline.bundle_auction_bronze import (
    audit_auction_bronze_partitions,
    partition_index,
)
from mvp_pipeline.common import configure_utf8_stdio, now_seoul_iso, write_json
from mvp_pipeline.hdfs_storage import (
    WebHdfsClient,
    hdfs_settings_from_env,
    publish_path,
)
from mvp_pipeline.reference_data import (
    DEFAULT_AUCTION_COLLECTION_SCOPE,
    DEFAULT_AUCTION_MARKET_MASTER,
    DEFAULT_OPERATIONAL_ITEM_SCOPE,
    load_auction_collection_scope,
    load_auction_market_master,
)


def parse_month(value):
    try:
        parsed = date.fromisoformat(f"{value}-01")
    except ValueError as error:
        raise argparse.ArgumentTypeError("월은 YYYY-MM 형식이어야 합니다.") from error
    return parsed.year, parsed.month


def iter_months(start, end):
    if start > end:
        raise ValueError("시작 월은 종료 월보다 늦을 수 없습니다.")
    year, month = start
    while (year, month) <= end:
        yield year, month
        if month == 12:
            year, month = year + 1, 1
        else:
            month += 1


def expected_partition_keys(market_codes, collection_codes):
    return {
        (market_code, collection_code)
        for market_code in market_codes
        for collection_code in collection_codes
    }


def inspect_month(source, *, expected_keys):
    source = Path(source)
    actual = partition_index(source) if source.is_dir() else {}
    actual_keys = set(actual)
    missing = sorted(expected_keys - actual_keys)
    unexpected = sorted(actual_keys - expected_keys)
    return {
        "source": str(source),
        "expected_partition_count": len(expected_keys),
        "actual_partition_count": len(actual_keys),
        "missing_partition_count": len(missing),
        "unexpected_partition_count": len(unexpected),
        "missing_partition_samples": [list(key) for key in missing[:10]],
        "unexpected_partition_samples": [list(key) for key in unexpected[:10]],
        "is_complete": not missing and not unexpected,
    }


def publish_ready_months(
    input_root,
    bundle_root,
    quality_root,
    *,
    start_month,
    end_month,
    market_codes,
    collection_codes,
    client,
    hdfs_root,
    scan_only=False,
    republish=False,
    verify_upload=False,
    cleanup_bundles=False,
):
    input_root = Path(input_root)
    bundle_root = Path(bundle_root)
    quality_root = Path(quality_root)
    expected_keys = expected_partition_keys(market_codes, collection_codes)
    month_results = []

    for year, month in iter_months(start_month, end_month):
        month_label = f"{year:04d}-{month:02d}"
        source = input_root / f"year={year:04d}" / f"month={month:02d}"
        completeness = inspect_month(source, expected_keys=expected_keys)
        result = {"month": month_label, **completeness}

        if not completeness["is_complete"]:
            result["status"] = "PENDING"
            month_results.append(result)
            continue

        destination = PurePosixPath(hdfs_root).joinpath(
            "bronze",
            "auction",
            f"year={year:04d}",
            f"month={month:02d}",
            "backfill",
            "format=collection_v1",
        )
        result["hdfs_destination"] = str(destination)
        if scan_only:
            result["status"] = "READY"
            month_results.append(result)
            continue

        manifest_path = destination / "_upload_manifest.json"
        if not republish and client.exists(str(manifest_path)):
            result["status"] = "ALREADY_PUBLISHED"
            month_results.append(result)
            continue

        bundle_report_path = (
            quality_root
            / f"year={year:04d}"
            / f"month={month:02d}"
            / "partition_report.json"
        )
        bundle_report = audit_auction_bronze_partitions(
            source,
            expected_market_codes=market_codes,
            expected_collection_codes=collection_codes,
        )
        bundle_report.update(
            {
                "month": month_label,
                "hdfs_destination": str(destination),
                "published_at": now_seoul_iso(),
            }
        )
        write_json(bundle_report_path, bundle_report)

        quality_destination = PurePosixPath(hdfs_root).joinpath(
            "quality",
            "bronze",
            "auction_backfill",
            f"year={year:04d}",
            f"month={month:02d}",
        )
        publish_path(
            bundle_report_path,
            str(quality_destination),
            client=client,
            hdfs_root=hdfs_root,
            verify_upload=verify_upload,
        )
        # Bronze manifest를 전체 월 발행의 최종 완료 신호로 남기기 위해
        # 품질 보고서를 먼저 올리고 Bronze 데이터/manifest를 마지막에 발행한다.
        upload_manifest = publish_path(
            source,
            str(destination),
            client=client,
            hdfs_root=hdfs_root,
            verify_upload=verify_upload,
        )
        result.update(
            {
                "status": "PUBLISHED",
                "source_row_count": bundle_report["row_count"],
                "source_file_count": bundle_report["source_file_count"],
                "uploaded_file_count": upload_manifest["file_count"],
                "uploaded_bytes": upload_manifest["total_bytes"],
                "bundle_report": str(bundle_report_path),
                "published_layout": bundle_report["layout"],
                "bundle_cleaned_up": False,
            }
        )
        month_results.append(result)

    return {
        "schema_version": "auction_backfill_publish_status_v1",
        "created_at": now_seoul_iso(),
        "start_month": f"{start_month[0]:04d}-{start_month[1]:02d}",
        "end_month": f"{end_month[0]:04d}-{end_month[1]:02d}",
        "market_count": len(market_codes),
        "collection_count": len(collection_codes),
        "expected_partition_count_per_month": len(expected_keys),
        "status_counts": {
            status: sum(row["status"] == status for row in month_results)
            for status in ("PENDING", "READY", "PUBLISHED", "ALREADY_PUBLISHED")
        },
        "months": month_results,
    }


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-root", type=Path, required=True)
    parser.add_argument("--bundle-root", type=Path, required=True)
    parser.add_argument("--quality-root", type=Path, required=True)
    parser.add_argument("--status-report", type=Path, required=True)
    parser.add_argument("--start-month", type=parse_month, required=True)
    parser.add_argument("--end-month", type=parse_month, required=True)
    parser.add_argument(
        "--market-config",
        type=Path,
        default=DEFAULT_AUCTION_MARKET_MASTER,
    )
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
    parser.add_argument("--scan-only", action="store_true")
    parser.add_argument("--republish", action="store_true")
    parser.add_argument("--verify-upload", action="store_true")
    parser.add_argument("--cleanup-bundles", action="store_true")
    parser.add_argument(
        "--watch-interval-seconds",
        type=int,
        default=0,
        help="0이면 한 번만 검사, 양수이면 모든 월 완료까지 해당 주기로 재검사",
    )
    return parser.parse_args()


def main():
    configure_utf8_stdio()
    args = parse_args()
    markets = load_auction_market_master(args.market_config)
    collections = load_auction_collection_scope(
        args.collection_config,
        item_scope_path=args.operational_item_config,
    )
    settings = hdfs_settings_from_env()
    client = None
    if not args.scan_only:
        client = WebHdfsClient(settings["base_url"], user=settings["user"])
    if args.watch_interval_seconds < 0:
        raise ValueError("재검사 주기는 0 이상이어야 합니다.")

    while True:
        report = publish_ready_months(
            args.input_root,
            args.bundle_root,
            args.quality_root,
            start_month=args.start_month,
            end_month=args.end_month,
            market_codes=[row["market_code"] for row in markets],
            collection_codes=[row["collection_code"] for row in collections],
            client=client,
            hdfs_root=settings["hdfs_root"],
            scan_only=args.scan_only,
            republish=args.republish,
            verify_upload=args.verify_upload,
            cleanup_bundles=args.cleanup_bundles,
        )
        write_json(args.status_report, report)
        print("months:", len(report["months"]))
        print("status counts:", report["status_counts"])
        print("report:", args.status_report.resolve())
        pending_count = report["status_counts"]["PENDING"]
        if not pending_count:
            print("PASS: 대상 월의 HDFS 발행 상태를 확인했습니다.")
            break
        print("WAIT: 아직 완성되지 않은 월은 HDFS에 발행하지 않았습니다.")
        if not args.watch_interval_seconds:
            break
        print(f"next scan: {args.watch_interval_seconds} seconds later")
        time.sleep(args.watch_interval_seconds)


if __name__ == "__main__":
    main()
