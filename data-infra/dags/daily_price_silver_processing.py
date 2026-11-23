"""HDFS 가격 Bronze를 Spark Silver로 정제하고 품질상태를 발행한다."""

import json
import os
import shutil
import subprocess
from datetime import date, datetime, timedelta, timezone
from pathlib import Path, PurePosixPath

import pendulum
from airflow.exceptions import AirflowSkipException
from airflow.sdk import Param, dag, get_current_context, task

from mvp_pipeline.price_calendar import is_price_survey_day
from mvp_pipeline.price_source_availability import (
    has_operational_price_rows,
    inspect_operational_price_rows,
    record_no_operational_price,
)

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


@dag(
    dag_id="nongdam_daily_price_silver_processing",
    description="HDFS 가격 Bronze를 Spark Silver로 정제하고 매핑 품질 발행",
    schedule=None,
    start_date=pendulum.datetime(2026, 9, 1, tz=SEOUL_TIMEZONE),
    catchup=False,
    max_active_runs=int(os.getenv("DAILY_PRICE_SILVER_MAX_ACTIVE_RUNS", "1")),
    max_active_tasks=int(os.getenv("DAILY_PRICE_SILVER_MAX_ACTIVE_TASKS", "1")),
    default_args={"retries": 3, "retry_delay": timedelta(minutes=20)},
    params={
        "run_date": Param(
            "",
            type="string",
            pattern=r"^$|^\d{4}-\d{2}-\d{2}$",
            description="비우면 전날, 수동 재처리는 YYYY-MM-DD",
        )
    },
    tags=["nongdam", "silver", "price", "daily", "spark"],
)
def daily_price_silver_processing():
    @task
    def resolve_paths():
        context = get_current_context()
        requested = context["params"].get("run_date", "").strip()
        if requested:
            processing_date = date.fromisoformat(requested)
        else:
            interval_end = context["data_interval_end"].in_timezone(SEOUL_TIMEZONE)
            processing_date = interval_end.date() - timedelta(days=1)
        if not is_price_survey_day(processing_date):
            raise AirflowSkipException(
                f"가격 미조사 주말은 Silver 처리를 생략합니다: {processing_date}"
            )
        day = processing_date.isoformat()
        root = hdfs_root()
        reference_root = f"{root}/reference/domain/operational_price"
        report = RUNTIME_QUALITY_ROOT / "silver" / "prices" / f"date={day}"
        bronze_path = f"{root}/bronze/prices/date={day}"
        silver_path = f"{root}/silver/price_observations/date={day}"
        quality_path = f"{root}/quality/silver/prices/date={day}"
        return {
            "processing_date": day,
            "bronze_path": bronze_path,
            "bronze_file_uri": hdfs_uri(f"{bronze_path}/prices.json"),
            "silver_path": silver_path,
            "silver_uri": hdfs_uri(silver_path),
            "quality_path": quality_path,
            "report_path": str(report / "validation.json"),
            "operational_items_uri": hdfs_uri(
                f"{root}/reference/config/operational_item_scope.csv"
            ),
            "city_master_uri": hdfs_uri(f"{reference_root}/price_city_master.csv"),
            "variety_mapping_uri": hdfs_uri(
                f"{reference_root}/price_variety_mapping.csv"
            ),
            "variety_exclusion_uri": hdfs_uri(
                f"{reference_root}/price_variety_exclusion.csv"
            ),
            "market_mapping_uri": hdfs_uri(
                f"{reference_root}/wholesale_market_mapping.csv"
            ),
            "market_exclusion_uri": hdfs_uri(
                f"{reference_root}/wholesale_market_exclusion.csv"
            ),
            "piece_weight_policy_uri": hdfs_uri(
                f"{reference_root}/price_piece_weight_policy.csv"
            ),
            "reference_paths": [
                f"{root}/reference/config/operational_item_scope.csv",
                f"{reference_root}/price_city_master.csv",
                f"{reference_root}/price_variety_mapping.csv",
                f"{reference_root}/price_variety_exclusion.csv",
                f"{reference_root}/wholesale_market_mapping.csv",
                f"{reference_root}/wholesale_market_exclusion.csv",
                f"{reference_root}/price_piece_weight_policy.csv",
            ],
        }

    @task
    def validate_hdfs_inputs(paths):
        from mvp_pipeline.hdfs_storage import (
            WebHdfsClient,
            hdfs_settings_from_env,
            matches_manifest_destination,
        )
        from mvp_pipeline.reference_data import load_operational_item_scope

        settings = hdfs_settings_from_env()
        client = WebHdfsClient(settings["base_url"], user=settings["user"])
        manifest_path = f"{paths['bronze_path']}/_upload_manifest.json"
        manifest = json.loads(client.open_bytes(manifest_path).decode("utf-8"))
        if not matches_manifest_destination(
            manifest.get("destination"), paths["bronze_path"]
        ):
            raise RuntimeError("가격 Bronze manifest 목적지가 처리 경로와 다릅니다.")
        uploaded_names = {
            PurePosixPath(row["hdfs_path"]).name for row in manifest["files"]
        }
        if "prices.json" not in uploaded_names:
            raise RuntimeError("가격 Bronze manifest에 prices.json이 없습니다.")
        summary = inspect_operational_price_rows(
            client.open_bytes(f"{paths['bronze_path']}/prices.json"),
            load_operational_item_scope(
                AIRFLOW_ROOT / "config" / "operational_item_scope.csv"
            ),
            paths["processing_date"],
        )
        if not has_operational_price_rows(summary):
            marker = record_no_operational_price(client, settings["hdfs_root"], summary)
            raise AirflowSkipException(
                f"대상 농산물 가격이 없는 조사일입니다: {paths['processing_date']}; "
                f"진단: {marker}"
            )
        for path in paths["reference_paths"]:
            if not client.open_bytes(path):
                raise RuntimeError(f"가격 Silver 기준정보가 비어 있습니다: {path}")
        return {**paths, "bronze_file_count": manifest["file_count"]}

    @task
    def build_and_validate(paths):
        report_path = Path(paths["report_path"])
        report_path.parent.mkdir(parents=True, exist_ok=True)
        run_spark_job(
            "build_price_silver.py",
            "--input",
            paths["bronze_file_uri"],
            "--operational-items",
            paths["operational_items_uri"],
            "--city-master",
            paths["city_master_uri"],
            "--variety-mapping",
            paths["variety_mapping_uri"],
            "--variety-exclusion",
            paths["variety_exclusion_uri"],
            "--wholesale-market-mapping",
            paths["market_mapping_uri"],
            "--wholesale-market-exclusion",
            paths["market_exclusion_uri"],
            "--piece-weight-policy",
            paths["piece_weight_policy_uri"],
            "--output",
            paths["silver_uri"],
            "--report",
            report_path,
            "--mode",
            "overwrite",
        )
        report = json.loads(report_path.read_text(encoding="utf-8"))
        if report["status"] == "FAIL":
            raise RuntimeError("가격 Silver 품질검증에 실패했습니다.")
        return paths

    @task
    def finalize(paths):
        from mvp_pipeline.hdfs_storage import (
            WebHdfsClient,
            hdfs_settings_from_env,
            publish_path,
        )

        report_path = Path(paths["report_path"])
        report = json.loads(report_path.read_text(encoding="utf-8"))
        settings = hdfs_settings_from_env()
        client = WebHdfsClient(settings["base_url"], user=settings["user"])
        quality = publish_path(
            report_path,
            paths["quality_path"],
            client=client,
            hdfs_root=settings["hdfs_root"],
            verify_upload=False,
        )
        completion = {
            "status": report["status"],
            "gold_ready": report["gold_ready"],
            "fully_gold_ready": report["fully_gold_ready"],
            "gold_inclusion_status": report["gold_inclusion_status"],
            "known_pending_exclusion_row_count": report[
                "known_pending_exclusion_row_count"
            ],
            "unresolved_reference_row_count": report["unresolved_reference_row_count"],
            "schema_version": "price_silver_pipeline_manifest_v1",
            "processing_date": paths["processing_date"],
            "bronze_path": paths["bronze_path"],
            "silver_path": paths["silver_path"],
            "quality_path": quality["destination"],
            "output_row_count": report["output_row_count"],
            "warning_row_count": report["warning_row_count"],
            "completed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        client.create_bytes(
            f"{paths['silver_path']}/_pipeline_manifest.json",
            json.dumps(completion, ensure_ascii=False, indent=2).encode("utf-8"),
            overwrite=True,
        )
        return completion

    paths = resolve_paths()
    checked = validate_hdfs_inputs(paths)
    built = build_and_validate(checked)
    finalize(built)


daily_price_silver_processing()
