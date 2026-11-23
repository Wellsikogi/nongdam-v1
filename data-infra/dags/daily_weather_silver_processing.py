"""검증된 HDFS 날씨 Bronze를 Spark Silver로 변환한다."""

import json
import os
import shutil
import subprocess
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path, PurePosixPath

import pendulum
from airflow.sdk import Param, dag, get_current_context, task

AIRFLOW_ROOT = Path("/opt/airflow")
SPARK_JOB_ROOT = AIRFLOW_ROOT / "spark-jobs"
RUNTIME_QUALITY_ROOT = AIRFLOW_ROOT / "data" / "runtime" / "quality"
SEOUL_TIMEZONE = "Asia/Seoul"
EXPECTED_BRONZE_FILE_COUNTS = {
    "asos": 97,
    # D+1~D+2: 2일 × (시간별 TMP·PCP 48 + TMN·TMX 2) = 100요청,
    # 요청마다 원본·메타데이터 2파일과 발표 manifest 1파일이다.
    "short_d12": 201,
    # D+3: 50요청의 원본·메타데이터와 발표 manifest이다.
    "short_d3": 101,
    "mid": 5,
}


def hdfs_root():
    return os.getenv("HDFS_ROOT", "/nongdam/dev").rstrip("/")


def hdfs_uri(path):
    rpc_url = os.getenv("HDFS_RPC_URL", "hdfs://namenode:9000").rstrip("/")
    return f"{rpc_url}{PurePosixPath(path)}"


def spark_submit_command(script_name, arguments, python_package=None):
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
    if python_package is not None:
        command.extend(["--py-files", str(python_package)])
    command.append(str(SPARK_JOB_ROOT / script_name))
    command.extend(map(str, arguments))
    return command


def run_spark_job(script_name, *arguments):
    # Python UDF가 사용하는 mvp_pipeline 모듈도 Spark worker에 배포한다.
    # 드라이버의 bind mount는 worker 컨테이너에 자동 공유되지 않는다.
    with tempfile.TemporaryDirectory(prefix="nongdam-spark-pyfiles-") as temp_dir:
        archive_base = Path(temp_dir) / "nongdam_mvp_pipeline"
        python_package = shutil.make_archive(
            str(archive_base),
            "zip",
            root_dir=AIRFLOW_ROOT,
            base_dir="mvp_pipeline",
        )
        subprocess.run(
            spark_submit_command(script_name, arguments, python_package),
            cwd=AIRFLOW_ROOT,
            check=True,
        )


