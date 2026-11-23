"""완료된 월별 경매 Bronze를 Silver·Enriched Silver·Gold로 순차 처리한다."""

import argparse
import json
import subprocess
import time
from datetime import date
from pathlib import Path

from mvp_pipeline.contracts import SHIPMENT_GOLD_VERSION
from mvp_pipeline.reference_data import read_csv_rows
from mvp_pipeline.validate_contract_preflight import (
    validate_auction_contract_assets,
)

DEFAULT_BRONZE_ROOT = Path("data/mvp/bronze/auction")
DEFAULT_SILVER_ROOT = Path("data/mvp/silver/auction_trades")
DEFAULT_ENRICHED_ROOT = Path("data/mvp/silver/auction_trades_enriched")
DEFAULT_GOLD_ROOT = Path("data/mvp/gold/regional_shipment_monthly")
DEFAULT_QUALITY_ROOT = Path("data/mvp/quality")
DEFAULT_ORIGIN_MAPPING = Path("data/mvp/reference/origin_region_mapping.csv")
DEFAULT_VARIETY_ELIGIBILITY = Path("data/mvp/reference/auction_variety_eligibility.csv")
DEFAULT_ITEM_MASTER = Path("data/mvp/gold/item_master.csv")
DEFAULT_REGION_MASTER = Path("data/mvp/gold/region_master.csv")
DEFAULT_EXPECTED_MARKET_COUNT = 33


def parse_args():
    parser = argparse.ArgumentParser(
        description="월별 경매 Bronze를 AI용 지역 출하량 Gold까지 처리"
    )
    parser.add_argument("--start-month", required=True, help="시작 월, YYYY-MM")
    parser.add_argument("--end-month", required=True, help="종료 월, YYYY-MM")
    parser.add_argument(
        "--poll-interval",
        type=float,
        default=60.0,
        help="Bronze 월 완료 확인 간격(초)",
    )
    parser.add_argument(
        "--timeout-hours",
        type=float,
        default=24.0,
        help="월별 Bronze 완료 최대 대기시간",
    )
    parser.add_argument(
        "--expected-partitions",
        type=int,
        default=None,
        help="월별 예상 시장×품목 JSON 수. 생략하면 시장 수×item-master 행 수",
    )
    parser.add_argument(
        "--expected-market-count",
        type=int,
        default=DEFAULT_EXPECTED_MARKET_COUNT,
        help="월별 수집 대상 시장 수",
    )
    parser.add_argument(
        "--item-master",
        type=Path,
        default=DEFAULT_ITEM_MASTER,
        help="처리할 활성 품목 기준 CSV",
    )
    parser.add_argument("--spark-master", default="local[4]")
    parser.add_argument("--driver-memory", default="4g")
    parser.add_argument("--shuffle-partitions", type=int, default=16)
    parser.add_argument("--force", action="store_true", help="성공한 단계도 재생성")
    return parser.parse_args()


def parse_month(value):
    """YYYY-MM을 해당 월 1일로 변환한다."""
    try:
        year_text, month_text = value.split("-", maxsplit=1)
        if len(year_text) != 4 or len(month_text) != 2:
            raise ValueError
        return date(int(year_text), int(month_text), 1)
    except (TypeError, ValueError) as error:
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


def partition_path(root, month):
    return root / f"year={month.year:04d}" / f"month={month.month:02d}"


def count_bronze_partitions(path):
    return sum(1 for _ in path.glob("market=*/item=*.json"))


def resolve_expected_partitions(item_master, expected_market_count, override=None):
    """활성 품목 수와 시장 수로 월별 Bronze 완성 기준을 계산한다."""
    if override is not None:
        if override <= 0:
            raise ValueError("expected-partitions는 0보다 커야 합니다.")
        return override
    if expected_market_count <= 0:
        raise ValueError("expected-market-count는 0보다 커야 합니다.")
    rows = read_csv_rows(item_master)
    item_codes = [row.get("item_code", "").strip() for row in rows]
    if not item_codes or any(not code for code in item_codes):
        raise RuntimeError("item-master에 유효한 품목코드가 없습니다.")
    if len(item_codes) != len(set(item_codes)):
        raise RuntimeError("item-master의 품목코드가 중복됐습니다.")
    return expected_market_count * len(item_codes)


