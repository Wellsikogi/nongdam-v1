"""백필 종료일과 운영 배치 시작일 사이의 누락 날짜를 순차 복구한다."""

import calendar
import os
from datetime import date, timedelta

import pendulum
from airflow.providers.standard.operators.trigger_dagrun import TriggerDagRunOperator
from airflow.sdk import Param, dag, get_current_context, task
from airflow.utils.trigger_rule import TriggerRule

from mvp_pipeline.auction_calendar import is_auction_trading_day
from mvp_pipeline.price_calendar import is_price_survey_day
from mvp_pipeline.price_source_availability import no_operational_price_marker

SEOUL_TIMEZONE = "Asia/Seoul"
DAY_DAG_ID = "nongdam_catchup_day_processing"
MONTHLY_SHIPMENT_DAG_ID = "nongdam_monthly_regional_shipment_gold_processing"
TRIGGER_POKE_INTERVAL_SECONDS = int(
    os.getenv("AIRFLOW_TRIGGER_POKE_INTERVAL_SECONDS", "10")
)
PARALLEL_DATES = int(os.getenv("CATCHUP_PARALLEL_DATES", "1"))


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


def resolve_end_date(value, today=None):
    configured = str(value or "").strip()
    if configured:
        return parse_date(configured)
    reference = today or pendulum.now(SEOUL_TIMEZONE).date()
    return reference - timedelta(days=1)


def catchup_day_paths(issue_date, root):
    observation_date = issue_date - timedelta(days=1)
    compact = issue_date.strftime("%Y%m%d")
    final_manifests = [
        f"{root}/gold/weather/observed/date={observation_date}/_pipeline_manifest.json",
        f"{root}/gold/weather/forecast/issue={compact}/_pipeline_manifest.json",
    ]
    if is_auction_trading_day(observation_date):
        final_manifests.insert(
            0,
            f"{root}/silver/auction_trades/date={observation_date}/_pipeline_manifest.json",
        )
    if is_price_survey_day(observation_date):
        final_manifests.insert(
            1,
            f"{root}/gold/price_daily/date={observation_date}/_pipeline_manifest.json",
        )
    return {
        "issue_date": issue_date.isoformat(),
        "observation_date": observation_date.isoformat(),
        "auction_trading_day": is_auction_trading_day(observation_date),
        "price_survey_day": is_price_survey_day(observation_date),
        "no_operational_price_marker": no_operational_price_marker(
            root, observation_date.isoformat()
        ),
        "price_gold_manifest": (
            f"{root}/gold/price_daily/date={observation_date}/_pipeline_manifest.json"
        ),
        "final_manifests": final_manifests,
    }


def plan_dates(client, start, end, root, max_dates):
    if max_dates <= 0:
        raise ValueError("max_dates는 1 이상이어야 합니다.")
    selected = []
    status = {"completed": [], "selected": [], "remaining": []}
    for issue_date in iter_dates(start, end):
        paths = catchup_day_paths(issue_date, root)
        final_manifests = paths["final_manifests"]
        if client.exists(paths["no_operational_price_marker"]):
            final_manifests = [
                path for path in final_manifests if path != paths["price_gold_manifest"]
            ]
        if all(client.exists(path) for path in final_manifests):
            status["completed"].append(paths["issue_date"])
        elif len(selected) < max_dates:
            status["selected"].append(paths["issue_date"])
            selected.append({"run_date": paths["issue_date"]})
        else:
            status["remaining"].append(paths["issue_date"])
    return selected, status


def iter_months(start, end):
    current = date(start.year, start.month, 1)
    last = date(end.year, end.month, 1)
    while current <= last:
        yield current.strftime("%Y-%m")
        if current.month == 12:
            current = date(current.year + 1, 1, 1)
        else:
            current = date(current.year, current.month + 1, 1)


def month_daily_silver_manifests(run_month, root):
    year, month = map(int, run_month.split("-"))
    last_day = calendar.monthrange(year, month)[1]
    return [
        (
            f"{root}/silver/auction_trades/date={year:04d}-{month:02d}-{day:02d}"
            "/_pipeline_manifest.json"
        )
        for day in range(1, last_day + 1)
        if is_auction_trading_day(date(year, month, day))
    ]


def shipment_gold_manifest(run_month, root):
    year, month = run_month.split("-")
    return (
        f"{root}/gold/regional_shipment_monthly/year={year}/month={month}"
        "/_pipeline_manifest.json"
    )


