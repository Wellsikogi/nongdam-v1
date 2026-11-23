"""검증된 가격 Gold를 메인 서버 백엔드의 서비스 DB로 넘긴다.

예측 동기화(nongdam_daily_service_prediction_sync)와 짝을 이루는 가격 쪽 통로다.
여태 이 DAG 가 없어서 Gold 에 35일치 가격이 쌓여 있는데도 백엔드
`product_prices` 에는 손으로 넣은 31행뿐이었고, 화면의 36개 품목 중 31개가
0원으로 나왔다.

Main PostgreSQL 에 직접 붙지 않고 백엔드의 배치 Upsert API 만 호출한다.
데이터 서버에는 DB 자격증명 없이 서비스 계정 키 하나만 둔다.

선행 조건
  1. 가격 Gold DAG 가 {HDFS_ROOT}/gold/price_daily/date=YYYY-MM-DD 에
     CSV 와 완료 표시를 올려둘 것
  2. 메인 서버 백엔드에 INTERNAL_API_KEY 가 설정돼 있을 것
  3. 이 컨테이너에 NONGDAM_API_BASE_URL, PORTFOLIO_REDACTED_API_KEY_ENV 가 있을 것

백엔드가 (품목·시장·지역·일자·단위·등급)으로 Upsert 하므로 같은 날짜를 다시
돌려도 안전하다. 그래서 백필도 이 DAG 에 날짜 범위만 주면 된다.
"""

import os
from datetime import date, timedelta
from pathlib import Path

import pendulum
from airflow.sdk import Param, dag, get_current_context, task

AIRFLOW_ROOT = Path("/opt/airflow")
CONFIG_ROOT = AIRFLOW_ROOT / "config"
RUNTIME_QUALITY_ROOT = AIRFLOW_ROOT / "data" / "runtime" / "quality"
SEOUL_TIMEZONE = "Asia/Seoul"
API_KEY_ENV = "PORTFOLIO_REDACTED_API_KEY_ENV"


def hdfs_root():
    return os.getenv("HDFS_ROOT", "/nongdam/dev").rstrip("/")


def parse_iso_date(value):
    try:
        return date.fromisoformat(str(value).strip())
    except ValueError as error:
        raise ValueError(f"날짜는 YYYY-MM-DD 형식이어야 합니다: {value!r}") from error


