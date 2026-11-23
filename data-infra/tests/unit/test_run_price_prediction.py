"""추론 실행과 예측 Gold 적재 검증.

여기서 기준일이 어긋나면 화면에 하루 늦은 예측이 올라가고, 완료 표시가 빠지면
동기화 DAG 가 반쪽짜리 결과를 읽는다. 두 가지를 집중해서 확인한다.
"""

import pandas as pd
import pytest

from mvp_pipeline import run_price_prediction
from mvp_pipeline.run_price_prediction import (
    PUBLISHED_FILES,
    STALE_REFERENCE_PRICE_DAYS,
    run_prediction,
    stale_reference_items,
)


class FakeResult:
    def __init__(self, base_date, predictions=None, warnings=None):
        self.metadata = {
            "latest_as_of_date": base_date,
            "prediction_rows": 245,
            "item_count": 35,
        }
        self.validation = {"warnings": list(warnings or [])}
        self.predictions = (
            predictions
            if predictions is not None
            else pd.DataFrame({"item_code": [], "reference_price_age_days": []})
        )


@pytest.fixture
def patched(monkeypatch):
    """예측기와 HDFS 업로드를 대역으로 바꾼다."""
    calls = {}

    def fake_publish(source, destination, **kwargs):
        calls["source"] = source
        calls["destination"] = destination
        calls.update(kwargs)
        return {"file_count": 3, "total_bytes": 1234}

    monkeypatch.setattr(run_price_prediction, "publish_path", fake_publish)

    def install(result):
        monkeypatch.setattr(
            run_price_prediction,
            "load_predict_pipeline",
            lambda: (lambda input_dir, model_dir, output_dir: result),
        )

    return install, calls


# ----------------------------------------------------------------------
# 기준일
# ----------------------------------------------------------------------
def test_추론_기준일로_적재_경로를_만든다(patched):
    install, calls = patched
    install(FakeResult("2026-09-16"))

    report = run_prediction(
        object(),
        input_dir="/bundle",
        model_dir="/models",
        output_dir="/out",
        hdfs_root="/nongdam/prod",
    )

    assert report["base_date"] == "2026-09-16"
    assert calls["destination"] == "/nongdam/prod/gold/predictions/base_date=2026-09-16"


def test_번들_예상과_다른_기준일이_나오면_적재하지_않고_멈춘다(patched):
    # 선행 Gold 가 늦어 하루 전 예보로 추론되는 경우다. 그대로 올리면 화면에
    # 옛 예측이 올라가므로 업로드 전에 막는다.
    install, calls = patched
    install(FakeResult("2026-09-15"))

    with pytest.raises(RuntimeError, match="기준일이 번들 예상과 다릅니다"):
        run_prediction(
            object(),
            input_dir="/bundle",
            model_dir="/models",
            output_dir="/out",
            hdfs_root="/nongdam/prod",
            expected_base_date="2026-09-16",
        )

    assert "destination" not in calls


def test_예상_기준일이_같으면_통과한다(patched):
    install, _ = patched
    install(FakeResult("2026-09-16"))

    report = run_prediction(
        object(),
        input_dir="/bundle",
        model_dir="/models",
        output_dir="/out",
        hdfs_root="/nongdam/prod",
        expected_base_date="2026-09-16",
    )

    assert report["base_date"] == "2026-09-16"


# ----------------------------------------------------------------------
# 적재
# ----------------------------------------------------------------------
def test_예측_CSV가_적재_목록에_들어_있다():
    # 이 파일이 빠지면 동기화 DAG 가 "예측 CSV가 없습니다" 로 실패한다.
    assert "predictions.csv" in PUBLISHED_FILES


def test_예측_근거_JSON도_적재_목록에_들어_있다():
    # 예측 근거(reason)는 이 파일에만 있다. predictions.csv 는 reason_* 컬럼을
    # 떼고 나오므로, 이 파일이 빠지면 화면의 "가격 변동 원인" 이 영영 비어 있다.
    assert "predictions_api.json" in PUBLISHED_FILES


def test_dry_run이_업로드까지_전달된다(patched):
    install, calls = patched
    install(FakeResult("2026-09-16"))

    report = run_prediction(
        object(),
        input_dir="/bundle",
        model_dir="/models",
        output_dir="/out",
        hdfs_root="/nongdam/prod",
        dry_run=True,
    )

    assert calls["dry_run"] is True
    assert report["dry_run"] is True


def test_적재_루트를_publish_path에_그대로_넘긴다(patched):
    # hdfs_root 가 틀리면 개발 예측이 운영 경로로 올라간다. publish_path 가
    # 루트 밖 목적지를 거부하므로 값이 그대로 전달되는지 확인한다.
    install, calls = patched
    install(FakeResult("2026-09-16"))

    run_prediction(
        object(),
        input_dir="/bundle",
        model_dir="/models",
        output_dir="/out",
        hdfs_root="/nongdam/dev",
    )

    assert calls["hdfs_root"] == "/nongdam/dev"


# ----------------------------------------------------------------------
# 경고
# ----------------------------------------------------------------------
def test_오래된_기준가격을_쓴_품목을_보고한다():
    predictions = pd.DataFrame(
        {
            "item_code": ["CABBAGE", "CABBAGE", "ONION"],
            "reference_price_age_days": [30.0, 30.0, 1.0],
        }
    )

    stale = stale_reference_items(predictions)

    assert stale == [{"item_code": "CABBAGE", "age_days": 30}]


def test_기준_일수_이하는_경고하지_않는다():
    predictions = pd.DataFrame(
        {
            "item_code": ["CABBAGE"],
            "reference_price_age_days": [float(STALE_REFERENCE_PRICE_DAYS)],
        }
    )

    assert stale_reference_items(predictions) == []


def test_입력_검증_경고를_보고서에_담는다(patched):
    install, _ = patched
    install(FakeResult("2026-09-16", warnings=["출하량 일부 결측"]))

    report = run_prediction(
        object(),
        input_dir="/bundle",
        model_dir="/models",
        output_dir="/out",
        hdfs_root="/nongdam/prod",
    )

    assert report["input_validation_warnings"] == ["출하량 일부 결측"]
