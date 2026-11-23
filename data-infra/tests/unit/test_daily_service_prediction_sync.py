"""예측 서비스 DB 적재 DAG의 경로·날짜 계산 검증.

HDFS_ROOT를 잘못 읽으면 개발 예측이 운영 서비스 DB로 올라간다.
운영/개발 루트 분리가 실제로 지켜지는지가 이 파일의 핵심이다.
"""

from datetime import date

import pytest

from dags.daily_service_prediction_sync import API_KEY_ENV, hdfs_root, parse_iso_date


def test_HDFS_ROOT_환경변수를_따른다(monkeypatch):
    monkeypatch.setenv("HDFS_ROOT", "/nongdam/prod")

    assert hdfs_root() == "/nongdam/prod"


def test_끝의_슬래시를_떼어_경로가_겹치지_않게_한다(monkeypatch):
    monkeypatch.setenv("HDFS_ROOT", "/nongdam/prod/")

    assert hdfs_root() == "/nongdam/prod"
    assert f"{hdfs_root()}/gold/predictions" == "/nongdam/prod/gold/predictions"


def test_HDFS_ROOT가_없으면_운영이_아니라_개발_루트를_쓴다(monkeypatch):
    # 기본값이 prod 면 설정 누락이 곧 운영 오염이 된다. dev 로 떨어뜨린다.
    monkeypatch.delenv("HDFS_ROOT", raising=False)

    assert hdfs_root() == "/nongdam/dev"


def test_기준일_파싱():
    assert parse_iso_date("2026-09-16") == date(2026, 9, 16)
    assert parse_iso_date(" 2026-09-16 ") == date(2026, 9, 16)


# "20260916" 같은 압축형은 Python 3.11+ 의 date.fromisoformat 이 받아준다.
# 컨테이너는 3.10 이라 거부하므로 버전에 따라 결과가 갈린다. 어느 쪽이든
# 기준일로는 문제가 없으므로 단정하지 않는다.
@pytest.mark.parametrize("value", ["2026/09/16", "", "오늘", "2026-13-01"])
def test_잘못된_기준일은_거부한다(value):
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        parse_iso_date(value)


def test_서비스_계정_키_환경변수_이름이_compose와_일치한다():
    # infra/compose.data.yml 과 infra/.env.data.example 이 같은 이름을 쓴다.
    # 이름이 어긋나면 키가 컨테이너에 있어도 배치가 인증 실패한다.
    assert API_KEY_ENV == "PORTFOLIO_REDACTED_API_KEY_ENV"