def wait_for_complete_bronze(
    path,
    expected_partitions,
    poll_interval,
    timeout_seconds,
):
    """월별 JSON 파일이 모두 생길 때까지 기다리고 실제 파일 수를 반환한다."""
    started_at = time.monotonic()

    while True:
        actual_partitions = count_bronze_partitions(path)

        if actual_partitions == expected_partitions:
            return actual_partitions

        if actual_partitions > expected_partitions:
            raise RuntimeError(
                f"Bronze 파일이 예상보다 많습니다: "
                f"expected={expected_partitions}, actual={actual_partitions}, path={path}"
            )

        elapsed = time.monotonic() - started_at
        if elapsed >= timeout_seconds:
            raise TimeoutError(
                f"Bronze 월 완료 대기시간을 초과했습니다: "
                f"expected={expected_partitions}, actual={actual_partitions}, path={path}"
            )

        print(
            "WAIT Bronze:",
            path,
            f"{actual_partitions}/{expected_partitions}",
            flush=True,
        )
        time.sleep(poll_interval)


def spark_command(args, script, script_args):
    return [
        "spark-submit",
        "--master",
        args.spark_master,
        "--driver-memory",
        args.driver_memory,
        "--conf",
        f"spark.sql.shuffle.partitions={args.shuffle_partitions}",
        script,
        *script_args,
    ]


def run_stage(label, command):
    print()
    print("=" * 60)
    print("START:", label, flush=True)
    subprocess.run(command, check=True)
    print("PASS:", label, flush=True)


def output_complete(path):
    return (path / "_SUCCESS").exists()


def gold_output_complete(path, report_path):
    """성공 마커와 현재 Gold 계약 버전 보고서가 모두 있어야 완료다."""
    if not output_complete(path) or not report_path.exists():
        return False
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return report.get("shipment_gold_version") == SHIPMENT_GOLD_VERSION and not any(
        report.get("validation_errors", {}).values()
    )


def validate_reference_files(item_master):
    required_paths = [
        DEFAULT_ORIGIN_MAPPING,
        DEFAULT_VARIETY_ELIGIBILITY,
        item_master,
        DEFAULT_REGION_MASTER,
    ]
    missing_paths = [str(path) for path in required_paths if not path.exists()]
    if missing_paths:
        raise RuntimeError(f"필수 기준 파일이 없습니다: {missing_paths}")

    report = validate_auction_contract_assets(
        item_master=item_master,
        region_master=DEFAULT_REGION_MASTER,
        variety_eligibility=DEFAULT_VARIETY_ELIGIBILITY,
        origin_mapping=DEFAULT_ORIGIN_MAPPING,
    )
    if report["errors"]:
        raise RuntimeError(
            f"계약 사전검사에 실패해 대용량 경매 처리를 중단합니다: {report['errors']}"
        )
    for warning in report["warnings"]:
        print(
            "CONTRACT WARNING:",
            warning["dataset"],
            "-",
            warning["message"],
            flush=True,
        )
    print("PASS: 경매 대용량 처리 전 계약 기준파일을 확인했습니다.")


