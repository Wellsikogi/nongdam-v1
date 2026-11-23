"""검증된 HDFS Bronze를 Spark로 정제해 HDFS Silver에 적재한다."""

import json
import os
import shutil
import subprocess
from datetime import date, datetime, timedelta, timezone
from pathlib import Path, PurePosixPath

import pendulum
from airflow.providers.standard.operators.empty import EmptyOperator
from airflow.sdk import Param, dag, get_current_context, task

from mvp_pipeline.auction_calendar import is_auction_trading_day

AIRFLOW_ROOT = Path("/opt/airflow")
SPARK_JOB_ROOT = AIRFLOW_ROOT / "spark-jobs"
RUNTIME_QUALITY_ROOT = AIRFLOW_ROOT / "data" / "runtime" / "quality"
SEOUL_TIMEZONE = "Asia/Seoul"


def hdfs_root():
    return os.getenv("HDFS_ROOT", "/nongdam/dev").rstrip("/")


def hdfs_uri(path):
    rpc_url = os.getenv("HDFS_RPC_URL", "hdfs://namenode:9000").rstrip("/")
    return f"{rpc_url}{PurePosixPath(path)}"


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
        "spark.sql.shuffle.partitions=8",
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


def silver_validation_arguments(input_uri, report_path):
    arguments = ["--input", input_uri, "--report", report_path]
    require_known = os.getenv(
        "AUCTION_REQUIRE_KNOWN_VARIETIES", "false"
    ).strip().lower() in {"1", "true", "yes"}
    if require_known:
        arguments.insert(2, "--require-known-varieties")
    return arguments


def auction_processing_branch(paths):
    if paths["auction_trading_day"]:
        return "validate_hdfs_inputs"
    return "auction_not_trading_day"


def auction_data_branch(paths):
    if paths["bronze_row_count"] == 0:
        return "finalize_empty_silver"
    return "build_base_silver"


