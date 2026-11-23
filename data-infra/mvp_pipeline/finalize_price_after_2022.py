"""2022 경매 전처리 완료 후 2023~2025 가중치와 가격 Gold를 자동 재생성한다."""

import argparse
import json
import shutil
import subprocess
import time
from pathlib import Path

from mvp_pipeline.common import configure_utf8_stdio, now_seoul_iso, write_json

DEFAULT_ENRICHED_ROOT = Path("data/mvp/silver/auction_trades_enriched")
DEFAULT_QUALITY_ROOT = Path("data/mvp/quality")
DEFAULT_RETAIL_WEIGHT_DIR = Path("data/mvp/reference/production/retail")
DEFAULT_WHOLESALE_WEIGHT_DIR = Path("data/mvp/reference/production/wholesale")
DEFAULT_PRICE_OUTPUT = Path("data/mvp/handoff/price_daily_2023_08_2026_07.csv")
DEFAULT_PRICE_REPORT = Path(
    "data/mvp/quality/price_daily_gold_2023_08_2026_07_validation.json"
)
DEFAULT_COMPARISON_REPORT = Path(
    "data/mvp/quality/price_gold_2022_weight_recovery_comparison.json"
)


def parse_args():
    parser = argparse.ArgumentParser(
        description="2022 Enriched Silver 완료 대기 후 가격 Gold 자동 복구"
    )
    parser.add_argument("--poll-interval", type=float, default=30.0)
    parser.add_argument("--timeout-hours", type=float, default=12.0)
    parser.add_argument("--spark-master", default="local[4]")
    parser.add_argument("--driver-memory", default="4g")
    parser.add_argument("--shuffle-partitions", type=int, default=16)
    parser.add_argument("--enriched-root", type=Path, default=DEFAULT_ENRICHED_ROOT)
    parser.add_argument("--quality-root", type=Path, default=DEFAULT_QUALITY_ROOT)
    parser.add_argument(
        "--retail-weight-dir", type=Path, default=DEFAULT_RETAIL_WEIGHT_DIR
    )
    parser.add_argument(
        "--wholesale-weight-dir", type=Path, default=DEFAULT_WHOLESALE_WEIGHT_DIR
    )
    parser.add_argument("--price-output", type=Path, default=DEFAULT_PRICE_OUTPUT)
    parser.add_argument("--price-report", type=Path, default=DEFAULT_PRICE_REPORT)
    parser.add_argument(
        "--comparison-report", type=Path, default=DEFAULT_COMPARISON_REPORT
    )
    return parser.parse_args()


def enriched_month_ready(enriched_root, quality_root, year, month):
    output = enriched_root / f"year={year:04d}" / f"month={month:02d}"
    report_path = quality_root / (
        f"auction_enriched_silver_{year:04d}_{month:02d}_validation.json"
    )
    if not (output / "_SUCCESS").exists() or not report_path.exists():
        return False, "output_or_report_missing"
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        return False, f"invalid_report:{error}"
    failed = [
        key for key, value in report.get("validation_errors", {}).items() if value
    ]
    if failed:
        raise RuntimeError(
            f"{year:04d}-{month:02d} Enriched Silver 품질 실패: {failed}"
        )
    return True, "pass"


def wait_for_2022_enriched(args):
    started_at = time.monotonic()
    previous_ready = None
    while True:
        states = {
            month: enriched_month_ready(
                args.enriched_root, args.quality_root, 2022, month
            )
            for month in range(1, 13)
        }
        ready = sum(state[0] for state in states.values())
        if ready != previous_ready:
            print(f"2022 Enriched Silver ready: {ready}/12", flush=True)
            previous_ready = ready
        if ready == 12:
            return
        if time.monotonic() - started_at >= args.timeout_hours * 3600:
            pending = [month for month, state in states.items() if not state[0]]
            raise TimeoutError(f"2022 Enriched Silver 대기시간 초과: {pending}")
        time.sleep(args.poll_interval)


def spark_command(args, script, script_args, *, cores=None, memory=None, shuffle=None):
    return [
        "spark-submit",
        "--master",
        cores or args.spark_master,
        "--driver-memory",
        memory or args.driver_memory,
        "--conf",
        f"spark.sql.shuffle.partitions={shuffle or args.shuffle_partitions}",
        script,
        *script_args,
    ]


def build_weight_command(args, target_year, reference_start, reference_end):
    retail_output = (
        args.retail_weight_dir / f"price_weights_target_year={target_year}.csv"
    )
    wholesale_output = (
        args.wholesale_weight_dir / f"price_weights_target_year={target_year}.csv"
    )
    report = args.quality_root / f"price_monthly_weights_target_year_{target_year}.json"
    return spark_command(
        args,
        "spark-jobs/build_price_monthly_weights.py",
        [
            "--input",
            str(args.enriched_root),
            "--reference-start",
            reference_start,
            "--reference-end",
            reference_end,
            "--target-year",
            str(target_year),
            "--retail-output",
            str(retail_output),
            "--wholesale-output",
            str(wholesale_output),
            "--report",
            str(report),
        ],
    )


