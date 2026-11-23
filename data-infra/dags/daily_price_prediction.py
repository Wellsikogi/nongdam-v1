"""Gold 를 읽어 D+1~D+7 가격을 예측하고 예측 Gold 에 올린 뒤 서비스 적재를 부른다.

파이프라인에서 비어 있던 마지막 구간이다.

    Gold(가격·날씨·출하량) → 입력 번들 → CatBoost 추론
      → {HDFS_ROOT}/gold/predictions/base_date=YYYY-MM-DD
      → nongdam_daily_service_prediction_sync → 백엔드 → 화면

추론은 별도 서비스가 아니라 이 task 안에서 직접 돈다. 호출자가 Airflow 하나뿐이라
HTTP 계층은 순수 오버헤드이고, 새벽 배치가 실패했을 때 스택트레이스가 Airflow UI
에 그대로 남는 편이 낫기 때문이다. 필요한 의존성은 Dockerfile.airflow 의
requirements/forecaster.txt 에 있다.

기준일 주의 — 예측 기준일은 실행일이 아니라 **전날**이다. 선행 Gold 가 전부
`data_interval_end - 1일` 을 처리하고(예: daily_weather_forecast_gold_processing.py:130),
예측기는 예보 발표일(KST)을 as_of_date 로 삼는다. 그래서 시계로 날짜를 정하지 않고
번들이 계산한 값을 그대로 쓰며, 같은 값을 동기화 DAG 에 conf 로 넘긴다.
"""

import os
import shutil
import time
from datetime import timedelta
from pathlib import Path

import pendulum
from airflow.providers.standard.operators.trigger_dagrun import TriggerDagRunOperator
from airflow.sdk import Param, dag, get_current_context, task

AIRFLOW_ROOT = Path("/opt/airflow")
CONFIG_ROOT = AIRFLOW_ROOT / "config"
RUNTIME_ROOT = AIRFLOW_ROOT / "data" / "runtime"
QUALITY_ROOT = RUNTIME_ROOT / "quality" / "price_prediction"
BUNDLE_ROOT = RUNTIME_ROOT / "ai_input"
PREDICTION_ROOT = RUNTIME_ROOT / "predictions"
MODEL_ROOT = Path(os.getenv("PREDICTION_MODEL_DIR", "/opt/airflow/models"))

SEOUL_TIMEZONE = "Asia/Seoul"
SYNC_DAG_ID = "nongdam_daily_service_prediction_sync"
TRIGGER_POKE_INTERVAL_SECONDS = int(
    os.getenv("AIRFLOW_TRIGGER_POKE_INTERVAL_SECONDS", "10")
)
# 번들은 매일 새로 만든다. 데이터 서버 디스크가 HDFS 와 같은 309GB 를 쓰므로
# 오래된 작업 폴더는 지운다.
BUNDLE_RETENTION_DAYS = int(os.getenv("PREDICTION_BUNDLE_RETENTION_DAYS", "7"))


def hdfs_root():
    return os.getenv("HDFS_ROOT", "/nongdam/dev").rstrip("/")


def resolve_bundle_run_date(context, now=None):
    candidate = context.get("logical_date")
    if candidate is None:
        candidate = getattr(context.get("dag_run"), "run_after", None)
    if candidate is None:
        candidate = context.get("data_interval_end")
    if candidate is None:
        candidate = now or pendulum.now(SEOUL_TIMEZONE)
    return pendulum.instance(candidate).in_timezone(SEOUL_TIMEZONE).date().isoformat()


def prune_old_directories(root, retention_days):
    """보존 기간이 지난 작업 폴더를 지운다. 실패해도 배치를 막지 않는다."""
    if not root.is_dir() or retention_days <= 0:
        return []
    cutoff = time.time() - retention_days * 86400
    removed = []
    for child in sorted(root.iterdir()):
        if not child.is_dir() or child.stat().st_mtime >= cutoff:
            continue
        shutil.rmtree(child, ignore_errors=True)
        removed.append(child.name)
    return removed


