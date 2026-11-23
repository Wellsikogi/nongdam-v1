"""합성 Gold 로 번들 → 실제 모델 추론 → 백엔드 계약까지 한 번에 확인한다.

숫자는 의미 없다. 보는 것은 배선뿐이다.

  1. 번들 빌더가 만든 CSV 6개를 예측기가 그대로 먹는가
  2. 모델 학습 품목과 입력 품목이 맞아 추론이 거부되지 않는가
  3. 품목 × D+1~D+7 행이 다 나오는가
  4. 그 출력이 발행기 계약을 통과하는가

모델을 재학습해 품목이나 피처가 바뀌면 여기서 먼저 걸린다.

모델이 마운트되지 않은 환경(예: 모델 없이 도는 CI)에서는 건너뛴다.
컨테이너에서는 compose 가 catboost_price_forecaster/outputs/model 을
/opt/airflow/models 로 붙여 준다.
"""

import csv
import io
import json
import os
from datetime import date
from pathlib import Path, PurePosixPath

import pandas as pd
import pytest

from mvp_pipeline.build_ai_input_bundle import build_bundle
from mvp_pipeline.publish_service_predictions import (
    load_product_mapping,
    normalize_rows,
    resolve_columns,
)

MODEL_DIR = Path(os.getenv("PREDICTION_MODEL_DIR", "/opt/airflow/models"))
CONFIG_DIR = Path("config")
ROOT = "/nongdam/endtoend"
BASE_DATE = pd.Timestamp("2026-09-16")
REGIONS = list(range(1, 17))

pytestmark = pytest.mark.skipif(
    not (MODEL_DIR / "model_config.json").is_file(),
    reason=f"모델이 마운트되지 않았습니다: {MODEL_DIR}",
)


class FakeHdfs:
    def __init__(self, files):
        self.files = dict(files)

    def list_status(self, hdfs_path):
        prefix = str(PurePosixPath(hdfs_path)).rstrip("/") + "/"
        entries = {}
        for path in self.files:
            if not path.startswith(prefix):
                continue
            head, _, tail = path[len(prefix) :].partition("/")
            entries[head] = "DIRECTORY" if tail else "FILE"
        return [{"pathSuffix": n, "type": k} for n, k in sorted(entries.items())]

    def open_bytes(self, hdfs_path):
        return self.files[str(hdfs_path)]


def as_parquet(frame):
    buffer = io.BytesIO()
    frame.to_parquet(buffer, index=False)
    return buffer.getvalue()


def trained_items():
    config = json.loads((MODEL_DIR / "model_config.json").read_text(encoding="utf-8"))
    return sorted(str(code) for code in config["trained_item_codes"])


