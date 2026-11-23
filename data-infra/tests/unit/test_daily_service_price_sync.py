"""가격 서비스 DB 적재 DAG의 경로·날짜 계산 검증.

HDFS_ROOT를 잘못 읽으면 개발 가격이 운영 서비스 DB로 올라간다.
운영/개발 루트 분리와, 가격 Gold DAG 가 이 DAG 를 실제로 트리거하는지가
이 파일의 핵심이다.
"""

from datetime import date

import pytest

from dags.daily_service_price_sync import API_KEY_ENV, hdfs_root, parse_iso_date


def test_HDFS_ROOT_환경변수를_따른다(monkeypatch):
    monkeypatch.setenv("HDFS_ROOT", "/nongdam/prod")

    assert hdfs_root() == "/nongdam/prod"


def test_끝의_슬래시를_떼어_경로가_겹치지_않게_한다(monkeypatch):
    monkeypatch.setenv("HDFS_ROOT", "/nongdam/prod/")

    assert hdfs_root() == "/nongdam/prod"
    assert f"{hdfs_root()}/gold/price_daily" == "/nongdam/prod/gold/price_daily"


def test_HDFS_ROOT가_없으면_운영이_아니라_개발_루트를_쓴다(monkeypatch):
    # 기본값이 prod 면 설정 누락이 곧 운영 오염이 된다. dev 로 떨어뜨린다.
    monkeypatch.delenv("HDFS_ROOT", raising=False)

    assert hdfs_root() == "/nongdam/dev"


def test_기준일_파싱():
    assert parse_iso_date("2026-09-18") == date(2026, 9, 18)
    assert parse_iso_date(" 2026-09-18 ") == date(2026, 9, 18)


@pytest.mark.parametrize("value", ["2026/09/18", "", "오늘", "2026-13-01"])
def test_잘못된_기준일은_거부한다(value):
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        parse_iso_date(value)


def test_서비스_계정_키_환경변수_이름이_compose와_일치한다():
    # infra/compose.data.yml 과 infra/.env.data.example 이 같은 이름을 쓴다.
    # 이름이 어긋나면 키가 컨테이너에 있어도 배치가 인증 실패한다.
    assert API_KEY_ENV == "PORTFOLIO_REDACTED_API_KEY_ENV"


def test_가격_Gold_DAG가_이_DAG를_트리거한다():
    """트리거 대상이 문자열로만 이어져 있어 오타가 나면 조용히 끊긴다.

    이 연결이 없어서 Gold 에 35일치가 쌓이는 동안 화면은 0원이었다.
    """
    from airflow.dag_processing.dagbag import DagBag

    from dags import daily_price_gold_processing as gold

    bag = DagBag(dag_folder="dags")

    assert bag.import_errors == {}
    assert gold.PRICE_SYNC_DAG_ID == "nongdam_daily_service_price_sync"
    assert gold.PRICE_SYNC_DAG_ID in bag.dags

    trigger = bag.dags["nongdam_daily_price_gold_processing"].get_task(
        "sync_to_service_db"
    )

    assert trigger.partial_kwargs["trigger_dag_id"] == gold.PRICE_SYNC_DAG_ID
    assert trigger.partial_kwargs["wait_for_completion"] is True
