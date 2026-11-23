"""완료된 가격·경매 Silver로 누수 없는 가격 Gold를 생성한다."""

import csv
import json
import os
import shutil
import subprocess
from datetime import date, datetime, timezone
from pathlib import Path, PurePosixPath

import pendulum
from airflow.sdk import Param, dag, get_current_context, task

AIRFLOW_ROOT = Path("/opt/airflow")
SPARK_JOB_ROOT = AIRFLOW_ROOT / "spark-jobs"
RUNTIME_ROOT = AIRFLOW_ROOT / "data" / "runtime"
ITEM_MASTER = AIRFLOW_ROOT / "config" / "operational_item_scope.csv"
PRICE_REFERENCE_ROOT = AIRFLOW_ROOT / "reference" / "operational_price"
SEOUL_TIMEZONE = "Asia/Seoul"


def parse_iso_date(value):
    try:
        return date.fromisoformat(str(value).strip())
    except ValueError as error:
        raise ValueError(f"날짜는 YYYY-MM-DD 형식이어야 합니다: {value!r}") from error


def iter_month_labels(start, end):
    current = date(start.year, start.month, 1)
    last = date(end.year, end.month, 1)
    while current <= last:
        yield current.strftime("%Y-%m")
        if current.month == 12:
            current = date(current.year + 1, 1, 1)
        else:
            current = date(current.year, current.month + 1, 1)


def reference_window(target_year, earliest_reference_year=2022, lookback_years=3):
    """대상 연도 이전에 완료된 최대 3개년만 가격 가중치에 사용한다."""
    start_year = max(int(earliest_reference_year), int(target_year) - lookback_years)
    end_year = int(target_year) - 1
    if start_year > end_year:
        raise ValueError(f"{target_year}년 가격에 사용할 과거 경매 연도가 없습니다.")
    return date(start_year, 1, 1), date(end_year, 12, 31)


def required_reference_months(start, end, earliest_reference_year=2022):
    months = set()
    for target_year in range(start.year, end.year + 1):
        reference_start, reference_end = reference_window(
            target_year, earliest_reference_year
        )
        months.update(iter_month_labels(reference_start, reference_end))
    return sorted(months)


def missing_same_month_reference_slots(
    target_years, available_months, earliest_reference_year=2022
):
    """대상연도·월마다 최소 한 개 이전연도의 같은 달이 있는지 검사한다."""
    available = set(available_months)
    missing = []
    for target_year in target_years:
        reference_start, reference_end = reference_window(
            target_year, earliest_reference_year
        )
        for calendar_month in range(1, 13):
            candidates = {
                f"{reference_year:04d}-{calendar_month:02d}"
                for reference_year in range(
                    reference_start.year, reference_end.year + 1
                )
            }
            if not candidates.intersection(available):
                missing.append(
                    {
                        "target_year": target_year,
                        "calendar_month": calendar_month,
                        "candidate_months": sorted(candidates),
                    }
                )
    return missing


def hdfs_root():
    return os.getenv("HDFS_ROOT", "/nongdam/dev").rstrip("/")


def hdfs_uri(path):
    rpc_url = os.getenv("HDFS_RPC_URL", "hdfs://namenode:9000").rstrip("/")
    return f"{rpc_url}{PurePosixPath(path)}"


def price_silver_manifest_path(run_month, root):
    year, month = run_month.split("-")
    return (
        f"{root}/silver/price_observations/year={year}/month={month}/backfill/"
        "_pipeline_manifest.json"
    )


def auction_silver_manifest_path(run_month, root):
    year, month = run_month.split("-")
    return (
        f"{root}/silver/auction_trades/year={year}/month={month}/backfill/"
        "_pipeline_manifest.json"
    )


def validate_completion_manifest(content, expected_month, layer_name):
    manifest = json.loads(content.decode("utf-8"))
    if not str(manifest.get("status", "")).startswith("PASS"):
        raise RuntimeError(f"{layer_name} manifest가 PASS가 아닙니다: {expected_month}")
    if manifest.get("run_month") != expected_month:
        raise RuntimeError(
            f"{layer_name} manifest 월이 다릅니다: "
            f"expected={expected_month}, actual={manifest.get('run_month')}"
        )
    return manifest


