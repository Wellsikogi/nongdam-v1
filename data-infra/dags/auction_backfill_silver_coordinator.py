"""HDFS에 발행 완료된 모든 경매 백필 월을 Silver·Gold로 순차 처리한다."""

import os
from datetime import date
from pathlib import PurePosixPath

import pendulum
from airflow.providers.standard.operators.trigger_dagrun import TriggerDagRunOperator
from airflow.sdk import Param, dag, get_current_context, task

SEOUL_TIMEZONE = "Asia/Seoul"
MONTHLY_DAG_ID = "nongdam_auction_backfill_monthly_silver_processing"
TRIGGER_POKE_INTERVAL_SECONDS = int(
    os.getenv("AIRFLOW_TRIGGER_POKE_INTERVAL_SECONDS", "10")
)


def parse_month(value):
    try:
        parsed = date.fromisoformat(f"{str(value).strip()}-01")
    except ValueError as error:
        raise ValueError(f"월은 YYYY-MM 형식이어야 합니다: {value!r}") from error
    return parsed


def iter_month_labels(start_month, end_month):
    start = parse_month(start_month)
    end = parse_month(end_month)
    if start > end:
        raise ValueError("start_month는 end_month보다 늦을 수 없습니다.")

    current = start
    while current <= end:
        yield current.strftime("%Y-%m")
        if current.month == 12:
            current = date(current.year + 1, 1, 1)
        else:
            current = date(current.year, current.month + 1, 1)


def month_manifest_paths(run_month, root):
    year, month = run_month.split("-")
    root = PurePosixPath(root)
    bronze = root.joinpath(
        "bronze",
        "auction",
        f"year={year}",
        f"month={month}",
        "backfill",
        "format=collection_v1",
        "_upload_manifest.json",
    )
    gold = root.joinpath(
        "gold",
        "regional_shipment_monthly",
        f"year={year}",
        f"month={month}",
        "backfill",
        "_pipeline_manifest.json",
    )
    return str(bronze), str(gold)


def plan_months(client, start_month, end_month, hdfs_root):
    """Bronze가 완성됐고 최종 Gold가 아직 없는 월만 실행 대상으로 고른다."""
    ready = []
    status = {"ready": [], "completed": [], "pending_bronze": []}
    for run_month in iter_month_labels(start_month, end_month):
        bronze_manifest, gold_manifest = month_manifest_paths(run_month, hdfs_root)
        if client.exists(gold_manifest):
            status["completed"].append(run_month)
        elif client.exists(bronze_manifest):
            status["ready"].append(run_month)
            ready.append({"run_month": run_month})
        else:
            status["pending_bronze"].append(run_month)
    return ready, status


@dag(
    dag_id="nongdam_auction_backfill_silver_coordinator",
    description="발행 완료된 경매 백필 월을 찾아 월별 Silver·Gold DAG를 순차 실행",
    schedule=None,
    start_date=pendulum.datetime(2026, 9, 1, tz=SEOUL_TIMEZONE),
    catchup=False,
    max_active_runs=1,
    max_active_tasks=1,
    params={
        "start_month": Param(
            os.getenv("AUCTION_BACKFILL_START_MONTH", "2022-01"),
            type="string",
            pattern=r"^\d{4}-(0[1-9]|1[0-2])$",
        ),
        "end_month": Param(
            os.getenv("AUCTION_BACKFILL_END_MONTH", "2026-07"),
            type="string",
            pattern=r"^\d{4}-(0[1-9]|1[0-2])$",
        ),
    },
    tags=["nongdam", "backfill", "auction", "silver", "coordinator"],
)
def auction_backfill_silver_coordinator():
    @task
    def find_ready_months():
        from mvp_pipeline.hdfs_storage import WebHdfsClient, hdfs_settings_from_env

        context = get_current_context()
        settings = hdfs_settings_from_env()
        client = WebHdfsClient(settings["base_url"], user=settings["user"])
        ready, status = plan_months(
            client,
            context["params"]["start_month"],
            context["params"]["end_month"],
            settings["hdfs_root"],
        )
        print("ready months:", status["ready"])
        print("completed months:", status["completed"])
        print("pending Bronze months:", status["pending_bronze"])
        return ready

    ready_months = find_ready_months()
    TriggerDagRunOperator.partial(
        task_id="process_month",
        trigger_dag_id=MONTHLY_DAG_ID,
        wait_for_completion=True,
        poke_interval=TRIGGER_POKE_INTERVAL_SECONDS,
        allowed_states=["success"],
        failed_states=["failed"],
        max_active_tis_per_dag=1,
    ).expand(conf=ready_months)


auction_backfill_silver_coordinator()
