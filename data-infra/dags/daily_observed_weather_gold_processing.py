"""ASOS Silver를 16개 지역 일별 관측 날씨 Gold로 집계한다."""

import json
import os
import shutil
import subprocess
from datetime import date, datetime, timedelta, timezone
from pathlib import Path, PurePosixPath

import pendulum
from airflow.sdk import Param, dag, get_current_context, task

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
    dag_id="nongdam_daily_observed_weather_gold_processing",
    description="ASOS Silver를 16개 지역 관측 날씨 Gold로 집계·검증",
    schedule=os.getenv("DAILY_OBSERVED_WEATHER_GOLD_CRON", "15 1 * * *"),
    start_date=pendulum.datetime(2026, 9, 1, tz=SEOUL_TIMEZONE),
    catchup=False,
    # Backfill must not be blocked by the latest scheduled run waiting for
    # Silver input publication.
    max_active_runs=int(os.getenv("DAILY_OBSERVED_GOLD_MAX_ACTIVE_RUNS", "2")),
    max_active_tasks=int(os.getenv("DAILY_OBSERVED_GOLD_MAX_ACTIVE_TASKS", "1")),
    default_args={"retries": 3, "retry_delay": timedelta(minutes=20)},
    params={
        "run_date": Param(
            "",
            type="string",
            pattern=r"^$|^\d{4}-\d{2}-\d{2}$",
            description="관측일 YYYY-MM-DD. 비우면 이틀 전 관측일",
        )
    },
    tags=["nongdam", "gold", "weather", "observed", "spark"],
)
def daily_observed_weather_gold_processing():
    @task
    def resolve_paths():
        context = get_current_context()
        requested = context["params"].get("run_date", "").strip()
        if requested:
            observation_date = date.fromisoformat(requested)
        else:
            interval_end = context["data_interval_end"].in_timezone(SEOUL_TIMEZONE)
            # D일 18:30 Bronze가 D-1 ASOS를 수집하고, 다음 날 00:30에
            # Silver를 만들기 때문에 01:15 Gold의 기본 관측일은 이틀 전이다.
            observation_date = interval_end.date() - timedelta(days=2)
        day = observation_date.isoformat()
        root = hdfs_root()
        return {
            "observation_date": day,
            "silver_path": f"{root}/silver/weather/asos/date={day}",
            "station_mapping_path": (
                f"{root}/reference/domain/asos_station_region_mapping.csv"
            ),
            "gold_path": f"{root}/gold/weather/observed/date={day}",
            "quality_path": f"{root}/quality/gold/weather/observed/date={day}",
            "report_path": str(
                RUNTIME_QUALITY_ROOT
                / "gold"
                / "weather"
                / "observed"
                / f"date={day}"
                / "validation.json"
            ),
        }

    @task
    def validate_inputs(paths):
        from mvp_pipeline.hdfs_storage import (
            WebHdfsClient,
            hdfs_settings_from_env,
        )

        settings = hdfs_settings_from_env()
        client = WebHdfsClient(settings["base_url"], user=settings["user"])
        manifest_path = f"{paths['silver_path']}/_pipeline_manifest.json"
        manifest = json.loads(client.open_bytes(manifest_path).decode("utf-8"))
        if manifest.get("status") != "PASS" or manifest.get("component") != "asos":
            raise RuntimeError(
                f"ASOS Silver 완료 manifest가 유효하지 않습니다: {manifest}"
            )
        if manifest.get("silver_path") != paths["silver_path"]:
            raise RuntimeError("ASOS Silver manifest 목적지가 처리 경로와 다릅니다.")
        if not client.open_bytes(paths["station_mapping_path"]):
            raise RuntimeError("ASOS 관측소-지역 매핑이 비었습니다.")
        return {**paths, "silver_row_count": manifest.get("row_count")}

    @task
    def build_gold(paths):
        report_path = Path(paths["report_path"])
        report_path.parent.mkdir(parents=True, exist_ok=True)
        run_spark_job(
            "build_regional_weather_daily_gold.py",
            "--input",
            hdfs_uri(paths["silver_path"]),
            "--station-mapping",
            hdfs_uri(paths["station_mapping_path"]),
            "--start-date",
            paths["observation_date"],
            "--end-date",
            paths["observation_date"],
            "--output",
            hdfs_uri(paths["gold_path"]),
            "--report",
            report_path,
            "--mode",
            "overwrite",
        )
        report = json.loads(report_path.read_text(encoding="utf-8"))
        if report.get("status") != "PASS":
            raise RuntimeError(f"지역 관측 날씨 Gold 품질검사 실패: {report}")
        return {**paths, "gold_row_count": report["row_count"]}

    @task
    def finalize(paths):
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
        completion = {
            "status": "PASS",
            "schema_version": "observed_weather_gold_pipeline_manifest_v1",
            "observation_date": paths["observation_date"],
            "silver_path": paths["silver_path"],
            "silver_row_count": paths["silver_row_count"],
            "gold_path": paths["gold_path"],
            "gold_row_count": paths["gold_row_count"],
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
    checked = validate_inputs(paths)
    built = build_gold(checked)
    finalize(built)


daily_observed_weather_gold_processing()
