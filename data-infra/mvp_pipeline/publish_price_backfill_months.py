"""완료된 월별 가격 Bronze를 검증한 뒤 HDFS에 안전하게 발행한다."""

import argparse
import calendar
import json
import time
from datetime import date
from pathlib import Path, PurePosixPath

from mvp_pipeline.common import clean, configure_utf8_stdio, now_seoul_iso, write_json
from mvp_pipeline.hdfs_storage import (
    WebHdfsClient,
    hdfs_settings_from_env,
    publish_path,
)


def parse_month(value):
    try:
        parsed = date.fromisoformat(f"{value}-01")
    except (TypeError, ValueError) as error:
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


def expected_date_range(year, month):
    end_day = calendar.monthrange(year, month)[1]
    return f"{year:04d}{month:02d}01", f"{year:04d}{month:02d}{end_day:02d}"


def validate_month_document(document, year, month):
    if not isinstance(document, dict):
        raise RuntimeError("가격 Bronze 최상위 값은 JSON 객체여야 합니다.")
    metadata = document.get("metadata") or {}
    expected_start, expected_end = expected_date_range(year, month)
    if metadata.get("start_date") != expected_start:
        raise RuntimeError("가격 Bronze 시작일이 월 파티션과 다릅니다.")
    if metadata.get("end_date") != expected_end:
        raise RuntimeError("가격 Bronze 종료일이 월 파티션과 다릅니다.")

    metrics = {}
    for source in ("retail", "wholesale"):
        field = f"{source}_rows"
        rows = document.get(field)
        if not isinstance(rows, list):
            raise RuntimeError(f"가격 Bronze {field}가 배열이 아닙니다.")
        declared_count = metadata.get(f"{source}_count")
        if declared_count != len(rows):
            raise RuntimeError(
                f"가격 Bronze {source} 건수가 metadata와 다릅니다: "
                f"declared={declared_count}, actual={len(rows)}"
            )
        invalid_dates = [
            clean(row.get("exmn_ymd"))
            for row in rows
            if not expected_start <= clean(row.get("exmn_ymd")) <= expected_end
        ]
        if invalid_dates:
            raise RuntimeError(
                f"가격 Bronze {source}에 요청 월 밖의 조사일이 있습니다: "
                f"{invalid_dates[:5]}"
            )
        metrics[f"{source}_row_count"] = len(rows)
    metrics["total_row_count"] = (
        metrics["retail_row_count"] + metrics["wholesale_row_count"]
    )
    return metrics


def inspect_month(path, year, month):
    path = Path(path)
    if not path.is_file():
        return {"status": "PENDING", "source": str(path)}
    try:
        document = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(f"가격 Bronze JSON을 읽을 수 없습니다: {path}") from error
    metrics = validate_month_document(document, year, month)
    return {
        "status": "READY",
        "source": str(path),
        "source_bytes": path.stat().st_size,
        **metrics,
    }


def publish_ready_months(
    input_root,
    quality_root,
    *,
    start_month,
    end_month,
    client,
    hdfs_root,
    scan_only=False,
    republish=False,
    verify_upload=False,
):
    input_root = Path(input_root)
    quality_root = Path(quality_root)
    month_results = []
    for year, month in iter_months(start_month, end_month):
        label = f"{year:04d}-{month:02d}"
        source = input_root / f"year={year:04d}" / f"month={month:02d}" / "prices.json"
        destination = PurePosixPath(hdfs_root).joinpath(
            "bronze",
            "prices",
            f"year={year:04d}",
            f"month={month:02d}",
            "backfill",
        )
        manifest_path = destination / "_upload_manifest.json"
        if not scan_only and not republish and client.exists(str(manifest_path)):
            month_results.append(
                {
                    "month": label,
                    "source": str(source),
                    "hdfs_destination": str(destination),
                    "status": "ALREADY_PUBLISHED",
                }
            )
            continue

        result = {"month": label, **inspect_month(source, year, month)}
        result["hdfs_destination"] = str(destination)
        if result["status"] != "READY" or scan_only:
            month_results.append(result)
            continue

        quality_report = {
            "status": "PASS",
            "schema_version": "price_backfill_bronze_validation_v1",
            "month": label,
            "source": result["source"],
            "source_bytes": result["source_bytes"],
            "retail_row_count": result["retail_row_count"],
            "wholesale_row_count": result["wholesale_row_count"],
            "total_row_count": result["total_row_count"],
            "hdfs_destination": str(destination),
            "validated_at": now_seoul_iso(),
        }
        report_path = (
            quality_root / f"year={year:04d}" / f"month={month:02d}" / "validation.json"
        )
        write_json(report_path, quality_report)
        publish_path(
            report_path,
            str(
                PurePosixPath(hdfs_root).joinpath(
                    "quality",
                    "bronze",
                    "price_backfill",
                    f"year={year:04d}",
                    f"month={month:02d}",
                )
            ),
            client=client,
            hdfs_root=hdfs_root,
            verify_upload=verify_upload,
        )
        upload = publish_path(
            source,
            str(destination),
            client=client,
            hdfs_root=hdfs_root,
            verify_upload=verify_upload,
        )
        result.update(
            {
                "status": "PUBLISHED",
                "uploaded_file_count": upload["file_count"],
                "uploaded_bytes": upload["total_bytes"],
                "quality_report": str(report_path),
            }
        )
        month_results.append(result)

    statuses = ("PENDING", "READY", "PUBLISHED", "ALREADY_PUBLISHED")
    return {
        "schema_version": "price_backfill_publish_status_v1",
        "created_at": now_seoul_iso(),
        "start_month": f"{start_month[0]:04d}-{start_month[1]:02d}",
        "end_month": f"{end_month[0]:04d}-{end_month[1]:02d}",
        "status_counts": {
            status: sum(row["status"] == status for row in month_results)
            for status in statuses
        },
        "months": month_results,
    }


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-root", type=Path, required=True)
    parser.add_argument("--quality-root", type=Path, required=True)
    parser.add_argument("--status-report", type=Path, required=True)
    parser.add_argument("--start-month", type=parse_month, required=True)
    parser.add_argument("--end-month", type=parse_month, required=True)
    parser.add_argument("--scan-only", action="store_true")
    parser.add_argument("--republish", action="store_true")
    parser.add_argument("--verify-upload", action="store_true")
    parser.add_argument("--watch-interval-seconds", type=int, default=0)
    return parser.parse_args()


def main():
    configure_utf8_stdio()
    args = parse_args()
    if args.watch_interval_seconds < 0:
        raise ValueError("재검사 주기는 0 이상이어야 합니다.")
    settings = hdfs_settings_from_env()
    client = None
    if not args.scan_only:
        client = WebHdfsClient(settings["base_url"], user=settings["user"])

    while True:
        report = publish_ready_months(
            args.input_root,
            args.quality_root,
            start_month=args.start_month,
            end_month=args.end_month,
            client=client,
            hdfs_root=settings["hdfs_root"],
            scan_only=args.scan_only,
            republish=args.republish,
            verify_upload=args.verify_upload,
        )
        write_json(args.status_report, report)
        print("price months:", len(report["months"]))
        print("status counts:", report["status_counts"])
        print("report:", args.status_report.resolve())
        if not report["status_counts"]["PENDING"]:
            print("PASS: 모든 가격 백필 월의 HDFS 발행 상태를 확인했습니다.")
            break
        if not args.watch_interval_seconds:
            print("WAIT: 아직 수집되지 않은 가격 백필 월이 있습니다.")
            break
        time.sleep(args.watch_interval_seconds)


if __name__ == "__main__":
    main()