@dag(
    dag_id="nongdam_daily_service_price_sync",
    description="가격 Gold를 백엔드 배치 API로 적재",
    # 시계가 아니라 가격 Gold DAG 가 끝난 뒤에 돈다. 시간으로 묶어 두면 Gold 가
    # 늦은 날 파티션이 없다며 실패한다. 환경변수에 크론을 넣으면 그때만 시간
    # 기반으로 되돌아간다.
    schedule=os.getenv("DAILY_SERVICE_PRICE_SYNC_CRON") or None,
    start_date=pendulum.datetime(2026, 9, 1, tz=SEOUL_TIMEZONE),
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 2, "retry_delay": timedelta(minutes=10)},
    tags=["nongdam", "price", "service-db", "daily"],
    params={
        "price_date": Param(
            default="",
            type="string",
            description="적재할 가격 일자(YYYY-MM-DD). 비우면 DAG 실행일의 전날을 쓴다.",
        ),
        "date_from": Param(
            default="",
            type="string",
            description="백필 시작일(YYYY-MM-DD). date_to 와 함께 주면 기간 적재.",
        ),
        "date_to": Param(
            default="",
            type="string",
            description="백필 종료일(YYYY-MM-DD).",
        ),
        "market": Param(
            default="retail",
            type="string",
            enum=["retail", "wholesale", "both"],
            description="적재할 시장. 도매는 단위 환산 검증 전이라 기본에서 제외.",
        ),
        "dry_run": Param(
            default=False,
            type="boolean",
            description="검증만 하고 백엔드로 보내지 않는다.",
        ),
        "allow_missing_marker": Param(
            default=False,
            type="boolean",
            description="완료 표시 없이도 읽는다. Smoke 전용.",
        ),
    },
)
def daily_service_price_sync():
    @task
    def resolve_target():
        context = get_current_context()
        params = context["params"]

        date_from = str(params.get("date_from") or "").strip()
        date_to = str(params.get("date_to") or "").strip()
        if bool(date_from) != bool(date_to):
            raise ValueError("date_from 과 date_to 는 함께 지정해야 합니다.")

        dates = []
        if date_from:
            start, end = parse_iso_date(date_from), parse_iso_date(date_to)
            if start > end:
                raise ValueError(f"date_from 이 date_to 보다 늦습니다: {start} > {end}")
        else:
            start = end = None
            raw = str(params.get("price_date") or "").strip()
            if raw:
                dates = [parse_iso_date(raw).isoformat()]
            else:
                # 가격 Gold 는 전날치를 만든다. 실행일로 잡으면 파티션이 없다.
                dates = [
                    (
                        context["logical_date"].in_timezone(SEOUL_TIMEZONE).date()
                        - timedelta(days=1)
                    ).isoformat()
                ]

        return {
            "dates": dates,
            "date_from": start.isoformat() if start else "",
            "date_to": end.isoformat() if end else "",
            "market": str(params.get("market") or "retail"),
            "dry_run": bool(params.get("dry_run")),
            "allow_missing_marker": bool(params.get("allow_missing_marker")),
        }

    @task
    def verify_preconditions(target):
        """보내기 전에 막힐 곳을 먼저 확인한다.

        키가 없거나 기준표가 없어서 절반쯤 진행된 뒤 실패하면 원인을 찾기
        어렵다. 네트워크를 타기 전에 전부 확인한다.
        """
        mapping_path = CONFIG_ROOT / "service_product_mapping.csv"
        if not mapping_path.is_file():
            raise RuntimeError(f"품목 매핑 기준표가 없습니다: {mapping_path}")

        if not target["dry_run"]:
            if not os.getenv("NONGDAM_API_BASE_URL", "").strip():
                raise RuntimeError(
                    "NONGDAM_API_BASE_URL 이 비어 있습니다. infra/.env.data 를 확인하세요."
                )
            if not os.getenv(API_KEY_ENV, "").strip():
                raise RuntimeError(
                    f"{API_KEY_ENV} 가 비어 있습니다. 메인 서버의 INTERNAL_API_KEY 와 "
                    "같은 값을 infra/.env.data 에 넣으세요."
                )

        from mvp_pipeline.hdfs_storage import WebHdfsClient, hdfs_settings_from_env
        from mvp_pipeline.publish_service_prices import resolve_partitions

        settings = hdfs_settings_from_env()
        client = WebHdfsClient(settings["base_url"], user=settings["user"])
        paths, found, missing = resolve_partitions(
            client,
            hdfs_root(),
            dates=[parse_iso_date(d) for d in target["dates"]],
            date_from=parse_iso_date(target["date_from"]) if target["date_from"] else None,
            date_to=parse_iso_date(target["date_to"]) if target["date_to"] else None,
        )
        if not paths:
            raise RuntimeError(
                f"적재할 가격 파티션이 없습니다. 요청한 날짜: {missing or target['dates']}. "
                "가격 Gold DAG 가 아직 끝나지 않았거나 휴장일입니다."
            )
        return {"partition_count": len(paths), "found": found, "missing": missing}

    @task
    def sync_prices(target, precondition):
        from mvp_pipeline.publish_service_prices import main

        label = target["date_from"] and f"{target['date_from']}_{target['date_to']}"
        label = label or (target["dates"][0] if target["dates"] else "all")
        status_report = RUNTIME_QUALITY_ROOT / "service_price_sync" / f"{label}.json"

        arguments = [
            "--hdfs-root", hdfs_root(),
            "--market", target["market"],
            "--mapping", str(CONFIG_ROOT / "service_product_mapping.csv"),
            "--unconvertible-items", str(CONFIG_ROOT / "price_unit_unconvertible_items.csv"),
            "--status-report", str(status_report),
        ]
        if target["date_from"]:
            arguments += ["--from", target["date_from"], "--to", target["date_to"]]
        else:
            for value in target["dates"]:
                arguments += ["--date", value]
        if target["dry_run"]:
            arguments.append("--dry-run")
        if target["allow_missing_marker"]:
            arguments.append("--allow-missing-marker")

        try:
            report = main(arguments)
        except SystemExit as error:
            # SystemExit 를 그대로 두면 Airflow 로그에 종료코드만 남는다.
            # 상태보고서 경로까지 얹어서 다시 던진다.
            raise RuntimeError(f"{error} (상태보고서: {status_report})") from error

        return {
            "partitions": precondition["partition_count"],
            "missing_dates": report["missing_dates"],
            "rows_read": report["rows_read"],
            "rows_valid": report["rows_valid"],
            "rows_rejected": report["rows_rejected"],
            "rows_excluded_unit": report["rows_excluded_unit"],
            "excluded_unit_item_codes": report["excluded_unit_item_codes"],
            "inserted": report["inserted"],
            "updated": report["updated"],
            "total": report["total"],
            "batches": report["batches"],
            "status": report["status"],
            "status_report": str(status_report),
        }

    target = resolve_target()
    sync_prices(target, verify_preconditions(target))


daily_service_price_sync()
