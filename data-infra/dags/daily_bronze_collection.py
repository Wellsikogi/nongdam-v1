"""일일 API 원본을 검증한 뒤 HDFS Bronze에 발행하는 Airflow DAG."""

import os
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import pendulum
from airflow.providers.standard.operators.empty import EmptyOperator
from airflow.providers.standard.operators.trigger_dagrun import TriggerDagRunOperator
from airflow.sdk import Param, dag, get_current_context, task
from airflow.utils.trigger_rule import TriggerRule

from mvp_pipeline.auction_calendar import is_auction_trading_day
from mvp_pipeline.price_calendar import is_price_survey_day

AIRFLOW_ROOT = Path("/opt/airflow")
RUNTIME_ROOT = AIRFLOW_ROOT / "data" / "runtime" / "bronze"
REFERENCE_ROOT = AIRFLOW_ROOT / "reference"
CONFIG_ROOT = AIRFLOW_ROOT / "config"
SEOUL_TIMEZONE = "Asia/Seoul"


def run_module(module, *arguments):
    command = [sys.executable, "-m", module, *map(str, arguments)]
    subprocess.run(command, cwd=AIRFLOW_ROOT, check=True)


def hdfs_root():
    return os.getenv("HDFS_ROOT", "/nongdam/dev").rstrip("/")


def short_forecast_d12_arguments(issue_date_compact, issue_hour, output_root):
    """08시 일일 수집은 계약상 D+1~D+2만 요청한다."""
    return (
        "--start-date",
        issue_date_compact,
        "--end-date",
        issue_date_compact,
        "--issue-hour",
        str(issue_hour),
        "--horizons",
        "1",
        "2",
        "--request-interval",
        os.getenv("FORECAST_REQUEST_INTERVAL", "0.30"),
        "--repair-incomplete-artifacts",
        "--output-root",
        str(output_root),
    )


def price_collection_branch(dates):
    if is_price_survey_day(dates["observation_date"]):
        return "collect_prices"
    return "price_not_survey_day"


def auction_collection_branch(dates):
    if is_auction_trading_day(dates["observation_date"]):
        return "collect_auction"
    return "auction_not_trading_day"


