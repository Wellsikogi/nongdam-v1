"""완료된 일별 경매 Silver를 전월 지역별 출하량 Gold로 집계한다."""

import calendar
import json
import os
import shutil
import subprocess
from datetime import date, datetime, timedelta, timezone
from pathlib import Path, PurePosixPath

import pendulum
from airflow.sdk import Param, dag, get_current_context, task

from mvp_pipeline.auction_calendar import is_auction_trading_day

AIRFLOW_ROOT = Path("/opt/airflow")
SPARK_JOB_ROOT = AIRFLOW_ROOT / "spark-jobs"
RUNTIME_QUALITY_ROOT = AIRFLOW_ROOT / "data" / "runtime" / "quality"
ITEM_MASTER = AIRFLOW_ROOT / "config" / "operational_item_scope.csv"
SEOUL_TIMEZONE = "Asia/Seoul"
EXPECTED_MARKET_COUNT = 33
EXPECTED_REGION_COUNT = 16


def hdfs_root():
    return os.getenv("HDFS_ROOT", "/nongdam/dev").rstrip("/")


def hdfs_uri(path):
    rpc_url = os.getenv("HDFS_RPC_URL", "hdfs://namenode:9000").rstrip("/")
    return f"{rpc_url}{PurePosixPath(path)}"


def validate_month(value):
    try:
        parsed = datetime.strptime(value, "%Y-%m")
    except (TypeError, ValueError) as error:
        raise ValueError("run_month는 YYYY-MM 형식이어야 합니다.") from error
    if parsed.strftime("%Y-%m") != value:
        raise ValueError("run_month는 YYYY-MM 형식이어야 합니다.")
    return value


def previous_month(reference):
    first_of_month = date(reference.year, reference.month, 1)
    return (first_of_month - timedelta(days=1)).strftime("%Y-%m")


def month_dates(run_month):
    validate_month(run_month)
    year, month = map(int, run_month.split("-"))
    last_day = calendar.monthrange(year, month)[1]
    return [date(year, month, day).isoformat() for day in range(1, last_day + 1)]


def auction_month_dates(run_month):
    return [
        day
        for day in month_dates(run_month)
        if is_auction_trading_day(date.fromisoformat(day))
    ]


def shipment_available_at(run_month):
    validate_month(run_month)
    year, month = map(int, run_month.split("-"))
    if month == 12:
        next_month = date(year + 1, 1, 1)
    else:
        next_month = date(year, month + 1, 1)
    available_date = next_month + timedelta(days=3)
    return f"{available_date.isoformat()}T06:00:00+09:00"


def resolve_run_month(params, dag_run_conf=None, interval_end=None):
    configured = (dag_run_conf or {}).get("run_month") or params.get("run_month", "")
    if configured:
        return validate_month(configured.strip())
    if interval_end is None:
        raise ValueError(
            "run_month가 지정되지 않았고 자동 실행 기간도 없습니다. "
            "수동 실행 시 run_month를 YYYY-MM 형식으로 지정하세요."
        )
    return previous_month(interval_end)


def resolve_run_month_from_context(context):
    dag_run = context.get("dag_run")
    interval_end = context.get("data_interval_end")
    if interval_end is not None:
        interval_end = interval_end.in_timezone(SEOUL_TIMEZONE)
    return resolve_run_month(
        context["params"],
        dag_run.conf if dag_run else None,
        interval_end,
    )


def month_paths(run_month, root="/nongdam/dev"):
    validate_month(run_month)
    year, month = run_month.split("-")
    reference_root = f"{root}/reference"
    quality_root = (
        f"{root}/quality/gold/regional_shipment_monthly/year={year}/month={month}"
    )
    return {
        "run_month": run_month,
        "source_silver_glob": f"{root}/silver/auction_trades/date={run_month}-*",
        "source_silver_root": f"{root}/silver/auction_trades",
        "item_master_path": f"{reference_root}/config/operational_item_scope.csv",
        "region_master_path": f"{reference_root}/config/region_master.csv",
        "gold_path": (
            f"{root}/gold/regional_shipment_monthly/year={year}/month={month}"
        ),
        "quality_path": quality_root,
        "report_path": str(
            RUNTIME_QUALITY_ROOT
            / "gold"
            / "regional_shipment_monthly"
            / f"year={year}"
            / f"month={month}"
            / "validation.json"
        ),
    }


