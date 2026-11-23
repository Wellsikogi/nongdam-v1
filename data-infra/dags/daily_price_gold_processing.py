"""일일 가격 Silver와 사전 계산된 과거 물량 가중치로 가격 Gold를 만든다."""

import json
import os
import shutil
import subprocess
from datetime import date, datetime, timedelta, timezone
from pathlib import Path, PurePosixPath

import pendulum
from airflow.exceptions import AirflowSkipException
from airflow.providers.standard.operators.trigger_dagrun import TriggerDagRunOperator
from airflow.sdk import Param, dag, get_current_context, task

from mvp_pipeline.price_calendar import is_price_survey_day
from mvp_pipeline.price_source_availability import no_operational_price_marker

AIRFLOW_ROOT = Path("/opt/airflow")
SPARK_JOB_ROOT = AIRFLOW_ROOT / "spark-jobs"
RUNTIME_ROOT = AIRFLOW_ROOT / "data" / "runtime"
ITEM_MASTER = AIRFLOW_ROOT / "config" / "operational_item_scope.csv"
SEOUL_TIMEZONE = "Asia/Seoul"
PRICE_SYNC_DAG_ID = "nongdam_daily_service_price_sync"
TRIGGER_POKE_INTERVAL_SECONDS = int(
    os.getenv("AIRFLOW_TRIGGER_POKE_INTERVAL_SECONDS", "10")
)


def hdfs_root():
    return os.getenv("HDFS_ROOT", "/nongdam/dev").rstrip("/")


def hdfs_uri(path):
    rpc_url = os.getenv("HDFS_RPC_URL", "hdfs://namenode:9000").rstrip("/")
    return f"{rpc_url}{PurePosixPath(path)}"


def daily_price_gold_paths(processing_date, root=None):
    day = date.fromisoformat(str(processing_date)).isoformat()
    year = day[:4]
    root = (root or hdfs_root()).rstrip("/")
    runtime = RUNTIME_ROOT / "price_gold" / f"date={day}"
    weight_name = f"price_weights_target_year={year}.csv"
    return {
        "processing_date": day,
        "target_year": int(year),
        "silver_path": f"{root}/silver/price_observations/date={day}",
        "silver_manifest": (
            f"{root}/silver/price_observations/date={day}/_pipeline_manifest.json"
        ),
        "retail_weight_hdfs": (
            f"{root}/reference/production/price_weights/retail/{weight_name}"
        ),
        "wholesale_weight_hdfs": (
            f"{root}/reference/production/price_weights/wholesale/{weight_name}"
        ),
        "retail_weight_local": str(runtime / "weights" / "retail" / weight_name),
        "wholesale_weight_local": str(runtime / "weights" / "wholesale" / weight_name),
        "gold_file": str(runtime / "gold" / f"price_daily_{day}.csv"),
        "gold_report": str(runtime / "quality" / "validation.json"),
        "gold_path": f"{root}/gold/price_daily/date={day}",
        "quality_path": f"{root}/quality/gold/price_daily/date={day}",
    }


