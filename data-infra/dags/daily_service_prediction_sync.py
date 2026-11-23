"""검증된 예측 Gold를 메인 서버 백엔드의 서비스 DB로 넘긴다.

데이터 서버에서 메인 서버로 나가는 유일한 DAG다. Main PostgreSQL에 직접
붙지 않고 백엔드의 배치 Upsert API만 호출하므로, 데이터 서버에는 DB
자격증명이 없고 서비스 계정 키 하나만 둔다.

선행 조건
  1. AI 배치 추론이 {HDFS_ROOT}/gold/predictions/base_date=YYYY-MM-DD 에
     예측 CSV와 완료 표시(_SUCCESS 또는 manifest)를 올려둘 것
  2. 메인 서버 백엔드에 INTERNAL_API_KEY 가 설정돼 있을 것
  3. 이 컨테이너에 NONGDAM_API_BASE_URL, PORTFOLIO_REDACTED_API_KEY_ENV 가 있을 것

백엔드가 (product_id, base_date, target_date, model_version) 으로 Upsert 하므로
같은 날짜를 다시 돌려도 안전하다.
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
    dag_id="nongdam_daily_service_prediction_sync",
    description="예측 Gold를 백엔드 배치 API로 적재",
    # 시간 기반이 아니라 예측 DAG 가 끝난 뒤에 돈다. 시계로 묶어 두면 AI 추론이
    # 늦은 날 완료 표시가 없다며 실패한다. 환경변수에 크론을 넣으면 그때만
    # 시간 기반으로 되돌아간다.
    schedule=os.getenv("DAILY_SERVICE_PREDICTION_SYNC_CRON") or None,
    start_date=pendulum.datetime(2026, 9, 1, tz=SEOUL_TIMEZONE),
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 2, "retry_delay": timedelta(minutes=10)},
    tags=["nongdam", "prediction", "service-db", "daily"],
    params={
        "base_date": Param(
            default="",
            type="string",
            description="예측 기준일(YYYY-MM-DD). 비우면 DAG 실행일을 쓴다.",
        ),
        "predictions_path": Param(
            default="",
            type="string",
            description="예측 CSV HDFS 경로. 비우면 gold/predictions/base_date=... 를 쓴다.",
        ),
        "dry_run": Param(
            default=False,
            type="boolean",
            description="검증만 하고 백엔드로 보내지 않는다.",
        ),
        "allow_missing_marker": Param(
            default=False,
            type="boolean",
            description="_SUCCESS 없이도 읽는다. Smoke 전용.",
        ),
    },
)
def daily_service_prediction_sync():
    @task
    def resolve_target():
        context = get_current_context()
        params = context["params"]

        raw_base_date = str(params.get("base_date") or "").strip()
        if raw_base_date:
            base_date = parse_iso_date(raw_base_date)
        else:
            # 정상 경로에서는 예측 DAG 가 conf 로 기준일을 넘긴다. 수동 실행처럼
            # conf 가 없을 때만 여기로 온다.
            #
            # 기준일은 실행일이 아니라 전날이다. 선행 Gold 가 모두
            # data_interval_end - 1일 을 처리하고, 예측기는 예보 발표일(KST)을
            # as_of_date 로 삼기 때문이다. 실행일로 잡으면 경로가 없어 실패한다.
            base_date = (
                context["logical_date"].in_timezone(SEOUL_TIMEZONE).date()
                - timedelta(days=1)
            )

        path = str(params.get("predictions_path") or "").strip()
        if not path:
            path = f"{hdfs_root()}/gold/predictions/base_date={base_date.isoformat()}"

        return {
            "base_date": base_date.isoformat(),
            "predictions_path": path,
            "dry_run": bool(params.get("dry_run")),
            "allow_missing_marker": bool(params.get("allow_missing_marker")),
        }

    @task
    def verify_preconditions(target):
        """보내기 전에 막힐 곳을 먼저 확인한다.

        빈 경로나 키 누락으로 배치가 절반쯤 진행된 뒤 실패하면 원인을 찾기
        어렵다. 네트워크를 타기 전에 전부 확인한다.
        """
        from mvp_pipeline.hdfs_storage import WebHdfsClient, hdfs_settings_from_env
        from mvp_pipeline.publish_service_predictions import COMPLETION_MARKERS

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

        settings = hdfs_settings_from_env()
        client = WebHdfsClient(settings["base_url"], user=settings["user"])
        listing = client.list_status(target["predictions_path"])
        if not listing:
            raise RuntimeError(
                f"예측 Gold 경로가 비어 있습니다: {target['predictions_path']}. "
                "AI 배치 추론이 아직 끝나지 않았습니다."
            )

        names = {entry.get("pathSuffix") for entry in listing}
        has_marker = bool(names & set(COMPLETION_MARKERS))
        if not has_marker and not target["allow_missing_marker"]:
            raise RuntimeError(
                f"완료 표시({', '.join(COMPLETION_MARKERS)})가 없습니다. "
                f"적재 중이거나 검증이 끝나지 않았습니다: {target['predictions_path']}"
            )

        csv_count = len([n for n in names if n and n.lower().endswith(".csv")])
        if csv_count == 0:
            raise RuntimeError(f"예측 CSV가 없습니다: {target['predictions_path']}")

        return {"csv_count": csv_count, "has_completion_marker": has_marker}

    @task
    def sync_predictions(target):
        from mvp_pipeline.publish_service_predictions import main

        status_report = (
            RUNTIME_QUALITY_ROOT
            / "service_prediction_sync"
            / f"{target['base_date']}.json"
        )
        arguments = [
            "--hdfs-path", target["predictions_path"],
            "--base-date", target["base_date"],
            "--mapping", str(CONFIG_ROOT / "service_product_mapping.csv"),
            "--unconvertible-items", str(CONFIG_ROOT / "price_unit_unconvertible_items.csv"),
            "--status-report", str(status_report),
        ]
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
            "base_date": report["base_date"],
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
    verify_preconditions(target) >> sync_predictions(target)


daily_service_prediction_sync()