@dag(
    dag_id="nongdam_daily_silver_processing",
    description="HDFS 경매 Bronze를 Spark Silver로 정제하고 품질검증",
    schedule=os.getenv("DAILY_SILVER_CRON", "15 20 * * *"),
    start_date=pendulum.datetime(2026, 9, 1, tz=SEOUL_TIMEZONE),
    catchup=False,
    max_active_runs=int(os.getenv("DAILY_AUCTION_SILVER_MAX_ACTIVE_RUNS", "1")),
    max_active_tasks=int(os.getenv("DAILY_AUCTION_SILVER_MAX_ACTIVE_TASKS", "1")),
    default_args={"retries": 3, "retry_delay": timedelta(minutes=20)},
    params={
        "run_date": Param(
            "",
            type="string",
            pattern=r"^$|^\d{4}-\d{2}-\d{2}$",
            description="비우면 전날, 수동 재처리는 YYYY-MM-DD",
        )
    },
    tags=["nongdam", "silver", "daily", "spark"],
)
def daily_silver_processing():
    @task
    def resolve_paths():
        context = get_current_context()
        requested = context["params"].get("run_date", "").strip()
        if requested:
            processing_date = date.fromisoformat(requested)
        else:
            interval_end = context["data_interval_end"].in_timezone(SEOUL_TIMEZONE)
            processing_date = interval_end.date() - timedelta(days=1)

        day = processing_date.isoformat()
        year, month, _ = day.split("-")
        root = hdfs_root()
        bronze_path = f"{root}/bronze/auction/year={year}/month={month}/date={day}"
        base_silver_path = f"{root}/silver/auction_base/date={day}"
        final_silver_path = f"{root}/silver/auction_trades/date={day}"
        quality_path = f"{root}/quality/silver/auction/date={day}"
        bronze_quality_report_path = (
            f"{root}/quality/bronze/auction/date={day}/bundle_report.json"
        )
        reference_root = f"{root}/reference/domain/auction"
        report = RUNTIME_QUALITY_ROOT / "silver" / "auction" / f"date={day}"

        return {
            "processing_date": day,
            "auction_trading_day": is_auction_trading_day(processing_date),
            "bronze_path": bronze_path,
            "bronze_uri": hdfs_uri(bronze_path),
            "base_silver_path": base_silver_path,
            "base_silver_uri": hdfs_uri(base_silver_path),
            "final_silver_path": final_silver_path,
            "final_silver_uri": hdfs_uri(final_silver_path),
            "origin_mapping_path": f"{reference_root}/origin_region_mapping.csv",
            "origin_mapping_uri": hdfs_uri(
                f"{reference_root}/origin_region_mapping.csv"
            ),
            "variety_eligibility_path": (
                f"{reference_root}/auction_variety_eligibility.csv"
            ),
            "variety_eligibility_uri": hdfs_uri(
                f"{reference_root}/auction_variety_eligibility.csv"
            ),
            "quality_path": quality_path,
            "bronze_quality_report_path": bronze_quality_report_path,
            "report_path": str(report / "validation.json"),
        }

    @task
    def validate_hdfs_inputs(paths):
        from mvp_pipeline.hdfs_storage import (
            WebHdfsClient,
            hdfs_settings_from_env,
            matches_manifest_destination,
        )

        settings = hdfs_settings_from_env()
        client = WebHdfsClient(settings["base_url"], user=settings["user"])

        bronze_manifest_path = f"{paths['bronze_path']}/_upload_manifest.json"
        manifest = json.loads(client.open_bytes(bronze_manifest_path).decode("utf-8"))
        if not matches_manifest_destination(
            manifest.get("destination"), paths["bronze_path"]
        ):
            raise RuntimeError("경매 Bronze manifest 목적지가 처리 경로와 다릅니다.")
        if not manifest.get("file_count") or not manifest.get("files"):
            raise RuntimeError("경매 Bronze manifest에 적재 파일이 없습니다.")

        for name in ("origin_mapping_path", "variety_eligibility_path"):
            content = client.open_bytes(paths[name])
            if not content:
                raise RuntimeError(
                    f"Silver 기준정보 파일이 비어 있습니다: {paths[name]}"
                )

        bronze_report = json.loads(
            client.open_bytes(paths["bronze_quality_report_path"]).decode("utf-8")
        )
        bronze_row_count = bronze_report.get("row_count")
        if not isinstance(bronze_row_count, int) or bronze_row_count < 0:
            raise RuntimeError(
                "경매 Bronze 품질보고서의 row_count가 올바르지 않습니다."
            )

        return {
            **paths,
            "bronze_file_count": manifest["file_count"],
            "bronze_total_bytes": manifest["total_bytes"],
            "bronze_row_count": bronze_row_count,
        }

    @task.branch
    def choose_auction_data(paths):
        return auction_data_branch(paths)

    @task
    def build_base_silver(paths):
        run_spark_job(
            "build_auction_silver.py",
            "--input",
            paths["bronze_uri"],
            "--output",
            paths["base_silver_uri"],
            "--mode",
            "overwrite",
        )
        return paths

    @task
    def build_enriched_silver(paths):
        run_spark_job(
            "build_auction_enriched_silver.py",
            "--input",
            paths["base_silver_uri"],
            "--origin-mapping",
            paths["origin_mapping_uri"],
            "--variety-eligibility",
            paths["variety_eligibility_uri"],
            "--output",
            paths["final_silver_uri"],
            "--mode",
            "overwrite",
        )
        return paths

    @task
    def finalize_empty_silver(paths):
        from mvp_pipeline.hdfs_storage import (
            WebHdfsClient,
            hdfs_settings_from_env,
            publish_path,
        )

        report_path = Path(paths["report_path"])
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report = {
            "status": "PASS",
            "processing_date": paths["processing_date"],
            "empty_input": True,
            "row_count": 0,
            "eligible_row_count": 0,
            "unknown_variety_count": 0,
            "validation_errors": {},
        }
        report_path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        settings = hdfs_settings_from_env()
        client = WebHdfsClient(settings["base_url"], user=settings["user"])
        client.delete(paths["base_silver_path"], recursive=True)
        client.delete(paths["final_silver_path"], recursive=True)
        quality_manifest = publish_path(
            report_path,
            paths["quality_path"],
            client=client,
            hdfs_root=settings["hdfs_root"],
        )
        completion = {
            "status": "PASS",
            "schema_version": "auction_silver_pipeline_manifest_v1",
            "processing_date": paths["processing_date"],
            "empty_input": True,
            "bronze_path": paths["bronze_path"],
            "bronze_file_count": paths["bronze_file_count"],
            "base_silver_path": paths["base_silver_path"],
            "final_silver_path": paths["final_silver_path"],
            "quality_path": quality_manifest["destination"],
            "row_count": 0,
            "eligible_row_count": 0,
            "unknown_variety_count": 0,
            "completed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        client.mkdirs(paths["final_silver_path"])
        client.create_bytes(
            f"{paths['final_silver_path']}/_pipeline_manifest.json",
            json.dumps(completion, ensure_ascii=False, indent=2).encode("utf-8"),
            overwrite=True,
        )
        return completion

    @task
    def validate_and_finalize(paths):
        from mvp_pipeline.hdfs_storage import (
            WebHdfsClient,
            hdfs_settings_from_env,
            publish_path,
        )

        report_path = Path(paths["report_path"])
        report_path.parent.mkdir(parents=True, exist_ok=True)
        run_spark_job(
            "validate_auction_enriched_silver.py",
            *silver_validation_arguments(paths["final_silver_uri"], report_path),
        )

        report = json.loads(report_path.read_text(encoding="utf-8"))
        if any(report["validation_errors"].values()):
            raise RuntimeError("경매 Silver 품질검증에 실패했습니다.")

        settings = hdfs_settings_from_env()
        client = WebHdfsClient(settings["base_url"], user=settings["user"])
        verify_upload = os.getenv("HDFS_VERIFY_UPLOAD", "false").strip().lower() in {
            "1",
            "true",
            "yes",
        }
        quality_manifest = publish_path(
            report_path,
            paths["quality_path"],
            client=client,
            hdfs_root=settings["hdfs_root"],
            verify_upload=verify_upload,
        )

        completion = {
            "status": "PASS",
            "schema_version": "auction_silver_pipeline_manifest_v1",
            "processing_date": paths["processing_date"],
            "bronze_path": paths["bronze_path"],
            "bronze_file_count": paths["bronze_file_count"],
            "base_silver_path": paths["base_silver_path"],
            "final_silver_path": paths["final_silver_path"],
            "quality_path": quality_manifest["destination"],
            "row_count": report["row_count"],
            "eligible_row_count": report["eligible_row_count"],
            "unknown_variety_count": report["unknown_variety_count"],
            "completed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        client.create_bytes(
            f"{paths['final_silver_path']}/_pipeline_manifest.json",
            json.dumps(completion, ensure_ascii=False, indent=2).encode("utf-8"),
            overwrite=True,
        )
        return completion

    @task.branch
    def choose_auction_processing(paths):
        return auction_processing_branch(paths)

    paths = resolve_paths()
    choice = choose_auction_processing(paths)
    checked = validate_hdfs_inputs(paths)
    data_choice = choose_auction_data(checked)
    auction_not_trading_day = EmptyOperator(task_id="auction_not_trading_day")
    base = build_base_silver(checked)
    enriched = build_enriched_silver(base)
    validate_and_finalize(enriched)
    empty = finalize_empty_silver(checked)
    paths >> choice
    choice >> [checked, auction_not_trading_day]
    checked >> data_choice
    data_choice >> [base, empty]


daily_silver_processing()