def build_gold_command(args):
    return spark_command(
        args,
        "spark-jobs/build_price_daily_gold.py",
        [
            "--input",
            "data/mvp/silver/prices",
            "--retail-weights",
            str(args.retail_weight_dir),
            "--wholesale-weights",
            str(args.wholesale_weight_dir),
            "--start-date",
            "2023-08-01",
            "--end-date",
            "2026-07-31",
            "--weights-required-from",
            "2023-08-01",
            "--weight-mode",
            "PRIOR_YEARS_PRODUCTION",
            "--seasonal-item-codes",
            "STRAWBERRY",
            "--output",
            str(args.price_output),
            "--report",
            str(args.price_report),
        ],
        cores="local[2]",
        memory="3g",
        shuffle=8,
    )


def backup_artifact(path):
    if not path.exists():
        return None
    backup = path.with_name(f"{path.stem}_before_2022_weights{path.suffix}")
    if backup.exists():
        return backup
    backup.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, backup)
    return backup


def load_report(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(f"가격 Gold 보고서를 읽을 수 없습니다: {path}") from error


def nested_value(payload, *keys, default=None):
    value = payload
    for key in keys:
        if not isinstance(value, dict):
            return default
        value = value.get(key)
    return default if value is None else value


def compare_reports(before, after):
    metrics = {}
    paths = {
        "no_prior_weight_history_rows": ("no_prior_weight_history_row_count",),
        "retail_cold_start_rows": ("cold_start_fallback_row_counts", "retail"),
        "wholesale_cold_start_rows": (
            "cold_start_fallback_row_counts",
            "wholesale",
        ),
        "retail_missing_rows": ("missing_value_counts", "retail_price_mean"),
        "wholesale_missing_rows": ("missing_value_counts", "wholesale_price_mean"),
    }
    for name, path in paths.items():
        before_value = nested_value(before, *path, default=0)
        after_value = nested_value(after, *path, default=0)
        metrics[name] = {
            "before": before_value,
            "after": after_value,
            "change": after_value - before_value,
        }
    return metrics


def validate_final_report(report):
    failures = []
    if report.get("status") != "PASS":
        failures.append(f"status={report.get('status')}")
    if report.get("price_gold_version") != "mvp_price_daily_v5":
        failures.append(f"price_gold_version={report.get('price_gold_version')}")
    if report.get("price_weight_mode") != "PRIOR_YEARS_PRODUCTION":
        failures.append(f"price_weight_mode={report.get('price_weight_mode')}")
    failed_checks = [
        key for key, value in report.get("validation_errors", {}).items() if value
    ]
    if failed_checks:
        failures.append(f"validation_errors={failed_checks}")
    if failures:
        raise RuntimeError(f"최종 가격 Gold 계약검증 실패: {failures}")


def main():
    configure_utf8_stdio()
    args = parse_args()
    if args.poll_interval <= 0 or args.timeout_hours <= 0:
        raise ValueError("poll-interval과 timeout-hours는 0보다 커야 합니다.")

    baseline_report_path = backup_artifact(args.price_report)
    baseline_output_path = backup_artifact(args.price_output)
    baseline = load_report(baseline_report_path) if baseline_report_path else {}

    wait_for_2022_enriched(args)
    print("PASS: 2022년 12개월 Enriched Silver가 준비됐습니다.")

    subprocess.run(
        build_weight_command(args, 2023, "2022-01-01", "2022-12-31"),
        check=True,
    )
    print("PASS: 2022년 물량으로 2023년 가격 가중치를 생성했습니다.")

    subprocess.run(
        build_weight_command(args, 2024, "2022-01-01", "2023-12-31"),
        check=True,
    )
    print("PASS: 2022~2023년 물량으로 2024년 가격 가중치를 재생성했습니다.")

    subprocess.run(
        build_weight_command(args, 2025, "2022-01-01", "2024-12-31"),
        check=True,
    )
    print("PASS: 2022~2024년 물량으로 2025년 가격 가중치를 재생성했습니다.")

    subprocess.run(build_gold_command(args), check=True)
    final_report = load_report(args.price_report)
    validate_final_report(final_report)
    comparison = {
        "status": "PASS",
        "generated_at": now_seoul_iso(),
        "baseline_report": str(baseline_report_path or ""),
        "baseline_output": str(baseline_output_path or ""),
        "final_report": str(args.price_report),
        "final_output": str(args.price_output),
        "contract_checks": {
            "price_gold_status": final_report.get("status"),
            "price_gold_version": final_report.get("price_gold_version"),
            "price_weight_mode": final_report.get("price_weight_mode"),
            "validation_errors": final_report.get("validation_errors", {}),
        },
        "recovery_metrics": compare_reports(baseline, final_report),
    }
    write_json(args.comparison_report, comparison)
    print("=" * 60)
    print("2022 물량 가중치 적용 전후 가격 Gold 비교")
    for name, values in comparison["recovery_metrics"].items():
        print(name, values)
    print("comparison report:", args.comparison_report)
    print("PASS: 가격·경매 계약 반영과 2023~2025년 가중치 복구를 완료했습니다.")


if __name__ == "__main__":
    main()