def process_month(month, args):
    month_label = month.strftime("%Y-%m")
    bronze_path = partition_path(DEFAULT_BRONZE_ROOT, month)
    silver_path = partition_path(DEFAULT_SILVER_ROOT, month)
    enriched_path = partition_path(DEFAULT_ENRICHED_ROOT, month)
    gold_path = partition_path(DEFAULT_GOLD_ROOT, month)
    enriched_report_path = DEFAULT_QUALITY_ROOT / (
        f"auction_enriched_silver_{month.year:04d}_{month.month:02d}_validation.json"
    )
    gold_report_path = DEFAULT_QUALITY_ROOT / (
        f"regional_shipment_monthly_{month.year:04d}_{month.month:02d}_validation.json"
    )

    actual_partitions = wait_for_complete_bronze(
        path=bronze_path,
        expected_partitions=args.expected_partitions,
        poll_interval=args.poll_interval,
        timeout_seconds=args.timeout_hours * 3600,
    )
    print(f"READY Bronze {month_label}: {args.expected_partitions} partitions")

    if args.force or not output_complete(silver_path):
        run_stage(
            f"{month_label} Silver",
            spark_command(
                args,
                "spark-jobs/build_auction_silver.py",
                [
                    "--input",
                    str(bronze_path),
                    "--output",
                    str(silver_path),
                    "--mode",
                    "overwrite",
                ],
            ),
        )
    else:
        print(f"SKIP {month_label} Silver: _SUCCESS exists")

    if args.force or not output_complete(enriched_path):
        run_stage(
            f"{month_label} Enriched Silver",
            spark_command(
                args,
                "spark-jobs/build_auction_enriched_silver.py",
                [
                    "--input",
                    str(silver_path),
                    "--origin-mapping",
                    str(DEFAULT_ORIGIN_MAPPING),
                    "--variety-eligibility",
                    str(DEFAULT_VARIETY_ELIGIBILITY),
                    "--output",
                    str(enriched_path),
                    "--mode",
                    "overwrite",
                ],
            ),
        )
    else:
        print(f"SKIP {month_label} Enriched Silver: _SUCCESS exists")

    if args.force or not enriched_report_path.exists():
        run_stage(
            f"{month_label} Enriched validation",
            spark_command(
                args,
                "spark-jobs/validate_auction_enriched_silver.py",
                [
                    "--input",
                    str(enriched_path),
                    "--report",
                    str(enriched_report_path),
                ],
            ),
        )
    else:
        print(f"SKIP {month_label} validation: report exists")

    if args.force or not gold_output_complete(gold_path, gold_report_path):
        run_stage(
            f"{month_label} Gold",
            spark_command(
                args,
                "spark-jobs/build_regional_shipment_monthly_gold.py",
                [
                    "--input",
                    str(enriched_path),
                    "--item-master",
                    str(args.item_master),
                    "--region-master",
                    str(DEFAULT_REGION_MASTER),
                    "--output",
                    str(gold_path),
                    "--report",
                    str(gold_report_path),
                    "--source-partitions-complete",
                    "--source-partition-count",
                    str(actual_partitions),
                    "--expected-source-partitions",
                    str(args.expected_partitions),
                    "--mode",
                    "overwrite",
                ],
            ),
        )
    else:
        print(f"SKIP {month_label} Gold: _SUCCESS exists")

    print(f"PASS month pipeline: {month_label}", flush=True)


def main():
    args = parse_args()
    start_month = parse_month(args.start_month)
    end_month = parse_month(args.end_month)

    if args.poll_interval <= 0:
        raise ValueError("poll-interval은 0보다 커야 합니다.")
    if args.timeout_hours <= 0:
        raise ValueError("timeout-hours는 0보다 커야 합니다.")
    args.expected_partitions = resolve_expected_partitions(
        item_master=args.item_master,
        expected_market_count=args.expected_market_count,
        override=args.expected_partitions,
    )

    validate_reference_files(args.item_master)
    months = list(iter_months(start_month, end_month))

    print("경매 월별 후속 처리")
    print("month range:", args.start_month, "~", args.end_month)
    print("month count:", len(months))
    print("expected Bronze partitions per month:", args.expected_partitions)

    for index, month in enumerate(months, start=1):
        print()
        print(f"MONTH [{index}/{len(months)}]: {month:%Y-%m}", flush=True)
        process_month(month, args)

    print()
    print("PASS: 모든 월의 Silver·Enriched Silver·Gold 처리를 완료했습니다.")


if __name__ == "__main__":
    main()
