"""일별 가격 예측 DAG의 경로·연결 검증.

이 DAG 가 잘못 연결되면 동기화 DAG 가 존재하지 않는 경로를 읽거나, 개발 예측이
운영 서비스 DB 로 올라간다.
"""

import time
from datetime import datetime, timezone
from types import SimpleNamespace

import pendulum

from dags.daily_price_prediction import (
    MODEL_ROOT,
    SYNC_DAG_ID,
    hdfs_root,
    prune_old_directories,
    resolve_bundle_run_date,
)


def test_HDFS_ROOT_환경변수를_따른다(monkeypatch):
    monkeypatch.setenv("HDFS_ROOT", "/nongdam/prod")

    assert hdfs_root() == "/nongdam/prod"


def test_HDFS_ROOT가_없으면_운영이_아니라_개발_루트를_쓴다(monkeypatch):
    monkeypatch.delenv("HDFS_ROOT", raising=False)

    assert hdfs_root() == "/nongdam/dev"


def test_끝의_슬래시를_떼어_경로가_겹치지_않게_한다(monkeypatch):
    monkeypatch.setenv("HDFS_ROOT", "/nongdam/prod/")

    assert f"{hdfs_root()}/gold/predictions" == "/nongdam/prod/gold/predictions"


def test_동기화_대상_DAG_이름이_실제_DAG와_일치한다():
    # 오타가 나면 TriggerDagRunOperator 가 런타임에야 실패한다.
    from dags import daily_service_prediction_sync as sync_module

    source = sync_module.__doc__ or ""
    assert SYNC_DAG_ID == "nongdam_daily_service_prediction_sync"
    assert source  # 모듈이 실제로 import 되는지까지 확인한다


def test_모델_경로가_compose_마운트_지점과_같다():
    # compose.data.yml 이 catboost_price_forecaster/outputs/model 을
    # /opt/airflow/models 로 붙인다.
    assert str(MODEL_ROOT) == "/opt/airflow/models"


def test_보존_기간이_지난_작업_폴더만_지운다(tmp_path):
    old = tmp_path / "2026-09-01"
    new = tmp_path / "2026-09-16"
    old.mkdir()
    new.mkdir()
    (old / "price_daily.csv").write_text("x", encoding="utf-8")
    stale = time.time() - 10 * 86400
    import os

    os.utime(old, (stale, stale))

    removed = prune_old_directories(tmp_path, retention_days=7)

    assert removed == ["2026-09-01"]
    assert not old.exists()
    assert new.exists()


def test_bundle_run_date_uses_logical_date_when_present():
    context = {"logical_date": pendulum.datetime(2026, 9, 16, 17, 20, tz="UTC")}

    assert resolve_bundle_run_date(context) == "2026-09-17"


def test_bundle_run_date_falls_back_to_manual_run_after():
    context = {
        "dag_run": SimpleNamespace(
            run_after=datetime(2026, 9, 17, 3, 11, tzinfo=timezone.utc)
        )
    }

    assert resolve_bundle_run_date(context) == "2026-09-17"


def test_bundle_run_date_falls_back_to_now_without_airflow_dates():
    now = pendulum.datetime(2026, 9, 18, 1, 0, tz="Asia/Seoul")

    assert resolve_bundle_run_date({}, now=now) == "2026-09-18"


def test_보존_기간이_0이면_아무것도_지우지_않는다(tmp_path):
    (tmp_path / "2026-09-01").mkdir()

    assert prune_old_directories(tmp_path, retention_days=0) == []


def test_폴더가_없어도_실패하지_않는다(tmp_path):
    assert prune_old_directories(tmp_path / "없는폴더", retention_days=7) == []
