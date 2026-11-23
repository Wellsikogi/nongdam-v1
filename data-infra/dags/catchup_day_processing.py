"""한 예보 발행일의 누락 Bronze와 일별 Silver·Gold를 안전하게 복구한다."""

import os
from datetime import date, timedelta
from pathlib import Path

import pendulum
from airflow.providers.standard.operators.empty import EmptyOperator
from airflow.providers.standard.operators.trigger_dagrun import TriggerDagRunOperator
from airflow.sdk import Param, dag, get_current_context, task
from airflow.utils.trigger_rule import TriggerRule

from mvp_pipeline.auction_calendar import is_auction_trading_day
from mvp_pipeline.price_calendar import is_price_survey_day
from mvp_pipeline.price_source_availability import (
    has_operational_price_rows,
    inspect_operational_price_rows,
    record_no_operational_price,
)

SEOUL_TIMEZONE = "Asia/Seoul"
TRIGGER_POKE_INTERVAL_SECONDS = int(
    os.getenv("AIRFLOW_TRIGGER_POKE_INTERVAL_SECONDS", "10")
)
PARALLEL_DATES = int(os.getenv("CATCHUP_PARALLEL_DATES", "1"))


def catchup_paths(issue_date, root):
    issue_date = date.fromisoformat(str(issue_date))
    observation_date = issue_date - timedelta(days=1)
    compact = issue_date.strftime("%Y%m%d")
    daily_bronze_manifests = [
        f"{root}/bronze/weather/asos/date={observation_date}/_upload_manifest.json",
        (
            f"{root}/bronze/weather/short_forecast/issue={compact}08"
            "/_upload_manifest.json"
        ),
        (f"{root}/bronze/weather/mid_forecast/issue={compact}06/_upload_manifest.json"),
    ]
    auction_trading_day = is_auction_trading_day(observation_date)
    if auction_trading_day:
        daily_bronze_manifests.insert(
            0,
            (
                f"{root}/bronze/auction/year={observation_date:%Y}"
                f"/month={observation_date:%m}/date={observation_date}"
                "/_upload_manifest.json"
            ),
        )
    price_survey_day = is_price_survey_day(observation_date)
    if price_survey_day:
        daily_bronze_manifests.insert(
            0,
            f"{root}/bronze/prices/date={observation_date}/_upload_manifest.json",
        )
    return {
        "issue_date": issue_date.isoformat(),
        "observation_date": observation_date.isoformat(),
        "auction_trading_day": auction_trading_day,
        "price_survey_day": price_survey_day,
        "daily_bronze_manifests": daily_bronze_manifests,
        "d3_bronze_manifest": (
            f"{root}/bronze/weather/short_forecast/issue={compact}23"
            "/_upload_manifest.json"
        ),
        "auction_final_manifest": (
            f"{root}/silver/auction_trades/date={observation_date}"
            "/_pipeline_manifest.json"
        ),
        "price_final_manifest": (
            f"{root}/gold/price_daily/date={observation_date}/_pipeline_manifest.json"
        ),
        "weather_final_manifests": [
            (
                f"{root}/gold/weather/observed/date={observation_date}"
                "/_pipeline_manifest.json"
            ),
            (f"{root}/gold/weather/forecast/issue={compact}/_pipeline_manifest.json"),
        ],
    }


def bronze_branch_targets(client, paths):
    targets = []
    if not all(client.exists(path) for path in paths["daily_bronze_manifests"]):
        targets.append("collect_daily_bronze")
    if not client.exists(paths["d3_bronze_manifest"]):
        targets.append("collect_d3_bronze")
    return targets or ["bronze_already_complete"]


def processing_branch_target(client, manifests, run_task_id, skip_task_id):
    if isinstance(manifests, str):
        manifests = [manifests]
    return (
        skip_task_id if all(client.exists(path) for path in manifests) else run_task_id
    )