@dag(
    dag_id="nongdam_daily_price_prediction",
    description="Gold 로 D+1~D+7 가격 예측 후 예측 Gold 적재",
    # 예보 Gold(02:00) 가 끝난 뒤, 서비스 적재보다 먼저 돈다.
    schedule=os.getenv("DAILY_PRICE_PREDICTION_CRON", "20 2 * * *"),
    start_date=pendulum.datetime(2026, 9, 1, tz=SEOUL_TIMEZONE),
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 2, "retry_delay": timedelta(minutes=10)},
    tags=["nongdam", "prediction", "ai", "daily"],
    params={
        "dry_run": Param(
            default=False,
            type="boolean",
            description="추론까지만 하고 HDFS 적재와 서비스 적재는 하지 않는다.",
        ),
        "verify_upload": Param(
            default=False,
            type="boolean",
            description="적재 후 HDFS 에서 다시 읽어 SHA-256 을 비교한다.",
        ),
    },
)
def daily_price_prediction():
    @task
    def build_input_bundle():
        from mvp_pipeline.build_ai_input_bundle import build_bundle
        from mvp_pipeline.hdfs_storage import WebHdfsClient, hdfs_settings_from_env

        context = get_current_context()
        run_date = resolve_bundle_run_date(context)

        model_config = MODEL_ROOT / "model_config.json"
        if not model_config.is_file():
            raise RuntimeError(
                f"모델 설정이 없습니다: {model_config}. "
                "catboost_price_forecaster/outputs/model 이 마운트됐는지 확인하세요."
            )

        removed = prune_old_directories(BUNDLE_ROOT, BUNDLE_RETENTION_DAYS)
        prune_old_directories(PREDICTION_ROOT, BUNDLE_RETENTION_DAYS)
        if removed:
            print("지운 오래된 번들:", removed)

        bundle_dir = BUNDLE_ROOT / run_date
        settings = hdfs_settings_from_env()
        client = WebHdfsClient(settings["base_url"], user=settings["user"])
        report = build_bundle(
            client,
            hdfs_root=hdfs_root(),
            output_dir=str(bundle_dir),
            item_scope_path=str(CONFIG_ROOT / "operational_item_scope.csv"),
            region_master_path=str(CONFIG_ROOT / "region_master.csv"),
        )

        from mvp_pipeline.common import write_json

        write_json(QUALITY_ROOT / "bundle" / f"{run_date}.json", report)

        print("예상 기준일:", report["expected_base_date"])
        for name, stats in sorted(report["tables"].items()):
            print(f"  {name}: {stats['rows']:,}행")
        if report["skipped_incomplete"]:
            print("완료 표시가 없어 건너뛴 파티션:", report["skipped_incomplete"])

        return {
            "bundle_dir": str(bundle_dir),
            "expected_base_date": report["expected_base_date"],
            "item_count": len(report["item_codes"]),
        }

    @task
    def run_inference(bundle):
        from mvp_pipeline.common import write_json
        from mvp_pipeline.hdfs_storage import WebHdfsClient, hdfs_settings_from_env
        from mvp_pipeline.run_price_prediction import run_prediction

        context = get_current_context()
        params = context["params"]
        base_date = bundle["expected_base_date"]

        settings = hdfs_settings_from_env()
        client = WebHdfsClient(settings["base_url"], user=settings["user"])
        report = run_prediction(
            client,
            input_dir=bundle["bundle_dir"],
            model_dir=str(MODEL_ROOT),
            output_dir=str(PREDICTION_ROOT / base_date),
            hdfs_root=hdfs_root(),
            expected_base_date=base_date,
            dry_run=bool(params.get("dry_run")),
            verify_upload=bool(params.get("verify_upload")),
        )
        write_json(QUALITY_ROOT / "inference" / f"{base_date}.json", report)

        print(f"예측 {report['prediction_rows']:,}행 / 품목 {report['item_count']}종")
        print("적재 경로:", report["destination"])
        for warning in report["input_validation_warnings"]:
            print("입력 경고:", warning)
        for item in report["stale_reference_items"]:
            print(f"기준가격 경고: {item['item_code']} {item['age_days']}일 전 가격")
        return report

    @task
    def build_sync_conf(report):
        """동기화 DAG 에 넘길 conf 를 만든다.

        리스트로 돌려주고 expand 로 넘기는 이유는, 템플릿 문자열로 conf 를 만들면
        dry_run 이 "False" 라는 비어 있지 않은 문자열이 되어 참으로 해석되기
        때문이다. 파이썬 값 그대로 전달한다.
        """
        return [{"base_date": report["base_date"], "dry_run": report["dry_run"]}]

    bundle = build_input_bundle()
    report = run_inference(bundle)

    TriggerDagRunOperator.partial(
        task_id="sync_to_service_db",
        trigger_dag_id=SYNC_DAG_ID,
        wait_for_completion=True,
        poke_interval=TRIGGER_POKE_INTERVAL_SECONDS,
        allowed_states=["success"],
        failed_states=["failed"],
    ).expand(conf=build_sync_conf(report))


daily_price_prediction()