def daily_bronze_collection(collection_kind):
    @task
    def price_processing_conf(dates):
        return [{"run_date": dates["observation_date"]}]

    @task
    def validate_collection_scope():
        from mvp_pipeline.reference_data import (
            load_auction_collection_scope,
            load_auction_variety_policy,
            load_operational_item_scope,
        )

        item_config = CONFIG_ROOT / "operational_item_scope.csv"
        auction_config = CONFIG_ROOT / "auction_collection_scope.csv"
        items = load_operational_item_scope(item_config)
        collections = load_auction_collection_scope(
            auction_config,
            item_scope_path=item_config,
        )
        policies = load_auction_variety_policy(
            CONFIG_ROOT / "auction_variety_policy.csv",
            collection_scope_path=auction_config,
            item_scope_path=item_config,
        )
        return {
            "active_item_count": len(items),
            "active_auction_collection_count": len(collections),
            "auction_variety_policy_count": len(policies),
        }

    @task
    def resolve_dates():
        context = get_current_context()
        requested = context["params"].get("run_date", "").strip()
        if requested:
            run_date = date.fromisoformat(requested)
        else:
            interval_end = context["data_interval_end"].in_timezone(SEOUL_TIMEZONE)
            run_date = interval_end.date()
        observation_date = run_date - timedelta(days=1)
        return {
            "run_date": run_date.isoformat(),
            "run_date_compact": run_date.strftime("%Y%m%d"),
            "observation_date": observation_date.isoformat(),
            "observation_date_compact": observation_date.strftime("%Y%m%d"),
        }

    @task
    def collect_prices(dates):
        day = dates["observation_date_compact"]
        output = (
            RUNTIME_ROOT
            / "prices"
            / f"date={dates['observation_date']}"
            / "prices.json"
        )
        run_module(
            "mvp_pipeline.collect_prices",
            "--start-date",
            day,
            "--end-date",
            day,
            "--operational-item-config",
            CONFIG_ROOT / "operational_item_scope.csv",
            "--output",
            output,
        )
        return {
            "source": str(output),
            "destination": f"{hdfs_root()}/bronze/prices/date={dates['observation_date']}",
        }

    @task.branch
    def choose_price_collection(dates):
        return price_collection_branch(dates)

    @task.branch
    def choose_auction_collection(dates):
        return auction_collection_branch(dates)

    @task
    def collect_auction(dates):
        day = dates["observation_date"]
        output_root = RUNTIME_ROOT / "auction"
        run_module(
            "mvp_pipeline.collect_auction_month",
            "--start-date",
            day,
            "--end-date",
            day,
            "--collection-config",
            CONFIG_ROOT / "auction_collection_scope.csv",
            "--operational-item-config",
            CONFIG_ROOT / "operational_item_scope.csv",
            "--request-interval",
            os.getenv("AUCTION_REQUEST_INTERVAL", "0.20"),
            "--output-root",
            output_root,
        )
        year, month, _ = day.split("-")
        source = output_root / f"year={year}" / f"month={month}" / f"date={day}"
        bundled = (
            RUNTIME_ROOT
            / "auction_bundled"
            / f"year={year}"
            / f"month={month}"
            / f"date={day}"
        )
        report = (
            AIRFLOW_ROOT
            / "data"
            / "runtime"
            / "quality"
            / "auction_bundle"
            / f"date={day}"
            / "bundle_report.json"
        )
        run_module(
            "mvp_pipeline.bundle_auction_bronze",
            "--source",
            source,
            "--output",
            bundled,
            "--report",
            report,
            "--market-config",
            CONFIG_ROOT / "auction_market_master.csv",
            "--collection-config",
            CONFIG_ROOT / "auction_collection_scope.csv",
            "--operational-item-config",
            CONFIG_ROOT / "operational_item_scope.csv",
        )
        return {
            "source": str(bundled),
            "destination": f"{hdfs_root()}/bronze/auction/year={year}/month={month}/date={day}",
            "quality_source": str(report),
            "quality_destination": f"{hdfs_root()}/quality/bronze/auction/date={day}",
        }

    @task
    def collect_asos(dates):
        day = dates["observation_date_compact"]
        output = RUNTIME_ROOT / "weather" / "asos" / f"date={dates['observation_date']}"
        report = (
            AIRFLOW_ROOT
            / "data"
            / "runtime"
            / "quality"
            / "weather"
            / "asos"
            / f"date={dates['observation_date']}"
            / "validation.json"
        )
        run_module(
            "mvp_pipeline.collect_asos_history",
            "--start-date",
            day,
            "--end-date",
            day,
            "--station-selection",
            REFERENCE_ROOT / "asos_station_selection.csv",
            "--output-root",
            output,
            "--validation-report",
            report,
        )
        return {
            "source": str(output),
            "destination": f"{hdfs_root()}/bronze/weather/asos/date={dates['observation_date']}",
            "quality_source": str(report),
            "quality_destination": f"{hdfs_root()}/quality/weather/asos/date={dates['observation_date']}",
        }

    @task
    def collect_short_forecast(dates):
        issue_date = dates["run_date_compact"]
        issue_hour = os.getenv("SHORT_FORECAST_ISSUE_HOUR", "8")
        output_root = RUNTIME_ROOT / "weather" / "short_forecast_grid"
        run_module(
            "mvp_pipeline.collect_short_forecast_grid_history",
            *short_forecast_d12_arguments(issue_date, issue_hour, output_root),
        )
        issue = f"{issue_date}{int(issue_hour):02d}"
        return {
            "source": str(output_root / f"issue={issue}"),
            "destination": f"{hdfs_root()}/bronze/weather/short_forecast/issue={issue}",
        }

    @task
    def collect_mid_forecast(dates):
        issue_date = dates["run_date_compact"]
        issue_hour = os.getenv("MID_FORECAST_ISSUE_HOUR", "6")
        output_root = RUNTIME_ROOT / "weather" / "mid_forecast"
        run_module(
            "mvp_pipeline.collect_mid_forecast_history",
            "--start-date",
            issue_date,
            "--end-date",
            issue_date,
            "--issue-hour",
            issue_hour,
            "--request-interval",
            os.getenv("MID_FORECAST_REQUEST_INTERVAL", "0.30"),
            "--output-root",
            output_root,
        )
        issue = f"{issue_date}{int(issue_hour):02d}"
        return {
            "source": str(output_root / f"issue={issue}"),
            "destination": f"{hdfs_root()}/bronze/weather/mid_forecast/issue={issue}",
        }

    @task
    def publish_to_hdfs(artifact):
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
        result = {
            "destination": manifest["destination"],
            "file_count": manifest["file_count"],
            "total_bytes": manifest["total_bytes"],
            "verified_file_count": manifest["verified_file_count"],
        }
        if artifact.get("quality_source"):
            quality_manifest = publish_path(
                artifact["quality_source"],
                artifact["quality_destination"],
                client=client,
                hdfs_root=settings["hdfs_root"],
                verify_upload=verify_upload,
            )
            result["quality_destination"] = quality_manifest["destination"]
            result["quality_file_count"] = quality_manifest["file_count"]
        return result

    dates = resolve_dates()
    if collection_kind in {"all", "market"}:
        collection_scope = validate_collection_scope()
        price_choice = choose_price_collection(dates)
        price_raw = collect_prices(dates)
        price_hdfs = publish_to_hdfs.override(task_id="publish_prices")(price_raw)
        price_not_survey_day = EmptyOperator(task_id="price_not_survey_day")
        price_ready = EmptyOperator(
            task_id="price_ready",
            trigger_rule=TriggerRule.NONE_FAILED_MIN_ONE_SUCCESS,
        )
        auction_choice = choose_auction_collection(dates)
        auction_raw = collect_auction(dates)
        auction_hdfs = publish_to_hdfs.override(task_id="publish_auction")(auction_raw)
        auction_not_trading_day = EmptyOperator(task_id="auction_not_trading_day")
        auction_ready = EmptyOperator(
            task_id="auction_ready",
            trigger_rule=TriggerRule.NONE_FAILED_MIN_ONE_SUCCESS,
        )
        collection_scope >> [price_choice, auction_choice]
        price_choice >> price_raw >> price_hdfs >> price_ready
        price_choice >> price_not_survey_day >> price_ready
        price_ready >> auction_choice
        auction_choice >> auction_raw >> auction_hdfs >> auction_ready
        auction_choice >> auction_not_trading_day >> auction_ready

        if collection_kind == "market":
            # 시간표만으로 Silver/Gold를 시작하면 Bronze 지연 시 선행 데이터가
            # 없어서 실패한다. 같은 날짜의 완료된 원본을 기준으로 순서대로 실행한다.
            processing_conf = price_processing_conf(dates)
            silver = TriggerDagRunOperator.partial(
                task_id="build_price_silver",
                trigger_dag_id="nongdam_daily_price_silver_processing",
                wait_for_completion=True,
                poke_interval=int(
                    os.getenv("AIRFLOW_TRIGGER_POKE_INTERVAL_SECONDS", "10")
                ),
                allowed_states=["success"],
                failed_states=["failed"],
            ).expand(conf=processing_conf)
            gold = TriggerDagRunOperator.partial(
                task_id="build_price_gold",
                trigger_dag_id="nongdam_daily_price_gold_processing",
                wait_for_completion=True,
                poke_interval=int(
                    os.getenv("AIRFLOW_TRIGGER_POKE_INTERVAL_SECONDS", "10")
                ),
                allowed_states=["success"],
                failed_states=["failed"],
            ).expand(conf=processing_conf)
            price_hdfs >> silver >> gold

    if collection_kind in {"all", "weather"}:
        asos_raw = collect_asos(dates)
        publish_to_hdfs.override(task_id="publish_asos")(asos_raw)
        short_raw = collect_short_forecast(dates)
        short_hdfs = publish_to_hdfs.override(task_id="publish_short_forecast")(
            short_raw
        )
        mid_raw = collect_mid_forecast(dates)
        publish_to_hdfs.override(task_id="publish_mid_forecast")(mid_raw)
        short_hdfs >> mid_raw
        if collection_kind == "all":
            collection_scope >> [asos_raw, short_raw, mid_raw]
            auction_ready >> asos_raw