def synthetic_gold(items, price_lag_days=0):
    """합성 Gold.

    price_lag_days 는 가격 Gold 가 날씨 예보보다 며칠 뒤처진 상태를 만든다.
    운영에서는 가격이 주말·공휴일에 쉬고 수집도 늦어 늘 이 상태였다.
    """
    # 가격 피처가 28일 Lag 와 28일 롤링을 쓰므로 넉넉히 60일을 만든다.
    # as_of_date 의 가격 피처는 전날 가격에서 나오므로 기준일 하루 전까지 채운다.
    last_price_day = BASE_DATE - pd.Timedelta(days=1 + price_lag_days)
    days = pd.date_range(end=last_price_day, periods=60, freq="D")
    price = pd.DataFrame(
        [
            {
                "date": day.date().isoformat(),
                "item_code": item,
                "retail_price_mean": 3000.0 + 10 * index + 5 * offset,
                "wholesale_price_mean": 2100.0 + 7 * index + 3 * offset,
                "retail_price_status": "COMPLETE",
                "wholesale_price_status": "COMPLETE",
            }
            for index, item in enumerate(items)
            for offset, day in enumerate(days)
        ]
    )
    observed = pd.DataFrame(
        [
            {
                "weather_date": day.date().isoformat(),
                "region_code": region,
                "avg_temp": 20.0 + region * 0.1,
                "min_temp": 15.0 + region * 0.1,
                "max_temp": 26.0 + region * 0.1,
                "rainfall_mean": 1.0,
                "rainfall_max": 3.0,
            }
            for day in days
            for region in REGIONS
        ]
    )
    # 14:00Z 는 KST 23:00 이라 기준일이 2026-09-16 이 된다.
    forecast = pd.DataFrame(
        [
            {
                "forecast_issued_at": "2026-09-16T14:00:00Z",
                "forecast_valid_date": (BASE_DATE + pd.Timedelta(days=horizon))
                .date()
                .isoformat(),
                "region_code": region,
                "forecast_avg_temp": 21.0,
                "forecast_min_temp": 16.0,
                "forecast_max_temp": 27.0,
                "forecast_rainfall": 2.0,
                "forecast_rain_probability": 30.0,
            }
            for horizon in range(1, 8)
            for region in REGIONS
        ]
    )
    shipment = pd.DataFrame(
        [
            {
                "shipment_month": "2026-08-01",
                "item_code": item,
                "region_code": region,
                "shipment_qty_kg": 1000.0,
                "shipment_share": 1.0 / len(REGIONS),
                "shipment_available_at": "2026-09-04T06:00:00Z",
                "shipment_data_status": "COMPLETE",
            }
            for item in items
            for region in REGIONS
        ]
    )
    return {
        f"{ROOT}/gold/price_daily/backfill/synthetic/part-0.csv": price.to_csv(
            index=False
        ).encode("utf-8-sig"),
        f"{ROOT}/gold/weather/history/observed/part-0.parquet": as_parquet(observed),
        f"{ROOT}/gold/weather/forecast/issue=20260916/part-0.parquet": as_parquet(
            forecast
        ),
        f"{ROOT}/gold/regional_shipment_monthly/year=2026/month=08/part-0.parquet": (
            as_parquet(shipment)
        ),
    }


def run_endtoend(tmp_path_factory, price_lag_days=0):
    from mvp_pipeline.run_price_prediction import run_prediction

    items = trained_items()
    workspace = tmp_path_factory.mktemp("endtoend")
    scope = workspace / "operational_item_scope.csv"
    scope.write_text(
        "item_code,item_name,is_active\n"
        + "".join(f"{item},{item},true\n" for item in items),
        encoding="utf-8",
    )

    client = FakeHdfs(synthetic_gold(items, price_lag_days))
    bundle_report = build_bundle(
        client,
        hdfs_root=ROOT,
        output_dir=str(workspace / "bundle"),
        item_scope_path=str(scope),
        # 예측기 검증기가 지역 코드-이름 매핑을 하드코딩해 대조하므로
        # 합성 이름이 아니라 실제 기준표를 쓴다.
        region_master_path=str(CONFIG_DIR / "region_master.csv"),
    )

    captured = {}

    def fake_publish(source, destination, **kwargs):
        captured["destination"] = destination
        return {"file_count": 3, "total_bytes": 0}

    from mvp_pipeline import run_price_prediction as module

    original = module.publish_path
    module.publish_path = fake_publish
    try:
        run_report = run_prediction(
            client,
            input_dir=str(workspace / "bundle"),
            model_dir=str(MODEL_DIR),
            output_dir=str(workspace / "out"),
            hdfs_root=ROOT,
            expected_base_date=bundle_report["expected_base_date"],
            dry_run=True,
        )
    finally:
        module.publish_path = original

    return {
        "items": items,
        "bundle_report": bundle_report,
        "run_report": run_report,
        "destination": captured["destination"],
        "output_dir": workspace / "out",
        "metadata": json.loads(
            (workspace / "out" / "prediction_metadata.json").read_text(encoding="utf-8")
        ),
        "validation": json.loads(
            (workspace / "out" / "validation_report.json").read_text(encoding="utf-8")
        ),
    }


@pytest.fixture(scope="module")
def prediction(tmp_path_factory):
    return run_endtoend(tmp_path_factory)


