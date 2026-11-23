"""한 발표일의 날씨 Silver와 두 Gold DAG를 순서대로 실행한다."""

import os

import pendulum
from airflow.providers.standard.operators.trigger_dagrun import TriggerDagRunOperator
from airflow.sdk import Param, dag

SEOUL_TIMEZONE = "Asia/Seoul"
TRIGGER_POKE_INTERVAL_SECONDS = int(
    os.getenv("AIRFLOW_TRIGGER_POKE_INTERVAL_SECONDS", "10")
)
PARALLEL_DATES = int(os.getenv("WEATHER_BACKFILL_PARALLEL_DATES", "2"))


@dag(
    dag_id="nongdam_weather_backfill_day_processing",
    description="한 날짜의 날씨 Silver 이후 관측·예보 Gold를 실행",
    schedule=None,
    start_date=pendulum.datetime(2026, 9, 1, tz=SEOUL_TIMEZONE),
    catchup=False,
    max_active_runs=PARALLEL_DATES,
    max_active_tasks=2,
    default_args={"retries": 0},
    params={
        "run_date": Param(
            type="string",
            pattern=r"^\d{4}-\d{2}-\d{2}$",
            description="예보 발표일 YYYY-MM-DD",
        )
    },
    tags=["nongdam", "backfill", "weather", "orchestration"],
)
def weather_backfill_day_processing():
    silver = TriggerDagRunOperator(
        task_id="build_weather_silver",
        trigger_dag_id="nongdam_daily_weather_silver_processing",
        conf={"run_date": "{{ params.run_date }}"},
        wait_for_completion=True,
        poke_interval=TRIGGER_POKE_INTERVAL_SECONDS,
        allowed_states=["success"],
        failed_states=["failed"],
    )
    observed = TriggerDagRunOperator(
        task_id="build_observed_gold",
        trigger_dag_id="nongdam_daily_observed_weather_gold_processing",
        conf={"run_date": "{{ macros.ds_add(params.run_date, -1) }}"},
        wait_for_completion=True,
        poke_interval=TRIGGER_POKE_INTERVAL_SECONDS,
        allowed_states=["success"],
        failed_states=["failed"],
    )
    forecast = TriggerDagRunOperator(
        task_id="build_forecast_gold",
        trigger_dag_id="nongdam_daily_weather_forecast_gold_processing",
        conf={"run_date": "{{ params.run_date }}"},
        wait_for_completion=True,
        poke_interval=TRIGGER_POKE_INTERVAL_SECONDS,
        allowed_states=["success"],
        failed_states=["failed"],
    )
    silver >> [observed, forecast]


weather_backfill_day_processing()
