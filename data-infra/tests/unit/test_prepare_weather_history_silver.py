import importlib.util
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from pyspark.sql import SparkSession

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SEOUL_TZ = ZoneInfo("Asia/Seoul")


def load_module():
    path = PROJECT_ROOT / "spark-jobs" / "prepare_weather_history_silver.py"
    spec = importlib.util.spec_from_file_location(
        "prepare_weather_history_silver", path
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MODULE = load_module()


@pytest.fixture(scope="module")
def spark():
    session = (
        SparkSession.builder.master("local[1]")
        .appName("test-prepare-weather-history-silver")
        .config("spark.sql.session.timeZone", "Asia/Seoul")
        .getOrCreate()
    )
    yield session
    session.stop()


def test_filter_history_keeps_only_requested_hour_horizon_and_range(spark):
    rows = [
        (datetime(2025, 1, 1, 8, tzinfo=SEOUL_TZ), 1),
        (datetime(2025, 1, 1, 8, tzinfo=SEOUL_TZ), 2),
        (datetime(2025, 1, 1, 8, tzinfo=SEOUL_TZ), 3),
        (datetime(2025, 1, 1, 23, tzinfo=SEOUL_TZ), 3),
        (datetime(2024, 12, 31, 8, tzinfo=SEOUL_TZ), 1),
    ]
    dataframe = spark.createDataFrame(
        rows, "forecast_issued_at timestamp, horizon_day int"
    )

    result = MODULE.filter_history(
        dataframe,
        date(2025, 1, 1),
        date(2025, 1, 1),
        issue_hour=8,
        horizons=(1, 2),
    )

    assert [row.horizon_day for row in result.orderBy("horizon_day").collect()] == [
        1,
        2,
    ]