def plan_months(client, start_issue_date, end_issue_date, root):
    observation_start = start_issue_date - timedelta(days=1)
    observation_end = end_issue_date - timedelta(days=1)
    selected = []
    status = {"completed": [], "ready": [], "incomplete_daily_silver": []}
    for run_month in iter_months(observation_start, observation_end):
        gold_manifest = shipment_gold_manifest(run_month, root)
        if client.exists(gold_manifest):
            status["completed"].append(run_month)
        elif all(
            client.exists(path)
            for path in month_daily_silver_manifests(run_month, root)
        ):
            status["ready"].append(run_month)
            selected.append({"run_month": run_month})
        else:
            status["incomplete_daily_silver"].append(run_month)
    return selected, status


@dag(
    dag_id="nongdam_catchup_coordinator",
    description="백필과 운영 배치 사이 날짜를 HDFS 완료 manifest 기준으로 복구",
    schedule=None,
    start_date=pendulum.datetime(2026, 9, 1, tz=SEOUL_TIMEZONE),
    catchup=False,
    max_active_runs=1,
    max_active_tasks=PARALLEL_DATES,
    params={
        "start_date": Param(
            os.getenv("CATCHUP_START_DATE", "2026-08-01"),
            type="string",
            pattern=r"^\d{4}-\d{2}-\d{2}$",
            description="첫 예보 발행일. 관측·가격·경매는 전날부터 처리",
        ),
        "end_date": Param(
            os.getenv("CATCHUP_END_DATE", ""),
            type="string",
            pattern=r"^$|^\d{4}-\d{2}-\d{2}$",
            description="마지막 예보 발행일. 비우면 실행 전날",
        ),
        "max_dates_per_run": Param(
            int(os.getenv("CATCHUP_MAX_DATES_PER_RUN", "62")),
            type="integer",
            minimum=1,
            maximum=366,
        ),
    },
    tags=["nongdam", "catchup", "coordinator"],
)
def catchup_coordinator():
    @task
    def find_missing_dates():
        from mvp_pipeline.hdfs_storage import WebHdfsClient, hdfs_settings_from_env

        context = get_current_context()
        params = context["params"]
        settings = hdfs_settings_from_env()
        client = WebHdfsClient(settings["base_url"], user=settings["user"])
        start = parse_date(params["start_date"])
        end = resolve_end_date(params.get("end_date"))
        selected, status = plan_dates(
            client,
            start,
            end,
            settings["hdfs_root"].rstrip("/"),
            int(params["max_dates_per_run"]),
        )
        print("catch-up range:", start.isoformat(), "~", end.isoformat())
        print("selected dates:", status["selected"])
        print("completed count:", len(status["completed"]))
        print("remaining count:", len(status["remaining"]))
        return selected

    processed_days = TriggerDagRunOperator.partial(
        task_id="process_day",
        trigger_dag_id=DAY_DAG_ID,
        wait_for_completion=True,
        poke_interval=TRIGGER_POKE_INTERVAL_SECONDS,
        allowed_states=["success"],
        failed_states=["failed"],
        max_active_tis_per_dag=PARALLEL_DATES,
    ).expand(conf=find_missing_dates())

    @task(trigger_rule=TriggerRule.ALL_DONE)
    def find_ready_shipment_months():
        from mvp_pipeline.hdfs_storage import WebHdfsClient, hdfs_settings_from_env

        context = get_current_context()
        params = context["params"]
        settings = hdfs_settings_from_env()
        client = WebHdfsClient(settings["base_url"], user=settings["user"])
        selected, status = plan_months(
            client,
            parse_date(params["start_date"]),
            resolve_end_date(params.get("end_date")),
            settings["hdfs_root"].rstrip("/"),
        )
        print("ready shipment months:", status["ready"])
        print("completed shipment months:", status["completed"])
        print("incomplete daily Silver months:", status["incomplete_daily_silver"])
        return selected

    ready_months = find_ready_shipment_months()
    processed_days >> ready_months
    TriggerDagRunOperator.partial(
        task_id="build_monthly_shipment_gold",
        trigger_dag_id=MONTHLY_SHIPMENT_DAG_ID,
        wait_for_completion=True,
        poke_interval=TRIGGER_POKE_INTERVAL_SECONDS,
        allowed_states=["success"],
        failed_states=["failed"],
        max_active_tis_per_dag=1,
    ).expand(conf=ready_months)


catchup_coordinator()
