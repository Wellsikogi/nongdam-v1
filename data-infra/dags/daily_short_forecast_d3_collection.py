"""매일 23시 발표 단기예보 D+3 원본을 수집해 HDFS Bronze에 적재한다."""

import os
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import pendulum
from airflow.sdk import Param, dag, get_current_context, task

AIRFLOW_ROOT = Path("/opt/airflow")
RUNTIME_ROOT = AIRFLOW_ROOT / "data" / "runtime" / "bronze" / "weather"
SEOUL_TIMEZONE = "Asia/Seoul"


def hdfs_root():
    return os.getenv("HDFS_ROOT", "/nongdam/dev").rstrip("/")


def collection_arguments(issue_date_compact, output_root):
    return (
        "--start-date",
        issue_date_compact,
        "--end-date",
        issue_date_compact,
        "--issue-hour",
        "23",
        "--horizons",
        "3",
        "--request-interval",
        os.getenv("FORECAST_REQUEST_INTERVAL", "0.30"),
        "--repair-incomplete-artifacts",
        "--output-root",
        str(output_root),
    )


def run_module(module, *arguments):
    subprocess.run(
        [sys.executable, "-m", module, *map(str, arguments)],
        cwd=AIRFLOW_ROOT,
        check=True,
    )


@dag(
    dag_id="nongdam_daily_short_forecast_d3_collection",
    description="23시 단기예보 D+3 원본 수집·검증 및 HDFS Bronze 적재",
    schedule=os.getenv("DAILY_SHORT_FORECAST_D3_CRON", "30 23 * * *"),
    start_date=pendulum.datetime(2026, 9, 1, tz=SEOUL_TIMEZONE),
    catchup=False,
    max_active_runs=int(os.getenv("DAILY_D3_MAX_ACTIVE_RUNS", "1")),
    max_active_tasks=int(os.getenv("DAILY_D3_MAX_ACTIVE_TASKS", "1")),
    default_args={"retries": 3, "retry_delay": timedelta(minutes=20)},
    params={
        "run_date": Param(
            "",
            type="string",
            pattern=r"^$|^\d{4}-\d{2}-\d{2}$",
            description="비우면 실행일, 수동 재처리는 발표일 YYYY-MM-DD",
        )
    },
    tags=["nongdam", "bronze", "weather", "short-forecast", "d3"],
)
def daily_short_forecast_d3_collection():
    @task
    def resolve_issue():
        context = get_current_context()
        requested = context["params"].get("run_date", "").strip()
        if requested:
            issue_date = date.fromisoformat(requested)
        else:
            interval_end = context["data_interval_end"].in_timezone(SEOUL_TIMEZONE)
            issue_date = interval_end.date()
        return {
            "issue_date": issue_date.isoformat(),
            "issue_date_compact": issue_date.strftime("%Y%m%d"),
            "issue": f"{issue_date.strftime('%Y%m%d')}23",
        }

    @task
    def collect(issue):
        output_root = RUNTIME_ROOT / "short_forecast_grid"
        run_module(
            "mvp_pipeline.collect_short_forecast_grid_history",
            *collection_arguments(issue["issue_date_compact"], output_root),
        )
        source = output_root / f"issue={issue['issue']}"
        if not (source / "manifest.json").is_file():
            raise RuntimeError(f"23시 D+3 수집 manifest가 없습니다: {source}")
        return {
            **issue,
            "source": str(source),
            "destination": (
                f"{hdfs_root()}/bronze/weather/short_forecast/issue={issue['issue']}"
            ),
        }

    @task
    def publish(artifact):
        from mvp_pipeline.hdfs_storage import (
            WebHdfsClient,
            hdfs_settings_from_env,
            publish_path,
        )

        settings = hdfs_settings_from_env()
        client = WebHdfsClient(settings["base_url"], user=settings["user"])
        verify_upload = os.getenv("HDFS_VERIFY_UPLOAD", "false").strip().lower() in {
            "1",
            "true",
            "yes",
        }
        manifest = publish_path(
            artifact["source"],
            artifact["destination"],
            client=client,
            hdfs_root=settings["hdfs_root"],
            verify_upload=verify_upload,
        )
        return {
            "status": "PASS",
            "issue": artifact["issue"],
            "horizons": [3],
            "destination": manifest["destination"],
            "file_count": manifest["file_count"],
            "total_bytes": manifest["total_bytes"],
        }

    publish(collect(resolve_issue()))


daily_short_forecast_d3_collection()
