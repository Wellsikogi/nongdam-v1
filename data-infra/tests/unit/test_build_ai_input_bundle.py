"""Gold → AI 입력 번들 변환 검증.

이 단계가 조용히 틀어지면 예측이 아예 안 나가거나(품목 불일치), 하루 늦은
기준일로 나간다. 그래서 "합쳐진다"보다 **범위와 기준일**을 촘촘히 확인한다.
"""

import io
from pathlib import PurePosixPath

import pandas as pd
import pytest

from mvp_pipeline.build_ai_input_bundle import (
    build_bundle,
    deduplicate,
    read_active_items,
    require_columns,
    resolve_base_date,
)


class FakeHdfs:
    """경로 → 바이트 사전을 WebHdfsClient 처럼 보이게 감싼다."""

    def __init__(self, files):
        self.files = dict(files)

    def list_status(self, hdfs_path):
        prefix = str(PurePosixPath(hdfs_path)).rstrip("/") + "/"
        entries = {}
        for path in self.files:
            if not path.startswith(prefix):
                continue
            remainder = path[len(prefix) :]
            head, _, tail = remainder.partition("/")
            entries[head] = "DIRECTORY" if tail else "FILE"
        return [
            {"pathSuffix": name, "type": kind} for name, kind in sorted(entries.items())
        ]

    def open_bytes(self, hdfs_path):
        return self.files[str(hdfs_path)]


def as_csv(frame):
    return frame.to_csv(index=False).encode("utf-8-sig")


def as_parquet(frame):
    buffer = io.BytesIO()
    frame.to_parquet(buffer, index=False)
    return buffer.getvalue()


ROOT = "/nongdam/test"


def price_rows(dates, item_code, retail):
    return pd.DataFrame(
        {
            "date": dates,
            "item_code": [item_code] * len(dates),
            "retail_price_mean": [retail] * len(dates),
            "wholesale_price_mean": [retail * 0.7] * len(dates),
        }
    )


def weather_rows(dates):
    return pd.DataFrame(
        {
            "weather_date": dates,
            "region_code": [1] * len(dates),
            "avg_temp": [20.0] * len(dates),
            "min_temp": [15.0] * len(dates),
            "max_temp": [25.0] * len(dates),
            "rainfall_mean": [0.0] * len(dates),
            "rainfall_max": [0.0] * len(dates),
        }
    )


def forecast_rows(issued_at, valid_dates):
    return pd.DataFrame(
        {
            "forecast_issued_at": [issued_at] * len(valid_dates),
            "forecast_valid_date": valid_dates,
            "region_code": [1] * len(valid_dates),
            "forecast_avg_temp": [20.0] * len(valid_dates),
            "forecast_min_temp": [15.0] * len(valid_dates),
            "forecast_max_temp": [25.0] * len(valid_dates),
            "forecast_rainfall": [0.0] * len(valid_dates),
            "forecast_rain_probability": [10.0] * len(valid_dates),
        }
    )


def shipment_rows(item_code):
    return pd.DataFrame(
        {
            "shipment_month": ["2026-08-01"],
            "item_code": [item_code],
            "region_code": [1],
            "shipment_qty_kg": [1000.0],
            "shipment_share": [1.0],
            "shipment_available_at": ["2026-09-04T06:00:00Z"],
        }
    )


def build_files(*, extra_price=None, forecast_issued="2026-09-16T14:00:00Z"):
    files = {
        f"{ROOT}/gold/price_daily/backfill/20230801_20260731/part-0.csv": as_csv(
            price_rows(["2026-09-14", "2026-09-15"], "CABBAGE", 3000.0)
        ),
        f"{ROOT}/gold/price_daily/date=2026-09-15/part-0.csv": as_csv(
            price_rows(["2026-09-15"], "CABBAGE", 3100.0)
        ),
        f"{ROOT}/gold/weather/history/observed/part-0.parquet": as_parquet(
            weather_rows(["2026-09-14", "2026-09-15"])
        ),
        f"{ROOT}/gold/weather/observed/date=2026-09-15/part-0.parquet": as_parquet(
            weather_rows(["2026-09-15"])
        ),
        f"{ROOT}/gold/weather/history/forecast/forecast_issue_year=2026/part-0.parquet": as_parquet(
            forecast_rows("2026-09-10T14:00:00Z", ["2026-09-11"])
        ),
        f"{ROOT}/gold/weather/forecast/issue=20260916/forecast_issue_year=2026/part-0.parquet": (
            as_parquet(forecast_rows(forecast_issued, ["2026-09-17"]))
        ),
        f"{ROOT}/gold/regional_shipment_monthly/year=2026/month=08/part-0.parquet": (
            as_parquet(shipment_rows("CABBAGE"))
        ),
    }
    if extra_price is not None:
        files[f"{ROOT}/gold/price_daily/date=2026-09-16/part-0.csv"] = as_csv(
            extra_price
        )
    return files


@pytest.fixture
def config_dir(tmp_path):
    scope = tmp_path / "operational_item_scope.csv"
    scope.write_text(
        "item_code,item_name,is_active\nCABBAGE,배추,true\nSESAME,참깨,false\n",
        encoding="utf-8",
    )
    regions = tmp_path / "region_master.csv"
    regions.write_text("region_code,region_name\n1,서울\n", encoding="utf-8")
    return scope, regions