@dag(
    dag_id="nongdam_catchup_day_processing",
    description="하루 catch-up 수집 후 경매·가격·날씨 Silver/Gold를 순차 생성",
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
            description="예보 발행일 YYYY-MM-DD",
        )
    },
    tags=["nongdam", "catchup", "orchestration"],
)
def catchup_day_processing():
    @task
    def resolve_paths():
        from mvp_pipeline.hdfs_storage import hdfs_settings_from_env

        context = get_current_context()
        return catchup_paths(
            context["params"]["run_date"],
            hdfs_settings_from_env()["hdfs_root"].rstrip("/"),
        )

    @task.branch
    def choose_bronze_collection(paths):
        from mvp_pipeline.hdfs_storage import WebHdfsClient, hdfs_settings_from_env

        settings = hdfs_settings_from_env()
        client = WebHdfsClient(settings["base_url"], user=settings["user"])
        targets = bronze_branch_targets(client, paths)
        print("Bronze branch targets:", targets)
        return targets

    paths = resolve_paths()
    bronze_choice = choose_bronze_collection(paths)
    daily_bronze = TriggerDagRunOperator(
        task_id="collect_daily_bronze",
        trigger_dag_id="nongdam_daily_bronze_collection",
        conf={"run_date": "{{ params.run_date }}"},
        wait_for_completion=True,
        poke_interval=TRIGGER_POKE_INTERVAL_SECONDS,
        allowed_states=["success"],
        failed_states=["failed"],
    )
    d3_bronze = TriggerDagRunOperator(
        task_id="collect_d3_bronze",
        trigger_dag_id="nongdam_daily_short_forecast_d3_collection",
        conf={"run_date": "{{ params.run_date }}"},
        wait_for_completion=True,
        poke_interval=TRIGGER_POKE_INTERVAL_SECONDS,
        allowed_states=["success"],
        failed_states=["failed"],
    )
    bronze_complete = EmptyOperator(task_id="bronze_already_complete")
    bronze_join = EmptyOperator(
        task_id="bronze_ready",
        trigger_rule=TriggerRule.NONE_FAILED_MIN_ONE_SUCCESS,
    )
    bronze_choice >> [daily_bronze, d3_bronze, bronze_complete] >> bronze_join

    @task.branch
    def choose_auction_processing(paths):
        from mvp_pipeline.hdfs_storage import WebHdfsClient, hdfs_settings_from_env

        if not paths["auction_trading_day"]:
            return "auction_not_trading_day"
        settings = hdfs_settings_from_env()
        client = WebHdfsClient(settings["base_url"], user=settings["user"])
        return processing_branch_target(
            client,
            paths["auction_final_manifest"],
            "build_auction_silver",
            "auction_already_complete",
        )

    auction_choice = choose_auction_processing(paths)
    auction_silver = TriggerDagRunOperator(
        task_id="build_auction_silver",
        trigger_dag_id="nongdam_daily_silver_processing",
        conf={"run_date": "{{ macros.ds_add(params.run_date, -1) }}"},
        wait_for_completion=True,
        poke_interval=TRIGGER_POKE_INTERVAL_SECONDS,
        allowed_states=["success"],
        failed_states=["failed"],
    )
    auction_complete = EmptyOperator(task_id="auction_already_complete")
    auction_not_trading_day = EmptyOperator(task_id="auction_not_trading_day")
    auction_join = EmptyOperator(
        task_id="auction_ready",
        trigger_rule=TriggerRule.NONE_FAILED_MIN_ONE_SUCCESS,
    )
    bronze_join >> auction_choice
    (
        auction_choice
        >> [
            auction_silver,
            auction_complete,
            auction_not_trading_day,
        ]
        >> auction_join
    )

    @task.branch
    def choose_price_processing(paths):
        from mvp_pipeline.hdfs_storage import WebHdfsClient, hdfs_settings_from_env
        from mvp_pipeline.reference_data import load_operational_item_scope

        if not paths["price_survey_day"]:
            return "price_not_survey_day"
        settings = hdfs_settings_from_env()
        client = WebHdfsClient(settings["base_url"], user=settings["user"])
        day = paths["observation_date"]
        root = settings["hdfs_root"].rstrip("/")
        if client.exists(paths["price_final_manifest"]):
            return "price_already_complete"
        source = f"{root}/bronze/prices/date={day}/prices.json"
        summary = inspect_operational_price_rows(
            client.open_bytes(source),
            load_operational_item_scope(
                Path("/opt/airflow/config/operational_item_scope.csv")
            ),
            day,
        )
        if not has_operational_price_rows(summary):
            marker = record_no_operational_price(client, root, summary)
            print(f"대상 농산물 가격 미조사일: {day}; 진단: {marker}")
            return "price_not_survey_day"
        return "build_price_silver"

    price_choice = choose_price_processing(paths)
    price_silver = TriggerDagRunOperator(
        task_id="build_price_silver",
        trigger_dag_id="nongdam_daily_price_silver_processing",
        conf={"run_date": "{{ macros.ds_add(params.run_date, -1) }}"},
        wait_for_completion=True,
        poke_interval=TRIGGER_POKE_INTERVAL_SECONDS,
        allowed_states=["success"],
        failed_states=["failed"],
    )
    price_gold = TriggerDagRunOperator(
        task_id="build_price_gold",
        trigger_dag_id="nongdam_daily_price_gold_processing",
        conf={"run_date": "{{ macros.ds_add(params.run_date, -1) }}"},
        wait_for_completion=True,
        poke_interval=TRIGGER_POKE_INTERVAL_SECONDS,
        allowed_states=["success"],
        failed_states=["failed"],
    )
    price_complete = EmptyOperator(task_id="price_already_complete")
    price_not_survey_day = EmptyOperator(task_id="price_not_survey_day")
    price_join = EmptyOperator(
        task_id="price_ready",
        trigger_rule=TriggerRule.NONE_FAILED_MIN_ONE_SUCCESS,
    )
    auction_join >> price_choice
    price_choice >> price_silver >> price_gold >> price_join
    price_choice >> [price_complete, price_not_survey_day] >> price_join

    @task.branch
    def choose_weather_processing(paths):
        from mvp_pipeline.hdfs_storage import WebHdfsClient, hdfs_settings_from_env

        settings = hdfs_settings_from_env()
        client = WebHdfsClient(settings["base_url"], user=settings["user"])
        return processing_branch_target(
            client,
            paths["weather_final_manifests"],
            "build_weather_silver",
            "weather_already_complete",
        )

    weather_choice = choose_weather_processing(paths)
    weather_silver = TriggerDagRunOperator(
        task_id="build_weather_silver",
        trigger_dag_id="nongdam_daily_weather_silver_processing",
        conf={"run_date": "{{ params.run_date }}"},
        wait_for_completion=True,
        poke_interval=TRIGGER_POKE_INTERVAL_SECONDS,
        allowed_states=["success"],
        failed_states=["failed"],
    )
    observed_gold = TriggerDagRunOperator(
        task_id="build_observed_weather_gold",
        trigger_dag_id="nongdam_daily_observed_weather_gold_processing",
        conf={"run_date": "{{ macros.ds_add(params.run_date, -1) }}"},
        wait_for_completion=True,
        poke_interval=TRIGGER_POKE_INTERVAL_SECONDS,
        allowed_states=["success"],
        failed_states=["failed"],
    )
    forecast_gold = TriggerDagRunOperator(
        task_id="build_weather_forecast_gold",
        trigger_dag_id="nongdam_daily_weather_forecast_gold_processing",
        conf={"run_date": "{{ params.run_date }}"},
        wait_for_completion=True,
        poke_interval=TRIGGER_POKE_INTERVAL_SECONDS,
        allowed_states=["success"],
        failed_states=["failed"],
    )
    weather_complete = EmptyOperator(task_id="weather_already_complete")
    weather_join = EmptyOperator(
        task_id="weather_ready",
        trigger_rule=TriggerRule.NONE_FAILED_MIN_ONE_SUCCESS,
    )
    price_join >> weather_choice
    weather_choice >> weather_silver >> [observed_gold, forecast_gold] >> weather_join
    weather_choice >> weather_complete >> weather_join


catchup_day_processing()