@dag(
    dag_id="nongdam_daily_weather_silver_processing",
    description="ASOS·08시 단기·23시 D+3·06시 중기 Bronze의 Spark Silver 변환",
    schedule=os.getenv("DAILY_WEATHER_SILVER_CRON", "30 0 * * *"),
    start_date=pendulum.datetime(2026, 9, 1, tz=SEOUL_TIMEZONE),
    catchup=False,
    # Keep one slot available for a historical/manual run while the latest
    # scheduled run is waiting for its Bronze inputs.
    max_active_runs=int(os.getenv("DAILY_WEATHER_SILVER_MAX_ACTIVE_RUNS", "2")),
    max_active_tasks=int(os.getenv("DAILY_WEATHER_SILVER_MAX_ACTIVE_TASKS", "2")),
    default_args={"retries": 2, "retry_delay": timedelta(minutes=20)},
    params={
        "run_date": Param(
            "",
            type="string",
            pattern=r"^$|^\d{4}-\d{2}-\d{2}$",
            description="예보 발표일 YYYY-MM-DD. 비우면 직전 날짜",
        )
    },
    tags=["nongdam", "silver", "weather", "spark"],
)
def daily_weather_silver_processing():
    @task
    def resolve_paths():
        context = get_current_context()
        requested = context["params"].get("run_date", "").strip()
        if requested:
            issue_date = date.fromisoformat(requested)
        else:
            interval_end = context["data_interval_end"].in_timezone(SEOUL_TIMEZONE)
            issue_date = interval_end.date() - timedelta(days=1)
        observation_date = issue_date - timedelta(days=1)
        issue_compact = issue_date.strftime("%Y%m%d")
        root = hdfs_root()
        reference_root = f"{root}/reference/domain"
        quality_root = RUNTIME_QUALITY_ROOT / "silver" / "weather"
        return {
            "issue_date": issue_date.isoformat(),
            "observation_date": observation_date.isoformat(),
            "asos_bronze": f"{root}/bronze/weather/asos/date={observation_date}",
            "short_d12_bronze": (
                f"{root}/bronze/weather/short_forecast/issue={issue_compact}08"
            ),
            "short_d3_bronze": (
                f"{root}/bronze/weather/short_forecast/issue={issue_compact}23"
            ),
            "mid_bronze": (
                f"{root}/bronze/weather/mid_forecast/issue={issue_compact}06"
            ),
            "station_mapping": (f"{reference_root}/asos_station_region_mapping.csv"),
            "grid_mapping": f"{reference_root}/forecast_grid_mapping.csv",
            "mid_mapping": f"{reference_root}/mid_forecast_region_mapping.csv",
            "asos_silver": f"{root}/silver/weather/asos/date={observation_date}",
            "short_d12_silver": (
                f"{root}/silver/weather/short_forecast/issue={issue_compact}08"
            ),
            "short_d3_silver": (
                f"{root}/silver/weather/short_forecast/issue={issue_compact}23"
            ),
            "mid_silver": (
                f"{root}/silver/weather/mid_forecast/issue={issue_compact}06"
            ),
            "quality_hdfs_root": f"{root}/quality/silver/weather",
            "run_manifest_path": (
                f"{root}/quality/silver/weather/run_date={issue_date}/"
                "_pipeline_manifest.json"
            ),
            "quality_local_root": str(quality_root / f"run_date={issue_date}"),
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
        components = {
            name: (paths[f"{name}_bronze"], expected)
            for name, expected in EXPECTED_BRONZE_FILE_COUNTS.items()
        }
        bronze_counts = {}
        for name, (bronze_path, expected_minimum) in components.items():
            manifest_path = f"{bronze_path}/_upload_manifest.json"
            manifest = json.loads(client.open_bytes(manifest_path).decode("utf-8"))
            if not matches_manifest_destination(
                manifest.get("destination"), bronze_path
            ):
                raise RuntimeError(f"{name} Bronze manifest 목적지가 다릅니다.")
            file_count = int(manifest.get("file_count", 0))
            if file_count < expected_minimum:
                raise RuntimeError(
                    f"{name} Bronze 파일 부족: {file_count} < {expected_minimum}"
                )
            bronze_counts[name] = file_count

        for reference_path in (
            paths["station_mapping"],
            paths["grid_mapping"],
            paths["mid_mapping"],
        ):
            if not client.open_bytes(reference_path):
                raise RuntimeError(
                    f"날씨 Silver 기준 파일이 비었습니다: {reference_path}"
                )
        return {**paths, "bronze_file_counts": bronze_counts}

    @task
    def build_component(component, paths):
        report_path = Path(paths["quality_local_root"]) / component / "validation.json"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        issue_date = paths["issue_date"]
        if component == "asos":
            run_spark_job(
                "build_asos_silver.py",
                "--input",
                hdfs_uri(paths["asos_bronze"]),
                "--station-mapping",
                hdfs_uri(paths["station_mapping"]),
                "--output",
                hdfs_uri(paths["asos_silver"]),
                "--report",
                report_path,
                "--mode",
                "overwrite",
            )
            silver_path = paths["asos_silver"]
        elif component in {"short_d12", "short_d3"}:
            is_d3 = component == "short_d3"
            source_key = "short_d3_bronze" if is_d3 else "short_d12_bronze"
            output_key = "short_d3_silver" if is_d3 else "short_d12_silver"
            horizons = ("3",) if is_d3 else ("1", "2")
            run_spark_job(
                "build_short_forecast_daily_grid_silver.py",
                "--input",
                hdfs_uri(paths[source_key]),
                "--grid-mapping",
                hdfs_uri(paths["grid_mapping"]),
                "--start-date",
                issue_date,
                "--end-date",
                issue_date,
                "--expected-horizons",
                *horizons,
                "--output",
                hdfs_uri(paths[output_key]),
                "--report",
                report_path,
                "--mode",
                "overwrite",
            )
            silver_path = paths[output_key]
        elif component == "mid":
            run_spark_job(
                "build_mid_forecast_regional_silver.py",
                "--input",
                hdfs_uri(paths["mid_bronze"]),
                "--region-mapping",
                hdfs_uri(paths["mid_mapping"]),
                "--start-date",
                issue_date,
                "--end-date",
                issue_date,
                "--output",
                hdfs_uri(paths["mid_silver"]),
                "--report",
                report_path,
                "--mode",
                "overwrite",
            )
            silver_path = paths["mid_silver"]
        else:
            raise ValueError(f"지원하지 않는 날씨 Silver 구성요소: {component}")

        report = json.loads(report_path.read_text(encoding="utf-8"))
        if report.get("status") != "PASS":
            raise RuntimeError(f"{component} Silver 품질검사 실패: {report}")
        return {
            "component": component,
            "silver_path": silver_path,
            "report_path": str(report_path),
            "row_count": report.get("row_count"),
            "issue_date": issue_date,
        }

    @task
    def finalize_component(result, paths):
        from mvp_pipeline.hdfs_storage import (
            WebHdfsClient,
            hdfs_settings_from_env,
            publish_path,
        )

        settings = hdfs_settings_from_env()
        client = WebHdfsClient(settings["base_url"], user=settings["user"])
        quality_path = (
            f"{paths['quality_hdfs_root']}/{result['component']}/"
            f"run_date={result['issue_date']}"
        )
        quality_manifest = publish_path(
            result["report_path"],
            quality_path,
            client=client,
            hdfs_root=settings["hdfs_root"],
        )
        completion = {
            "status": "PASS",
            "schema_version": "weather_silver_component_manifest_v1",
            "component": result["component"],
            "issue_date": result["issue_date"],
            "silver_path": result["silver_path"],
            "quality_path": quality_manifest["destination"],
            "row_count": result["row_count"],
            "completed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        client.create_bytes(
            f"{result['silver_path']}/_pipeline_manifest.json",
            json.dumps(completion, ensure_ascii=False, indent=2).encode("utf-8"),
            overwrite=True,
        )
        return completion

    @task
    def finalize_run(paths, *components):
        from mvp_pipeline.hdfs_storage import (
            WebHdfsClient,
            hdfs_settings_from_env,
        )

        if {row["component"] for row in components} != {
            "asos",
            "short_d12",
            "short_d3",
            "mid",
        }:
            raise RuntimeError("날씨 Silver 완료 구성요소가 일치하지 않습니다.")
        completion = {
            "status": "PASS",
            "schema_version": "weather_silver_run_manifest_v1",
            "issue_date": paths["issue_date"],
            "observation_date": paths["observation_date"],
            "components": list(components),
            "completed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        settings = hdfs_settings_from_env()
        client = WebHdfsClient(settings["base_url"], user=settings["user"])
        parent = str(PurePosixPath(paths["run_manifest_path"]).parent)
        client.mkdirs(parent)
        client.create_bytes(
            paths["run_manifest_path"],
            json.dumps(completion, ensure_ascii=False, indent=2).encode("utf-8"),
            overwrite=True,
        )
        return completion

    paths = resolve_paths()
    checked = validate_hdfs_inputs(paths)
    completed = []
    for component in ("asos", "short_d12", "short_d3", "mid"):
        built = build_component.override(task_id=f"build_{component}")(
            component, checked
        )
        completed.append(
            finalize_component.override(task_id=f"finalize_{component}")(built, checked)
        )
    finalize_run(checked, *completed)


daily_weather_silver_processing()
