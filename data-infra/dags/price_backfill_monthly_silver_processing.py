"""완료된 월별 가격 Bronze를 검증된 HDFS Silver로 변환한다."""

import json
import os
import re
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath

import pendulum
from airflow.sdk import Param, dag, get_current_context, task

from mvp_pipeline.hdfs_storage import matches_manifest_destination

AIRFLOW_ROOT = Path("/opt/airflow")
SPARK_JOB_ROOT = AIRFLOW_ROOT / "spark-jobs"
RUNTIME_QUALITY_ROOT = AIRFLOW_ROOT / "data" / "runtime" / "quality"
SEOUL_TIMEZONE = "Asia/Seoul"
MONTH_PATTERN = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def hdfs_root():
    return os.getenv("HDFS_ROOT", "/nongdam/dev").rstrip("/")


def hdfs_uri(path):
    rpc_url = os.getenv("HDFS_RPC_URL", "hdfs://namenode:9000").rstrip("/")
    return f"{rpc_url}{PurePosixPath(path)}"


def validate_month(value):
    value = str(value).strip()
    if not MONTH_PATTERN.fullmatch(value):
        raise ValueError("run_month는 YYYY-MM 형식이어야 합니다.")
    return value


def resolve_run_month(params, dag_run_conf=None):
    dag_run_conf = dag_run_conf or {}
    return validate_month(dag_run_conf.get("run_month") or params.get("run_month", ""))


def month_paths(run_month, root=None):
    run_month = validate_month(run_month)
    year, month = run_month.split("-")
    root = (root or hdfs_root()).rstrip("/")
    reference_root = f"{root}/reference/domain/operational_price"
    bronze_path = f"{root}/bronze/prices/year={year}/month={month}/backfill"
    silver_path = f"{root}/silver/price_observations/year={year}/month={month}/backfill"
    return {
        "run_month": run_month,
        "bronze_path": bronze_path,
        "bronze_file_uri": hdfs_uri(f"{bronze_path}/prices.json"),
        "silver_path": silver_path,
        "silver_uri": hdfs_uri(silver_path),
        "quality_path": (
            f"{root}/quality/silver/price_backfill/year={year}/month={month}"
        ),
        "report_path": str(
            RUNTIME_QUALITY_ROOT
            / "silver"
            / "price_backfill"
            / f"year={year}"
            / f"month={month}"
            / "validation.json"
        ),
        "operational_items_uri": hdfs_uri(
            f"{root}/reference/config/operational_item_scope.csv"
        ),
        "city_master_uri": hdfs_uri(f"{reference_root}/price_city_master.csv"),
        "variety_mapping_uri": hdfs_uri(f"{reference_root}/price_variety_mapping.csv"),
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
        os.getenv("PRICE_BACKFILL_SHUFFLE_CONF", "spark.sql.shuffle.partitions=8"),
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


def validate_bronze_manifest(manifest, expected_path):
    if not matches_manifest_destination(manifest.get("destination"), expected_path):
        raise RuntimeError("가격 Bronze manifest 목적지가 처리 경로와 다릅니다.")
    files = manifest.get("files") or []
    names = [PurePosixPath(row.get("hdfs_path", "")).name for row in files]
    if manifest.get("file_count") != 1 or names != ["prices.json"]:
        raise RuntimeError("가격 Bronze에는 prices.json 한 개만 있어야 합니다.")
    if int(manifest.get("total_bytes", 0)) <= 0:
        raise RuntimeError("가격 Bronze prices.json이 비어 있습니다.")
    return {"bronze_file_count": 1, "bronze_total_bytes": manifest["total_bytes"]}


@dag(
    dag_id="nongdam_price_backfill_monthly_silver_processing",
    description="완료된 월별 가격 Bronze를 HDFS Silver로 변환·검증",
    schedule=None,
    start_date=pendulum.datetime(2026, 9, 1, tz=SEOUL_TIMEZONE),
    catchup=False,
    max_active_runs=1,
    max_active_tasks=1,
    default_args={"retries": 1, "retry_delay": timedelta(minutes=10)},
    params={
        "run_month": Param(
            "",
            type="string",
            pattern=r"^$|^\d{4}-(0[1-9]|1[0-2])$",
        )
    },
    tags=["nongdam", "backfill", "price", "silver", "spark"],
)
def price_backfill_monthly_silver_processing():
    @task
    def resolve_paths():
        context = get_current_context()
        dag_run = context.get("dag_run")
        dag_run_conf = getattr(dag_run, "conf", None) if dag_run else None
        return month_paths(resolve_run_month(context["params"], dag_run_conf))

    @task
    def validate_inputs(paths):
        from mvp_pipeline.hdfs_storage import WebHdfsClient, hdfs_settings_from_env

        settings = hdfs_settings_from_env()
        client = WebHdfsClient(settings["base_url"], user=settings["user"])
        manifest = json.loads(
            client.open_bytes(f"{paths['bronze_path']}/_upload_manifest.json").decode(
                "utf-8"
            )
        )
        metrics = validate_bronze_manifest(manifest, paths["bronze_path"])
        for path in paths["reference_paths"]:
            if not client.open_bytes(path):
                raise RuntimeError(f"가격 Silver 기준정보가 비었습니다: {path}")
        return {**paths, **metrics}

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
        if report.get("status") == "FAIL" or any(
            report.get("validation_errors", {}).values()
        ):
            raise RuntimeError("월별 가격 Silver 품질검증에 실패했습니다.")
        return {**paths, "silver_report": report}

    @task
    def finalize(paths):
        from mvp_pipeline.hdfs_storage import (
            WebHdfsClient,
            hdfs_settings_from_env,
            publish_path,
        )

        settings = hdfs_settings_from_env()
        client = WebHdfsClient(settings["base_url"], user=settings["user"])
        quality = publish_path(
            paths["report_path"],
            paths["quality_path"],
            client=client,
            hdfs_root=settings["hdfs_root"],
        )
        report = paths["silver_report"]
        completion = {
            "status": report["status"],
            "schema_version": "price_backfill_silver_pipeline_manifest_v1",
            "run_month": paths["run_month"],
            "bronze_path": paths["bronze_path"],
            "bronze_total_bytes": paths["bronze_total_bytes"],
            "silver_path": paths["silver_path"],
            "output_row_count": report["output_row_count"],
            "gold_ready": report["gold_ready"],
            "fully_gold_ready": report["fully_gold_ready"],
            "warning_row_count": report["warning_row_count"],
            "quality_path": quality["destination"],
            "completed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        client.create_bytes(
            f"{paths['silver_path']}/_pipeline_manifest.json",
            json.dumps(completion, ensure_ascii=False, indent=2).encode("utf-8"),
            overwrite=True,
        )
        return completion

    paths = resolve_paths()
    checked = validate_inputs(paths)
    built = build_and_validate(checked)
    finalize(built)


price_backfill_monthly_silver_processing()