def shipment_spark_arguments(paths):
    return [
        "--input",
        hdfs_uri(paths["source_silver_glob"]),
        "--input-base-path",
        hdfs_uri(paths["source_silver_root"]),
        "--item-master",
        hdfs_uri(paths["item_master_path"]),
        "--region-master",
        hdfs_uri(paths["region_master_path"]),
        "--output",
        hdfs_uri(paths["gold_path"]),
        "--report",
        paths["report_path"],
        "--source-partitions-complete",
        "--period-coverage-verified",
        "--source-partition-count",
        paths["source_partition_count"],
        "--expected-source-partitions",
        paths["expected_source_partitions"],
        "--mode",
        "overwrite",
    ]


def validate_daily_silver_manifest(manifest, expected_date, expected_path):
    required_values = {
        "status": "PASS",
        "processing_date": expected_date,
        "final_silver_path": expected_path,
        "bronze_file_count": EXPECTED_MARKET_COUNT,
    }
    mismatches = {
        key: {"expected": expected, "actual": manifest.get(key)}
        for key, expected in required_values.items()
        if manifest.get(key) != expected
    }
    row_count = manifest.get("row_count")
    if not isinstance(row_count, int) or row_count < 0:
        mismatches["row_count"] = {
            "expected": "non-negative integer",
            "actual": row_count,
        }
    if mismatches:
        raise RuntimeError(
            "일별 경매 Silver 완료 manifest가 계약과 다릅니다: "
            f"date={expected_date}, mismatches={mismatches}"
        )
    return {
        "processing_date": expected_date,
        "row_count": row_count,
        "eligible_row_count": manifest.get("eligible_row_count", 0),
    }


