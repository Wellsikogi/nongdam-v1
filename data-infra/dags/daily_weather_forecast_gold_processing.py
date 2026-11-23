"""검증된 단기·중기 Silver를 D+1~D+7 지역 예보 Gold로 통합한다."""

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


def forecast_paths(issue_date):
    day = issue_date.isoformat()
    compact = issue_date.strftime("%Y%m%d")
    root = hdfs_root()
    reference_root = f"{root}/reference/domain"
    return {
        "issue_date": day,
        "weather_silver_run_manifest": (
            f"{root}/quality/silver/weather/run_date={day}/_pipeline_manifest.json"
        ),
        "short_d12_silver": (f"{root}/silver/weather/short_forecast/issue={compact}08"),
        "short_d3_silver": (f"{root}/silver/weather/short_forecast/issue={compact}23"),
        "mid_silver": f"{root}/silver/weather/mid_forecast/issue={compact}06",
        "grid_mapping": f"{reference_root}/forecast_grid_mapping.csv",
        "gold_path": f"{root}/gold/weather/forecast/issue={compact}",
        "quality_path": f"{root}/quality/gold/weather/forecast/issue={compact}",
        "report_path": str(
            RUNTIME_QUALITY_ROOT
            / "gold"
            / "weather"
            / "forecast"
            / f"issue={compact}"
            / "validation.json"
        ),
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
    dag_id="nongdam_daily_weather_forecast_gold_processing",
    description="08시 D+1~2·23시 D+3·06시 D+4~7 Silver의 지역 예보 Gold 통합",
    schedule=os.getenv("DAILY_WEATHER_FORECAST_GOLD_CRON", "0 2 * * *"),
    start_date=pendulum.datetime(2026, 9, 1, tz=SEOUL_TIMEZONE),
    catchup=False,
    # Backfill must not be blocked by the latest scheduled run waiting for
    # Silver input publication.
    max_active_runs=int(os.getenv("DAILY_FORECAST_GOLD_MAX_ACTIVE_RUNS", "2")),
    max_active_tasks=int(os.getenv("DAILY_FORECAST_GOLD_MAX_ACTIVE_TASKS", "1")),
    default_args={"retries": 3, "retry_delay": timedelta(minutes=30)},
    params={
        "run_date": Param(
            "",
            type="string",
            pattern=r"^$|^\d{4}-\d{2}-\d{2}$",
            description="예보 발표일 YYYY-MM-DD. 비우면 직전 날짜",
        )
    },
    tags=["nongdam", "gold", "weather", "forecast", "spark"],
)
def daily_weather_forecast_gold_processing():
    @task
    def resolve_paths():
        context = get_current_context()
        requested = context["params"].get("run_date", "").strip()
        if requested:
            issue_date = date.fromisoformat(requested)
        else:
            interval_end = context["data_interval_end"].in_timezone(SEOUL_TIMEZONE)
            issue_date = interval_end.date() - timedelta(days=1)
        return forecast_paths(issue_date)

    @task
    def validate_inputs(paths):
        from mvp_pipeline.hdfs_storage import (
            WebHdfsClient,
            hdfs_settings_from_env,
        )

        settings = hdfs_settings_from_env()
        client = WebHdfsClient(settings["base_url"], user=settings["user"])
        run_manifest = json.loads(
            client.open_bytes(paths["weather_silver_run_manifest"]).decode("utf-8")
        )
        if (
            run_manifest.get("status") != "PASS"
            or run_manifest.get("issue_date") != paths["issue_date"]
        ):
            raise RuntimeError(
                f"날씨 Silver 실행 manifest가 유효하지 않습니다: {run_manifest}"
            )

        expected_components = {
            "short_d12": paths["short_d12_silver"],
            "short_d3": paths["short_d3_silver"],
            "mid": paths["mid_silver"],
        }
        manifest_components = {
            row.get("component"): row for row in run_manifest.get("components", [])
        }
        for component, silver_path in expected_components.items():
            row = manifest_components.get(component, {})
            if (
                row.get("status") != "PASS"
                or row.get("issue_date") != paths["issue_date"]
                or row.get("silver_path") != silver_path
            ):
                raise RuntimeError(
                    f"{component} Silver 완료 정보가 계약과 다릅니다: {row}"
                )

            component_manifest = json.loads(
                client.open_bytes(f"{silver_path}/_pipeline_manifest.json").decode(
                    "utf-8"
                )
            )
            if component_manifest != row:
                raise RuntimeError(
                    f"{component} Silver manifest와 실행 manifest가 다릅니다."
                )

        if not client.open_bytes(paths["grid_mapping"]):
            raise RuntimeError("단기예보 지역 격자 매핑이 비었습니다.")
        return paths

    @task
    def build_gold(paths):
        report_path = Path(paths["report_path"])
        report_path.parent.mkdir(parents=True, exist_ok=True)
        run_spark_job(
            "build_regional_weather_forecast_gold.py",
            "--short-d12-input",
            hdfs_uri(paths["short_d12_silver"]),
            "--short-d3-input",
            hdfs_uri(paths["short_d3_silver"]),
            "--mid-input",
            hdfs_uri(paths["mid_silver"]),
            "--grid-mapping",
            hdfs_uri(paths["grid_mapping"]),
            "--start-date",
            paths["issue_date"],
            "--end-date",
            paths["issue_date"],
            "--output",
            hdfs_uri(paths["gold_path"]),
            "--report",
            report_path,
            "--mode",
            "overwrite",
        )
        report = json.loads(report_path.read_text(encoding="utf-8"))
        if report.get("status") != "PASS" or report.get("row_count") != 112:
            raise RuntimeError(f"지역 예보 Gold 품질검사가 실패했습니다: {report}")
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
            "schema_version": "weather_forecast_gold_pipeline_manifest_v1",
            "issue_date": paths["issue_date"],
            "short_d12_silver": paths["short_d12_silver"],
            "short_d3_silver": paths["short_d3_silver"],
            "mid_silver": paths["mid_silver"],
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


daily_weather_forecast_gold_processing()