def run_build(tmp_path, config_dir, files):
    scope, regions = config_dir
    return build_bundle(
        FakeHdfs(files),
        hdfs_root=ROOT,
        output_dir=str(tmp_path / "bundle"),
        item_scope_path=str(scope),
        region_master_path=str(regions),
    )


# ----------------------------------------------------------------------
# 품목 범위
# ----------------------------------------------------------------------
def test_item_master는_활성_품목만_담는다(config_dir):
    scope, _ = config_dir

    items = read_active_items(scope)

    assert list(items["item_code"]) == ["CABBAGE"]
    assert "SESAME" not in set(items["item_code"])


def test_비활성_품목은_Gold에_있어도_번들에서_빠진다(tmp_path, config_dir):
    # 예측기는 학습 품목과 입력 품목이 다르면 추론을 거부한다. 참깨가 Gold 에
    # 남아 있어도 번들에는 들어가면 안 된다.
    files = build_files()
    files[f"{ROOT}/gold/price_daily/date=2026-09-16/part-0.csv"] = as_csv(
        pd.concat(
            [
                price_rows(["2026-09-16"], "CABBAGE", 3200.0),
                price_rows(["2026-09-16"], "SESAME", 9000.0),
            ],
            ignore_index=True,
        )
    )

    run_build(tmp_path, config_dir, files)

    price = pd.read_csv(tmp_path / "bundle" / "price_daily.csv", encoding="utf-8-sig")
    assert set(price["item_code"]) == {"CABBAGE"}


def test_활성_품목이_없으면_멈춘다(tmp_path):
    scope = tmp_path / "scope.csv"
    scope.write_text(
        "item_code,item_name,is_active\nSESAME,참깨,false\n", encoding="utf-8"
    )

    with pytest.raises(RuntimeError, match="활성 품목"):
        read_active_items(scope)


# ----------------------------------------------------------------------
# 파티션 병합
# ----------------------------------------------------------------------
def test_백필과_일별_파티션을_합친다(tmp_path, config_dir):
    run_build(tmp_path, config_dir, build_files())

    price = pd.read_csv(tmp_path / "bundle" / "price_daily.csv", encoding="utf-8-sig")
    assert sorted(price["date"]) == ["2026-09-14", "2026-09-15"]


def test_같은_날짜가_겹치면_일별_파티션_값이_이긴다(tmp_path, config_dir):
    # 백필은 3000, 일별 재처리분은 3100 이다. 나중에 읽은 일별 값이 남아야 한다.
    run_build(tmp_path, config_dir, build_files())

    price = pd.read_csv(tmp_path / "bundle" / "price_daily.csv", encoding="utf-8-sig")
    latest = price.loc[price["date"] == "2026-09-15", "retail_price_mean"]
    assert list(latest) == [3100.0]


def test_여섯_개_파일을_모두_만든다(tmp_path, config_dir):
    run_build(tmp_path, config_dir, build_files())

    produced = {path.name for path in (tmp_path / "bundle").glob("*.csv")}
    assert produced == {
        "item_master.csv",
        "region_master.csv",
        "price_daily.csv",
        "regional_weather_daily.csv",
        "regional_weather_forecast.csv",
        "regional_shipment_monthly.csv",
    }


# ----------------------------------------------------------------------
# 기준일
# ----------------------------------------------------------------------
def test_기준일은_예보_발표일을_KST로_바꿔_정한다(tmp_path, config_dir):
    # 14:00Z 는 KST 23:00 이라 같은 날이다.
    report = run_build(tmp_path, config_dir, build_files())

    assert report["expected_base_date"] == "2026-09-16"


def test_UTC_자정을_넘긴_발표는_다음_날_기준이_된다(tmp_path, config_dir):
    # 15:30Z 는 KST 다음 날 00:30 이다. UTC 로 계산하면 하루 밀린다.
    report = run_build(
        tmp_path, config_dir, build_files(forecast_issued="2026-09-16T15:30:00Z")
    )

    assert report["expected_base_date"] == "2026-09-17"


def test_발표시각을_못_읽으면_멈춘다():
    frame = pd.DataFrame({"forecast_issued_at": [None, ""]})

    with pytest.raises(RuntimeError, match="발표시각"):
        resolve_base_date(frame)


# ----------------------------------------------------------------------
# 계약 위반
# ----------------------------------------------------------------------
def test_필수_컬럼이_없으면_번들을_쓰기_전에_멈춘다():
    frame = pd.DataFrame({"date": ["2026-09-16"], "item_code": ["CABBAGE"]})

    with pytest.raises(RuntimeError, match="필수 컬럼"):
        require_columns("price_daily", frame)


def test_Gold가_비어_있으면_멈춘다():
    with pytest.raises(RuntimeError, match="읽은 행이 없습니다"):
        require_columns("price_daily", pd.DataFrame())


def test_중복_제거는_키_기준으로_마지막_값을_남긴다():
    frame = pd.DataFrame(
        {
            "date": ["2026-09-15", "2026-09-15"],
            "item_code": ["CABBAGE", "CABBAGE"],
            "retail_price_mean": [3000.0, 3100.0],
        }
    )

    deduped, removed = deduplicate("price_daily", frame)

    assert removed == 1
    assert list(deduped["retail_price_mean"]) == [3100.0]
