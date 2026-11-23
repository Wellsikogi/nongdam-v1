"""HDFS Bronze가 완성된 날씨 날짜를 제한된 묶음으로 처리한다."""

import os
from datetime import date, timedelta

import pendulum
from airflow.providers.standard.operators.trigger_dagrun import TriggerDagRunOperator
from airflow.sdk import Param, dag, get_current_context, task

SEOUL_TIMEZONE = "Asia/Seoul"
DAY_DAG_ID = "nongdam_weather_backfill_day_processing"
TRIGGER_POKE_INTERVAL_SECONDS = int(
    os.getenv("AIRFLOW_TRIGGER_POKE_INTERVAL_SECONDS", "10")
)
PARALLEL_DATES = int(os.getenv("WEATHER_BACKFILL_PARALLEL_DATES", "2"))


def parse_date(value):
    try:
        return date.fromisoformat(str(value).strip())
    except ValueError as error:
        raise ValueError(f"날짜는 YYYY-MM-DD 형식이어야 합니다: {value!r}") from error


def iter_dates(start, end):
    if start > end:
        raise ValueError("start_date는 end_date보다 늦을 수 없습니다.")
    current = start
    while current <= end:
        yield current
        current += timedelta(days=1)


def day_paths(issue_date, root):
    observation_date = issue_date - timedelta(days=1)
    compact = issue_date.strftime("%Y%m%d")
    return {
        "issue_date": issue_date.isoformat(),
        "observation_date": observation_date.isoformat(),
        "bronze_manifests": [
            f"{root}/bronze/weather/asos/date={observation_date}/_upload_manifest.json",
            f"{root}/bronze/weather/short_forecast/issue={compact}08/_upload_manifest.json",
            f"{root}/bronze/weather/short_forecast/issue={compact}23/_upload_manifest.json",
            f"{root}/bronze/weather/mid_forecast/issue={compact}06/_upload_manifest.json",
        ],
        "gold_manifests": [
            f"{root}/gold/weather/observed/date={observation_date}/_pipeline_manifest.json",
            f"{root}/gold/weather/forecast/issue={compact}/_pipeline_manifest.json",
        ],
    }


def plan_dates(client, start, end, root, max_dates):
    if max_dates <= 0:
        raise ValueError("max_dates는 1 이상이어야 합니다.")
    ready = []
    status = {"completed": [], "ready": [], "pending_bronze": []}
    for issue_date in iter_dates(start, end):
        paths = day_paths(issue_date, root)
        if all(client.exists(path) for path in paths["gold_manifests"]):
            status["completed"].append(paths["issue_date"])
        elif all(client.exists(path) for path in paths["bronze_manifests"]):
            status["ready"].append(paths["issue_date"])
            if len(ready) < max_dates:
                ready.append({"run_date": paths["issue_date"]})
        else:
            status["pending_bronze"].append(paths["issue_date"])
    return ready, status


@dag(
    dag_id="nongdam_weather_backfill_coordinator",
    description="완성된 날씨 Bronze를 날짜별 Silver·Gold DAG로 제한 병렬 전달",
    schedule=None,
    start_date=pendulum.datetime(2026, 9, 1, tz=SEOUL_TIMEZONE),
    catchup=False,
    max_active_runs=1,
    max_active_tasks=PARALLEL_DATES,
    params={
        "start_date": Param(
            # ASOS 원본은 2023-08-01부터이므로 전날 관측과 결합 가능한
            # 첫 예보 발표일은 2023-08-02이다.
            os.getenv("WEATHER_BACKFILL_START_DATE", "2023-08-02"),
            type="string",
            pattern=r"^\d{4}-\d{2}-\d{2}$",
        ),
        "end_date": Param(
            os.getenv("WEATHER_BACKFILL_END_DATE", "2026-07-31"),
            type="string",
            pattern=r"^\d{4}-\d{2}-\d{2}$",
        ),
        "max_dates_per_run": Param(
            int(os.getenv("WEATHER_BACKFILL_MAX_DATES_PER_RUN", "7")),
            type="integer",
            minimum=1,
            maximum=31,
        ),
    },
    tags=["nongdam", "backfill", "weather", "coordinator"],
)
def weather_backfill_coordinator():
    @task
    def find_ready_dates():
        from mvp_pipeline.hdfs_storage import WebHdfsClient, hdfs_settings_from_env

        context = get_current_context()
        params = context["params"]
        settings = hdfs_settings_from_env()
        client = WebHdfsClient(settings["base_url"], user=settings["user"])
        ready, status = plan_dates(
            client,
            parse_date(params["start_date"]),
            parse_date(params["end_date"]),
            settings["hdfs_root"].rstrip("/"),
            int(params["max_dates_per_run"]),
        )
        print("selected ready dates:", [row["run_date"] for row in ready])
        print("all ready count:", len(status["ready"]))
        print("completed count:", len(status["completed"]))
        print("pending Bronze count:", len(status["pending_bronze"]))
        return ready

    TriggerDagRunOperator.partial(
        task_id="process_day",
        trigger_dag_id=DAY_DAG_ID,
        wait_for_completion=True,
        poke_interval=TRIGGER_POKE_INTERVAL_SECONDS,
        allowed_states=["success"],
        failed_states=["failed"],
        max_active_tis_per_dag=PARALLEL_DATES,
    ).expand(conf=find_ready_dates())


weather_backfill_coordinator()