def active_item_count(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    if not rows:
        return 0
    if "is_active" not in rows[0]:
        return len({row["item_code"] for row in rows})
    active_values = {"true", "1", "yes", "y"}
    return len(
        {
            row["item_code"]
            for row in rows
            if row.get("is_active", "").strip().lower() in active_values
        }
    )


def load_reusable_weight_report(
    retail_output,
    wholesale_output,
    report_path,
    target_year,
    reference_start,
    reference_end,
):
    """같은 계약으로 완료된 연도별 가중치가 있으면 재사용한다."""
    required_paths = (Path(retail_output), Path(wholesale_output), Path(report_path))
    if not all(path.is_file() for path in required_paths):
        return None
    try:
        report = json.loads(Path(report_path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not str(report.get("status", "")).startswith("PASS"):
        return None
    if any(report.get("validation_errors", {}).values()):
        return None
    if int(report.get("target_year", 0)) != int(target_year):
        return None
    if report.get("reference_start") != reference_start.isoformat():
        return None
    if report.get("reference_end") != reference_end.isoformat():
        return None
    return report


def spark_submit_command(script_name, arguments):
    command = [
        shutil.which("spark-submit") or "spark-submit",
        "--master",
        os.getenv("SPARK_MASTER_URL", "spark://spark-master:7077"),
        "--deploy-mode",
        "client",
        "--driver-memory",
        os.getenv("SPARK_DRIVER_MEMORY", "1g"),
        "--executor-memory",
        os.getenv("SPARK_EXECUTOR_MEMORY", "1g"),
        "--executor-cores",
        os.getenv("SPARK_EXECUTOR_CORES", "1"),
        "--conf",
        f"spark.cores.max={os.getenv('SPARK_CORES_MAX', '3')}",
        "--conf",
        os.getenv("PRICE_GOLD_SHUFFLE_CONF", "spark.sql.shuffle.partitions=16"),
        "--conf",
        f"spark.hadoop.fs.defaultFS={os.getenv('HDFS_RPC_URL', 'hdfs://namenode:9000')}",
        "--conf",
        f"spark.hadoop.dfs.replication={os.getenv('HDFS_REPLICATION', '2')}",
    ]
    master = os.getenv("SPARK_MASTER_URL", "spark://spark-master:7077")
    if not master.startswith("local"):
        command.extend(
            [
                "--conf",
                f"spark.driver.host={os.getenv('SPARK_DRIVER_HOST', 'airflow-scheduler')}",
                "--conf",
                "spark.driver.bindAddress=0.0.0.0",
            ]
        )
    command.append(str(SPARK_JOB_ROOT / script_name))
    command.extend(map(str, arguments))
    return command


def run_spark_job(script_name, *arguments):
    subprocess.run(
        spark_submit_command(script_name, arguments),
        cwd=AIRFLOW_ROOT,
        check=True,
    )


def resolve_paths(start, end, earliest_reference_year, root=None):
    root = (root or hdfs_root()).rstrip("/")
    range_label = f"{start.strftime('%Y%m%d')}_{end.strftime('%Y%m%d')}"
    runtime = RUNTIME_ROOT / "price_gold" / range_label
    return {
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "earliest_reference_year": int(earliest_reference_year),
        "price_months": list(iter_month_labels(start, end)),
        "target_years": list(range(start.year, end.year + 1)),
        "reference_months": required_reference_months(
            start, end, earliest_reference_year
        ),
        "price_silver_uri": hdfs_uri(
            f"{root}/silver/price_observations/year=*/month=*/backfill"
        ),
        "auction_silver_uri": hdfs_uri(
            f"{root}/silver/auction_trades/year=*/month=*/backfill"
        ),
        "runtime_root": str(runtime),
        "retail_weight_root": str(runtime / "reference" / "retail"),
        "wholesale_weight_root": str(runtime / "reference" / "wholesale"),
        "weight_quality_root": str(runtime / "quality" / "weights"),
        "gold_file": str(runtime / "gold" / f"price_daily_{range_label}.csv"),
        "gold_report": str(runtime / "quality" / "gold" / "validation.json"),
        "hdfs_root": root,
        "hdfs_retail_weight_path": (
            f"{root}/reference/production/price_weights/retail"
        ),
        "hdfs_wholesale_weight_path": (
            f"{root}/reference/production/price_weights/wholesale"
        ),
        "hdfs_weight_quality_path": (
            f"{root}/quality/reference/price_weights/{range_label}"
        ),
        "hdfs_gold_path": f"{root}/gold/price_daily/backfill/{range_label}",
        "hdfs_gold_quality_path": (
            f"{root}/quality/gold/price_daily/backfill/{range_label}"
        ),
    }


@dag(
    dag_id="nongdam_price_backfill_gold_processing",
    description="완료된 가격·경매 Silver로 과거 물량 가중 가격 Gold 생성",
    schedule=None,
    start_date=pendulum.datetime(2026, 9, 1, tz=SEOUL_TIMEZONE),
    catchup=False,
    max_active_runs=1,
    max_active_tasks=1,
    default_args={"retries": 0},
    params={
        "start_date": Param(
            os.getenv("PRICE_BACKFILL_START_DATE", "2023-08-01"),
            type="string",
            pattern=r"^\d{4}-\d{2}-\d{2}$",
        ),
        "end_date": Param(
            os.getenv("PRICE_BACKFILL_END_DATE", "2026-07-31"),
            type="string",
            pattern=r"^\d{4}-\d{2}-\d{2}$",
        ),
        "earliest_reference_year": Param(
            int(os.getenv("PRICE_WEIGHT_EARLIEST_REFERENCE_YEAR", "2022")),
            type="integer",
            minimum=1900,
        ),
    },
    tags=["nongdam", "backfill", "price", "gold", "spark"],
)
def price_backfill_gold_processing():
    @task
    def prepare():
        context = get_current_context()
        params = context["params"]
        start = parse_iso_date(params["start_date"])
        end = parse_iso_date(params["end_date"])
        if start > end:
            raise ValueError("start_date는 end_date보다 늦을 수 없습니다.")
        return resolve_paths(start, end, params["earliest_reference_year"])

    @task
    def validate_inputs(paths):
        from mvp_pipeline.hdfs_storage import WebHdfsClient, hdfs_settings_from_env

        settings = hdfs_settings_from_env()
        client = WebHdfsClient(settings["base_url"], user=settings["user"])
        missing_price = []
        missing_auction = []
        available_auction = []
        for run_month in paths["price_months"]:
            manifest_path = price_silver_manifest_path(run_month, paths["hdfs_root"])
            if not client.exists(manifest_path):
                missing_price.append(run_month)
                continue
            validate_completion_manifest(
                client.open_bytes(manifest_path), run_month, "가격 Silver"
            )
        for run_month in paths["reference_months"]:
            manifest_path = auction_silver_manifest_path(run_month, paths["hdfs_root"])
            if not client.exists(manifest_path):
                missing_auction.append(run_month)
                continue
            validate_completion_manifest(
                client.open_bytes(manifest_path), run_month, "경매 Silver"
            )
            available_auction.append(run_month)
        missing_reference_slots = missing_same_month_reference_slots(
            paths["target_years"],
            available_auction,
            paths["earliest_reference_year"],
        )
        if missing_price or missing_reference_slots:
            raise RuntimeError(
                "가격 Gold 선행 데이터가 부족합니다. "
                f"missing_price_silver={missing_price}, "
                f"missing_same_month_reference_slots={missing_reference_slots}"
            )
        item_count = active_item_count(ITEM_MASTER)
        if item_count < 1:
            raise RuntimeError("활성 운영 품목이 없습니다.")
        required_references = [
            PRICE_REFERENCE_ROOT / "price_variety_mapping.csv",
            PRICE_REFERENCE_ROOT / "wholesale_market_mapping.csv",
        ]
        missing_references = [
            str(path) for path in required_references if not path.is_file()
        ]
        if missing_references:
            raise RuntimeError(f"가격 매핑 기준표가 없습니다: {missing_references}")
        return {
            **paths,
            "item_count": item_count,
            "available_reference_months": available_auction,
            "missing_reference_months": missing_auction,
            "reference_coverage_policy": "AT_LEAST_ONE_PRIOR_SAME_MONTH",
        }

    @task
    def build_weights(paths):
        retail_root = Path(paths["retail_weight_root"])
        wholesale_root = Path(paths["wholesale_weight_root"])
        quality_root = Path(paths["weight_quality_root"])
        retail_root.mkdir(parents=True, exist_ok=True)
        wholesale_root.mkdir(parents=True, exist_ok=True)
        quality_root.mkdir(parents=True, exist_ok=True)
        summaries = []
        for target_year in paths["target_years"]:
            reference_start, reference_end = reference_window(
                target_year, paths["earliest_reference_year"]
            )
            retail_output = retail_root / f"price_weights_target_year={target_year}.csv"
            wholesale_output = (
                wholesale_root / f"price_weights_target_year={target_year}.csv"
            )
            report_path = quality_root / f"target_year={target_year}.json"
            report = load_reusable_weight_report(
                retail_output,
                wholesale_output,
                report_path,
                target_year,
                reference_start,
                reference_end,
            )
            reused = report is not None
            if not reused:
                run_spark_job(
                    "build_price_monthly_weights.py",
                    "--input",
                    paths["auction_silver_uri"],
                    "--reference-start",
                    reference_start.isoformat(),
                    "--reference-end",
                    reference_end.isoformat(),
                    "--target-year",
                    target_year,
                    "--operational-items",
                    ITEM_MASTER,
                    "--operational-reference-root",
                    PRICE_REFERENCE_ROOT,
                    "--retail-output",
                    retail_output,
                    "--wholesale-output",
                    wholesale_output,
                    "--report",
                    report_path,
                )
                report = json.loads(report_path.read_text(encoding="utf-8"))
            if report.get("status") == "FAIL" or any(
                report.get("validation_errors", {}).values()
            ):
                raise RuntimeError(f"{target_year}년 가격 가중치 검증에 실패했습니다.")
            summaries.append(
                {
                    "target_year": target_year,
                    "reference_start": reference_start.isoformat(),
                    "reference_end": reference_end.isoformat(),
                    "status": report["status"],
                    "reused": reused,
                    "missing_reference_months": report["missing_reference_months"],
                    "missing_item_month_count": report["missing_item_month_count"],
                    "missing_item_months": report["missing_item_months"],
                    "retail_item_month_count": report["retail_item_month_count"],
                    "wholesale_item_month_count": report["wholesale_item_month_count"],
                }
            )
        return {**paths, "weight_summaries": summaries}

    @task
    def build_gold(paths):
        gold_file = Path(paths["gold_file"])
        report_path = Path(paths["gold_report"])
        gold_file.parent.mkdir(parents=True, exist_ok=True)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        run_spark_job(
            "build_price_daily_gold.py",
            "--input",
            paths["price_silver_uri"],
            "--input-format",
            "parquet",
            "--item-master",
            ITEM_MASTER,
            "--retail-weights",
            paths["retail_weight_root"],
            "--wholesale-weights",
            paths["wholesale_weight_root"],
            "--start-date",
            paths["start_date"],
            "--end-date",
            paths["end_date"],
            "--output",
            gold_file,
            "--report",
            report_path,
            "--min-retail-city-count",
            4,
            "--min-wholesale-market-count",
            4,
            "--coverage-threshold",
            0.70,
            "--weights-required-from",
            paths["start_date"],
            "--weight-mode",
            "PRIOR_YEARS_PRODUCTION",
            "--seasonal-item-codes",
            "STRAWBERRY",
        )
        report = json.loads(report_path.read_text(encoding="utf-8"))
        if report.get("status") != "PASS" or any(
            report.get("validation_errors", {}).values()
        ):
            raise RuntimeError("가격 Gold 계약 검증에 실패했습니다.")
        if report.get("actual_row_count") != report.get("expected_row_count"):
            raise RuntimeError("가격 Gold 날짜×품목 행 수가 계약과 다릅니다.")
        return {**paths, "gold_report_data": report}

    @task
    def publish(paths):
        from mvp_pipeline.hdfs_storage import (
            WebHdfsClient,
            hdfs_settings_from_env,
            publish_path,
        )

        settings = hdfs_settings_from_env()
        client = WebHdfsClient(settings["base_url"], user=settings["user"])
        verify = os.getenv("HDFS_VERIFY_UPLOAD", "false").lower() == "true"
        retail = publish_path(
            paths["retail_weight_root"],
            paths["hdfs_retail_weight_path"],
            client=client,
            hdfs_root=settings["hdfs_root"],
            verify_upload=verify,
        )
        wholesale = publish_path(
            paths["wholesale_weight_root"],
            paths["hdfs_wholesale_weight_path"],
            client=client,
            hdfs_root=settings["hdfs_root"],
            verify_upload=verify,
        )
        weight_quality = publish_path(
            paths["weight_quality_root"],
            paths["hdfs_weight_quality_path"],
            client=client,
            hdfs_root=settings["hdfs_root"],
            verify_upload=verify,
        )
        gold = publish_path(
            paths["gold_file"],
            paths["hdfs_gold_path"],
            client=client,
            hdfs_root=settings["hdfs_root"],
            verify_upload=verify,
        )
        quality = publish_path(
            paths["gold_report"],
            paths["hdfs_gold_quality_path"],
            client=client,
            hdfs_root=settings["hdfs_root"],
            verify_upload=verify,
        )
        report = paths["gold_report_data"]
        completion = {
            "status": "PASS",
            "schema_version": "price_backfill_gold_pipeline_manifest_v1",
            "start_date": paths["start_date"],
            "end_date": paths["end_date"],
            "item_count": paths["item_count"],
            "row_count": report["actual_row_count"],
            "price_gold_version": report["price_gold_version"],
            "price_weight_mode": report["price_weight_mode"],
            "reference_coverage_policy": paths["reference_coverage_policy"],
            "available_reference_months": paths["available_reference_months"],
            "missing_reference_months": paths["missing_reference_months"],
            "weight_summaries": paths["weight_summaries"],
            "retail_weight_path": retail["destination"],
            "wholesale_weight_path": wholesale["destination"],
            "weight_quality_path": weight_quality["destination"],
            "gold_path": gold["destination"],
            "gold_quality_path": quality["destination"],
            "completed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        client.create_bytes(
            f"{paths['hdfs_gold_path']}/_pipeline_manifest.json",
            json.dumps(completion, ensure_ascii=False, indent=2).encode("utf-8"),
            overwrite=True,
        )
        return completion

    prepared = prepare()
    checked = validate_inputs(prepared)
    weighted = build_weights(checked)
    gold = build_gold(weighted)
    publish(gold)


price_backfill_gold_processing()