@pytest.fixture(scope="module")
def prediction_with_stale_price(tmp_path_factory):
    """가격 Gold 가 날씨 예보보다 3일 뒤처진 경우.

    운영이 계속 이 상태였다. as_of_date 격자는 날씨 예보가 만드는데 가격은
    주말·공휴일에 쉬고 수집도 늦어서, 가장 최근 격자 날짜에 가격 피처가
    하나도 붙지 않았다. 예전 코드는 여기서 기준가가 전 품목 NaN 이 되어
    추론을 통째로 중단했고, 그래서 예측이 2026-07-31 에서 멈춰 있었다.
    """
    return run_endtoend(tmp_path_factory, price_lag_days=3)


def test_번들의_예상_기준일과_추론_기준일이_같다(prediction):
    assert prediction["bundle_report"]["expected_base_date"] == "2026-09-16"
    assert prediction["run_report"]["base_date"] == "2026-09-16"


def test_품목마다_D1부터_D7까지_나온다(prediction):
    expected = len(prediction["items"]) * 7

    assert prediction["run_report"]["prediction_rows"] == expected
    assert prediction["run_report"]["item_count"] == len(prediction["items"])


def test_적재_경로가_동기화_DAG가_읽는_경로와_같다(prediction):
    assert prediction["destination"] == f"{ROOT}/gold/predictions/base_date=2026-09-16"


def test_출력이_발행기_계약을_통과한다(prediction):
    path = prediction["output_dir"] / "predictions.csv"
    with path.open(encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)
        fieldnames = reader.fieldnames

    columns = resolve_columns(fieldnames)
    mapping = load_product_mapping(CONFIG_DIR / "service_product_mapping.csv")
    items, rejected, _ = normalize_rows(
        rows,
        columns,
        mapping,
        base_date=date.fromisoformat("2026-09-16"),
        threshold_percent=2.0,
    )

    assert rejected == []
    assert len(items) == len(prediction["items"]) * 7
    assert {item["modelVersion"] for item in items} == {"catboost-20260917-v1"}
    # 방향 계산은 AI 가 추가한 컬럼에서 나와야 한다.
    assert columns["latest_price"] == "retail_latest_available"


# ----------------------------------------------------------------------
# 가격 Gold 가 날씨 예보보다 뒤처졌을 때
#
# as_of_date 격자는 날씨 예보가 만든다. 가격이 며칠 늦어도 마지막으로 구할 수
# 있던 소매가를 기준으로 예측은 나와야 하고, 낡은 정도가 나이에 반영돼야 한다.
# ----------------------------------------------------------------------
def test_가격이_늦어도_전_품목_예측이_나온다(prediction_with_stale_price):
    result = prediction_with_stale_price

    assert result["run_report"]["item_count"] == len(result["items"])
    assert result["run_report"]["prediction_rows"] == len(result["items"]) * 7
    assert result["metadata"]["baseline_skipped_item_codes"] == []


def test_가격이_늦어도_기준일은_날씨_예보를_따른다(prediction_with_stale_price):
    # 기준일이 가격 쪽으로 밀리면 이미 지난 날짜를 예측하게 된다.
    result = prediction_with_stale_price

    assert result["run_report"]["base_date"] == "2026-09-16"
    assert result["destination"] == f"{ROOT}/gold/predictions/base_date=2026-09-16"


def test_늦어진_날수만큼_기준가_나이가_늘어난다(prediction_with_stale_price):
    path = prediction_with_stale_price["output_dir"] / "predictions.csv"
    with path.open(encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))

    ages = {float(row["reference_price_age_days"]) for row in rows}
    # 가격이 3일 늦었으므로 딱 붙었을 때(1일)보다 3일 더 낡았다.
    assert ages == {4.0}, ages


def test_기준가가_있으면_아무_품목도_건너뛰지_않는다(prediction):
    assert prediction["metadata"]["baseline_skipped_item_codes"] == []
