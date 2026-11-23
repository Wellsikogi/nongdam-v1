"""월별 경매 Gold 처리를 기다린 뒤 AI 전달 CSV를 자동 생성한다."""

import argparse
import json
import subprocess
import time
from datetime import date, datetime
from pathlib import Path

DEFAULT_QUALITY_ROOT = Path("data/mvp/quality")


def parse_args():
    parser = argparse.ArgumentParser(
        description="경매 Gold 완료 대기 및 AI 전달 자동화"
    )
    parser.add_argument("--start-month", required=True)
    parser.add_argument("--end-month", required=True)
    parser.add_argument(
        "--ready-after",
        required=True,
        help="이 시각 이후 생성된 Gold 보고서만 인정(ISO 8601)",
    )
    parser.add_argument("--poll-interval", type=float, default=60.0)
    parser.add_argument("--timeout-hours", type=float, default=6.0)
    parser.add_argument(
        "--allow-incomplete",
        action="store_true",
        help="미완전 월·품목을 계약상 NaN 상태로 임시 전달한다.",
    )
    parser.add_argument(
        "--output",
        default="data/mvp/handoff/regional_shipment_monthly_2023_08_2026_07.csv",
    )
    parser.add_argument(
        "--report",
        default=(
            "data/mvp/handoff/regional_shipment_monthly_2023_08_2026_07_validation.json"
        ),
    )
    parser.add_argument(
        "--item-master",
        default="data/mvp/gold/item_master.csv",
    )
    parser.add_argument(
        "--region-master",
        default="data/mvp/gold/region_master.csv",
    )
    return parser.parse_args()


def parse_month(value):
    try:
        year_text, month_text = value.split("-", maxsplit=1)
        return date(int(year_text), int(month_text), 1)
    except (AttributeError, TypeError, ValueError) as error:
        raise ValueError(f"잘못된 월 형식입니다: {value!r}") from error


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


def report_path(month, quality_root=DEFAULT_QUALITY_ROOT):
    return quality_root / (
        f"regional_shipment_monthly_{month.year:04d}_{month.month:02d}_validation.json"
    )


def inspect_report(path, ready_after, allow_incomplete=False):
    if not path.exists():
        return "PENDING", "report_missing"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        processed_at = datetime.fromisoformat(payload["pipeline_processed_at"])
    except (KeyError, OSError, ValueError, json.JSONDecodeError) as error:
        return "FAILED", f"invalid_report:{error}"

    if processed_at < ready_after:
        return "PENDING", "stale_report"
    failed_checks = [
        key for key, value in payload.get("validation_errors", {}).items() if value
    ]
    if failed_checks:
        return "FAILED", f"validation_errors:{failed_checks}"

    incomplete_count = int(payload.get("incomplete_item_month_count") or 0)
    status = payload.get("status")
    if incomplete_count:
        if allow_incomplete and status == "PASS_WITH_WARNINGS":
            return (
                "READY_WITH_WARNINGS",
                f"incomplete_item_month_count:{incomplete_count}",
            )
        return "FAILED", f"incomplete_item_month_count:{incomplete_count}"
    if status != "PASS":
        return "FAILED", f"unexpected_status:{status}"
    return "READY", "pass"


def build_export_command(args):
    command = [
        "spark-submit",
        "--master",
        "local[2]",
        "--driver-memory",
        "3g",
        "--conf",
        "spark.sql.shuffle.partitions=8",
        "spark-jobs/export_regional_shipment_monthly_handoff.py",
        "--input",
        "data/mvp/gold/regional_shipment_monthly",
        "--start-month",
        args.start_month,
        "--end-month",
        args.end_month,
        "--output",
        args.output,
        "--report",
        args.report,
        "--item-master",
        args.item_master,
        "--region-master",
        args.region_master,
    ]
    if args.allow_incomplete:
        command.append("--allow-incomplete")
    return command


def main():
    args = parse_args()
    start_month = parse_month(args.start_month)
    end_month = parse_month(args.end_month)
    months = list(iter_months(start_month, end_month))
    ready_after = datetime.fromisoformat(args.ready_after)
    if ready_after.tzinfo is None:
        raise ValueError("ready-after에는 시간대가 포함되어야 합니다.")
    if args.poll_interval <= 0 or args.timeout_hours <= 0:
        raise ValueError("poll-interval과 timeout-hours는 0보다 커야 합니다.")

    started_at = time.monotonic()
    previous_ready_count = None
    while True:
        results = {
            month.strftime("%Y-%m"): inspect_report(
                report_path(month),
                ready_after,
                allow_incomplete=args.allow_incomplete,
            )
            for month in months
        }
        failures = {
            month: reason
            for month, (status, reason) in results.items()
            if status == "FAILED"
        }
        if failures:
            raise RuntimeError(f"AI 전달을 중단한 Gold 품질 오류: {failures}")

        ready_count = sum(status.startswith("READY") for status, _ in results.values())
        warning_months = [
            month
            for month, (status, _) in results.items()
            if status == "READY_WITH_WARNINGS"
        ]
        if ready_count != previous_ready_count:
            print(
                "Gold ready months:",
                f"{ready_count}/{len(months)}",
                "warning months:",
                warning_months,
                flush=True,
            )
            previous_ready_count = ready_count

        if ready_count == len(months):
            break
        if time.monotonic() - started_at >= args.timeout_hours * 3600:
            pending = [
                month for month, (status, _) in results.items() if status == "PENDING"
            ]
            raise TimeoutError(f"Gold 완료 대기시간 초과, pending={pending}")
        time.sleep(args.poll_interval)

    print("PASS: 전체 월 Gold 보고서가 최신이며 구조 검증을 통과했습니다.")
    subprocess.run(build_export_command(args), check=True)
    print("PASS: AI 전달용 전체 기간 CSV와 검증보고서를 생성했습니다.")


if __name__ == "__main__":
    main()