def validate_price_silver_manifest(content, processing_date):
    manifest = json.loads(content.decode("utf-8"))
    if not str(manifest.get("status", "")).startswith("PASS"):
        raise RuntimeError("가격 Silver 완료 manifest가 PASS가 아닙니다.")
    if manifest.get("processing_date") != processing_date:
        raise RuntimeError("가격 Silver 완료 manifest 날짜가 다릅니다.")
    if not manifest.get("gold_ready"):
        raise RuntimeError("가격 Silver에 미해결 매핑이 있어 Gold를 만들 수 없습니다.")
    if int(manifest.get("output_row_count", 0)) <= 0:
        raise RuntimeError("가격 Silver 출력 행이 없습니다.")
    return manifest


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
    dag_id="nongdam_daily_price_gold_processing",
    description="일일 가격 Silver와 이전연도 경매물량 가중치로 활성 품목 가격 Gold 생성",
    schedule=None,
    start_date=pendulum.datetime(2026, 9, 1, tz=SEOUL_TIMEZONE),
    catchup=False,
    max_active_runs=int(os.getenv("DAILY_PRICE_GOLD_MAX_ACTIVE_RUNS", "1")),
    max_active_tasks=int(os.getenv("DAILY_PRICE_GOLD_MAX_ACTIVE_TASKS", "1")),
    default_args={"retries": 2, "retry_delay": timedelta(minutes=20)},
    params={
        "run_date": Param(
            "",
            type="string",
            pattern=r"^$|^\d{4}-\d{2}-\d{2}$",
            description="비우면 전날, 수동 재처리는 YYYY-MM-DD",
        )
    },
    tags=["nongdam", "gold", "price", "daily", "spark"],
)
def daily_price_gold_processing():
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
                f"가격 미조사 주말은 Gold 처리를 생략합니다: {processing_date}"
            )
        return daily_price_gold_paths(processing_date)

    @task
    def prepare_inputs(paths):
        from mvp_pipeline.hdfs_storage import WebHdfsClient, hdfs_settings_from_env

        settings = hdfs_settings_from_env()
        client = WebHdfsClient(settings["base_url"], user=settings["user"])
        marker = no_operational_price_marker(
            settings["hdfs_root"], paths["processing_date"]
        )
        if client.exists(marker):
            raise AirflowSkipException(
                f"대상 농산물 가격 미조사일로 Gold를 생략합니다: {marker}"
            )
        silver_manifest = validate_price_silver_manifest(
            client.open_bytes(paths["silver_manifest"]), paths["processing_date"]
        )
        for source_key, destination_key in (
            ("retail_weight_hdfs", "retail_weight_local"),
            ("wholesale_weight_hdfs", "wholesale_weight_local"),
        ):
            content = client.open_bytes(paths[source_key])
            if not content:
                raise RuntimeError(
                    f"가격 가중치 파일이 비었습니다: {paths[source_key]}"
                )
            destination = Path(paths[destination_key])
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(content)
        return {**paths, "silver_row_count": silver_manifest["output_row_count"]}

    @task
    def build_gold(paths):
        from mvp_pipeline.reference_data import load_operational_item_scope

        expected_item_count = len(load_operational_item_scope(ITEM_MASTER))
        gold_file = Path(paths["gold_file"])
        report_path = Path(paths["gold_report"])
        gold_file.parent.mkdir(parents=True, exist_ok=True)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        run_spark_job(
            "build_price_daily_gold.py",
            "--input",
            hdfs_uri(paths["silver_path"]),
            "--input-format",
            "parquet",
            "--item-master",
            ITEM_MASTER,
            "--retail-weights",
            paths["retail_weight_local"],
            "--wholesale-weights",
            paths["wholesale_weight_local"],
            "--start-date",
            paths["processing_date"],
            "--end-date",
            paths["processing_date"],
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
            paths["processing_date"],
            "--weight-mode",
            "PRIOR_YEARS_PRODUCTION",
            "--seasonal-item-codes",
            "STRAWBERRY",
        )
        report = json.loads(report_path.read_text(encoding="utf-8"))
        if report.get("status") != "PASS":
            raise RuntimeError("일일 가격 Gold 계약 검증에 실패했습니다.")
        if report.get("actual_row_count") != expected_item_count:
            raise RuntimeError(
                "일일 가격 Gold가 활성 운영 품목 수만큼 행을 만들지 못했습니다: "
                f"expected={expected_item_count}, "
                f"actual={report.get('actual_row_count')}"
            )
        return {
            **paths,
            "expected_item_count": expected_item_count,
            "gold_report_data": report,
        }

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
        gold = publish_path(
            paths["gold_file"],
            paths["gold_path"],
            client=client,
            hdfs_root=settings["hdfs_root"],
            verify_upload=verify,
        )
        quality = publish_path(
            paths["gold_report"],
            paths["quality_path"],
            client=client,
            hdfs_root=settings["hdfs_root"],
            verify_upload=verify,
        )
        report = paths["gold_report_data"]
        completion = {
            "status": "PASS",
            "schema_version": "price_daily_gold_pipeline_manifest_v1",
            "processing_date": paths["processing_date"],
            "target_year": paths["target_year"],
            "silver_path": paths["silver_path"],
            "silver_row_count": paths["silver_row_count"],
            "gold_path": gold["destination"],
            "gold_row_count": report["actual_row_count"],
            "item_count": paths["expected_item_count"],
            "quality_path": quality["destination"],
            "price_gold_version": report["price_gold_version"],
            "price_weight_mode": report["price_weight_mode"],
            "completed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        client.create_bytes(
            f"{paths['gold_path']}/_pipeline_manifest.json",
            json.dumps(completion, ensure_ascii=False, indent=2).encode("utf-8"),
            overwrite=True,
        )
        return completion

    @task
    def build_sync_conf(completion):
        """서비스 DB 동기화에 넘길 conf.

        매핑 태스크로 넘기는 이유는 예측 DAG 와 같다. TriggerDagRunOperator 의
        conf 를 템플릿 문자열로 만들면 불리언이 "False" 라는 비어 있지 않은
        문자열이 되어 참으로 해석된다. 파이썬 값 그대로 전달한다.
        """
        return [{"price_date": completion["processing_date"]}]

    paths = resolve_paths()
    prepared = prepare_inputs(paths)
    built = build_gold(prepared)
    completion = publish(built)

    # Gold 가 올라간 뒤에 곧바로 서비스 DB 로 넘긴다. 이 연결이 없어서 Gold 에는
    # 35일치가 쌓였는데 화면은 계속 0원이었다.
    TriggerDagRunOperator.partial(
        task_id="sync_to_service_db",
        trigger_dag_id=PRICE_SYNC_DAG_ID,
        wait_for_completion=True,
        poke_interval=TRIGGER_POKE_INTERVAL_SECONDS,
        allowed_states=["success"],
        failed_states=["failed"],
    ).expand(conf=build_sync_conf(completion))


daily_price_gold_processing()