def spark_submit_command(script_name, arguments):
    spark_submit = shutil.which("spark-submit") or "spark-submit"
    command = [
        spark_submit,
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
        os.getenv(
            "MONTHLY_SHIPMENT_SHUFFLE_CONF",
            "spark.sql.shuffle.partitions=16",
        ),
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


@dag(
    dag_id="nongdam_monthly_regional_shipment_gold_processing",
    description="완료된 일별 경매 Silver를 전월 지역별 출하량 Gold로 집계",
    schedule=os.getenv("MONTHLY_SHIPMENT_GOLD_CRON", "30 6 4 * *"),
    start_date=pendulum.datetime(2026, 10, 1, tz=SEOUL_TIMEZONE),
    catchup=False,
    max_active_runs=1,
    max_active_tasks=1,
    default_args={"retries": 2, "retry_delay": timedelta(minutes=30)},
    params={
        "run_month": Param(
            "",
            type="string",
            pattern=r"^$|^\d{4}-\d{2}$",
            description="비우면 전월, 수동 실행은 YYYY-MM",
        )
    },
    tags=["nongdam", "gold", "monthly", "shipment", "spark"],
)
def monthly_regional_shipment_gold_processing():
    @task
    def resolve_paths():
        context = get_current_context()
        run_month = resolve_run_month_from_context(context)
        return month_paths(run_month, hdfs_root())

    @task
    def validate_month_inputs(paths):
        from mvp_pipeline.hdfs_storage import (
            WebHdfsClient,
            hdfs_settings_from_env,
        )
        from mvp_pipeline.reference_data import load_operational_item_scope

        settings = hdfs_settings_from_env()
        client = WebHdfsClient(settings["base_url"], user=settings["user"])
        summaries = []
        missing_dates = []
        expected_dates = auction_month_dates(paths["run_month"])
        for day in expected_dates:
            silver_path = f"{paths['source_silver_root']}/date={day}"
            manifest_path = f"{silver_path}/_pipeline_manifest.json"
            if not client.exists(manifest_path):
                missing_dates.append(day)
                continue
            manifest = json.loads(client.open_bytes(manifest_path).decode("utf-8"))
            summaries.append(validate_daily_silver_manifest(manifest, day, silver_path))

        if missing_dates:
            raise RuntimeError(
                "전월 일별 경매 Silver 완료 manifest가 누락됐습니다: "
                + ", ".join(missing_dates)
            )
        for reference_path in ("item_master_path", "region_master_path"):
            if not client.exists(paths[reference_path]):
                raise RuntimeError(
                    f"월별 출하량 기준정보가 없습니다: {paths[reference_path]}"
                )
        return {
            **paths,
            "expected_item_count": len(load_operational_item_scope(ITEM_MASTER)),
            "source_partition_count": len(summaries),
            "expected_source_partitions": len(expected_dates),
            "source_row_count": sum(row["row_count"] for row in summaries),
            "source_eligible_row_count": sum(
                int(row["eligible_row_count"] or 0) for row in summaries
            ),
        }

    @task
    def build_and_validate_gold(paths):
        report_path = Path(paths["report_path"])
        report_path.parent.mkdir(parents=True, exist_ok=True)
        run_spark_job(
            "build_regional_shipment_monthly_gold.py",
            *shipment_spark_arguments(paths),
        )
        report = json.loads(report_path.read_text(encoding="utf-8"))
        if any(report.get("validation_errors", {}).values()):
            raise RuntimeError("월별 지역 출하량 Gold 계약 검증에 실패했습니다.")
        if not report.get("source_collection_complete"):
            raise RuntimeError("완료된 일별 Silver가 불완전 수집으로 판정됐습니다.")
        if not report.get("period_coverage_verified"):
            raise RuntimeError(
                "월 전체 기간 완결성이 Gold 보고서에 반영되지 않았습니다."
            )
        if report.get("month_count") != 1:
            raise RuntimeError("월별 Gold에는 정확히 한 달만 있어야 합니다.")
        if report.get("item_count") != paths["expected_item_count"]:
            raise RuntimeError("월별 Gold 품목 수가 운영 품목 계약과 다릅니다.")
        if report.get("region_count") != EXPECTED_REGION_COUNT:
            raise RuntimeError("월별 Gold 지역 수가 16개 지역 계약과 다릅니다.")
        expected_rows = paths["expected_item_count"] * EXPECTED_REGION_COUNT
        if report.get("gold_row_count") != expected_rows:
            raise RuntimeError(
                "월별 Gold 행 수가 품목×지역 계약과 다릅니다: "
                f"expected={expected_rows}, actual={report.get('gold_row_count')}"
            )
        expected_month = f"{paths['run_month']}-01"
        expected_available_at = shipment_available_at(paths["run_month"])
        item_month_results = report.get("item_month_results", [])
        if not item_month_results or any(
            row.get("shipment_month") != expected_month
            or row.get("shipment_available_at") != expected_available_at
            for row in item_month_results
        ):
            raise RuntimeError(
                "월별 Gold의 대상 월 또는 shipment_available_at이 계약과 다릅니다."
            )
        return {**paths, "gold_report": report}

    @task
    def finalize_gold(paths):
        from mvp_pipeline.hdfs_storage import (
            WebHdfsClient,
            hdfs_settings_from_env,
            publish_path,
        )

        settings = hdfs_settings_from_env()
        client = WebHdfsClient(settings["base_url"], user=settings["user"])
        quality_manifest = publish_path(
            paths["report_path"],
            paths["quality_path"],
            client=client,
            hdfs_root=settings["hdfs_root"],
        )
        report = paths["gold_report"]
        completion = {
            "status": report["status"],
            "schema_version": "monthly_shipment_gold_pipeline_manifest_v1",
            "run_month": paths["run_month"],
            "source_silver_glob": paths["source_silver_glob"],
            "source_partition_count": paths["source_partition_count"],
            "source_row_count": paths["source_row_count"],
            "gold_path": paths["gold_path"],
            "gold_row_count": report["gold_row_count"],
            "item_count": report["item_count"],
            "region_count": report["region_count"],
            "incomplete_item_month_count": report["incomplete_item_month_count"],
            "shipment_gold_version": report["shipment_gold_version"],
            "shipment_available_at": shipment_available_at(paths["run_month"]),
            "quality_path": quality_manifest["destination"],
            "completed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        client.create_bytes(
            f"{paths['gold_path']}/_pipeline_manifest.json",
            json.dumps(completion, ensure_ascii=False, indent=2).encode("utf-8"),
            overwrite=True,
        )
        return completion

    paths = resolve_paths()
    checked = validate_month_inputs(paths)
    built = build_and_validate_gold(checked)
    finalize_gold(built)


monthly_regional_shipment_gold_processing()