def build_daily_bronze_collection(*, dag_id, description, schedule, collection_kind):
    """수동 전체 수집과 새벽 시장·오후 기상 수집을 같은 로직으로 구성한다."""

    @dag(
        dag_id=dag_id,
        description=description,
        schedule=schedule,
        start_date=pendulum.datetime(2026, 9, 1, tz=SEOUL_TIMEZONE),
        catchup=False,
        max_active_runs=int(os.getenv("DAILY_BRONZE_MAX_ACTIVE_RUNS", "1")),
        max_active_tasks=int(os.getenv("DAILY_BRONZE_MAX_ACTIVE_TASKS", "2")),
        default_args={"retries": 2, "retry_delay": timedelta(minutes=10)},
        params={
            "run_date": Param(
                "",
                type="string",
                pattern=r"^$|^\d{4}-\d{2}-\d{2}$",
                description="비우면 배치 실행일, 수동 재실행은 YYYY-MM-DD",
            )
        },
        tags=["nongdam", "bronze", "daily"],
    )
    def scheduled_collection():
        daily_bronze_collection(collection_kind)

    return scheduled_collection()


manual_bronze_collection = build_daily_bronze_collection(
    dag_id="nongdam_daily_bronze_collection",
    description="수동 복구용 가격·경매·관측·예보 원본 전체 수집",
    schedule=None,
    collection_kind="all",
)
market_bronze_collection = build_daily_bronze_collection(
    dag_id="nongdam_daily_market_bronze_collection",
    description="전날 가격·경매 원본 새벽 수집",
    schedule=os.getenv("DAILY_MARKET_BRONZE_CRON", "30 5 * * *"),
    collection_kind="market",
)
weather_bronze_collection = build_daily_bronze_collection(
    dag_id="nongdam_daily_weather_bronze_collection",
    description="전날 ASOS와 당일 예보 원본 오후 수집",
    schedule=os.getenv("DAILY_WEATHER_BRONZE_CRON", "30 18 * * *"),
    collection_kind="weather",
)
