import importlib.util
import json
from datetime import date
from pathlib import Path

import pytest
from pyspark.sql import SparkSession

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def load_module(name, filename):
    path = PROJECT_ROOT / "spark-jobs" / filename
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ASOS_SILVER = load_module("build_asos_silver", "build_asos_silver.py")
WEATHER_GOLD = load_module(
    "build_regional_weather_daily_gold", "build_regional_weather_daily_gold.py"
)


@pytest.fixture(scope="module")
def spark():
    session = (
        SparkSession.builder.master("local[1]")
        .appName("test-asos-weather-layers")
        .getOrCreate()
    )
    yield session
    session.stop()


def weather_row(weather_date, *, avg="20", minimum="10", maximum="30", rain=""):
    return {
        "stnId": "108",
        "stnNm": "서울",
        "tm": weather_date,
        "avgTa": avg,
        "minTa": minimum,
        "maxTa": maximum,
        "sumRn": rain,
        "mi10MaxRn": "",
        "hr1MaxRn": "",
        "sumRnDur": "",
        "iscs": "",
    }


def test_asos_silver_preserves_blank_rain_meaning_and_invalid_temperature(spark):
    dry = weather_row("2025-01-01")
    trace = weather_row("2025-01-02")
    trace["iscs"] = "{눈}1010-1020."
    invalid_temperature = weather_row(
        "2025-01-03", avg="5", minimum="10", maximum="20", rain="1.5"
    )
    bronze = spark.read.json(
        spark.sparkContext.parallelize(
            [
                json.dumps(
                    {
                        "metadata": {"collected_at": "2026-09-01T00:00:00+09:00"},
                        "rows": [dry, trace, invalid_temperature],
                    },
                    ensure_ascii=False,
                )
            ]
        )
    )
    mapping = spark.createDataFrame(
        [("108", 1, "서울", "MAPPED", "station_v1")],
        (
            "mapping_station_id string, mapping_region_code int, "
            "mapping_region_name string, mapping_status string, mapping_version string"
        ),
    )

    rows = {
        row.weather_date: row
        for row in ASOS_SILVER.build_asos_silver(bronze, mapping).collect()
    }

    assert rows[date(2025, 1, 1)].rainfall_mm == pytest.approx(0.0)
    assert rows[date(2025, 1, 1)].rainfall_quality_flag == "BLANK_DRY_AS_ZERO"
    assert rows[date(2025, 1, 2)].rainfall_mm == pytest.approx(0.0)
    assert rows[date(2025, 1, 2)].rainfall_quality_flag == "BLANK_TRACE_AS_ZERO"
    assert rows[date(2025, 1, 3)].avg_temp is None
    assert rows[date(2025, 1, 3)].min_temp is None
    assert rows[date(2025, 1, 3)].max_temp is None
    assert (
        rows[date(2025, 1, 3)].temperature_quality_flag == "INVALID_TEMPERATURE_ORDER"
    )
    assert rows[date(2025, 1, 3)].raw_avg_temp == "5"


def test_regional_gold_uses_mean_extremes_and_rainfall_distribution(spark):
    silver = spark.createDataFrame(
        [
            (date(2025, 1, 1), "108", 1, 10.0, 5.0, 20.0, 0.0),
            (date(2025, 1, 1), "109", 1, 20.0, 8.0, 30.0, 10.0),
        ],
        (
            "weather_date date, station_id string, region_code int, "
            "avg_temp double, min_temp double, max_temp double, rainfall_mm double"
        ),
    )
    expected_station_counts = spark.createDataFrame(
        [(1, 2)], "region_code int, expected_station_count long"
    )
    region_master = spark.createDataFrame(
        [(1, "서울")], "region_code int, region_name string"
    )

    gold, quality = WEATHER_GOLD.build_regional_weather_gold(
        silver,
        expected_station_counts,
        region_master,
        date(2025, 1, 1),
        date(2025, 1, 1),
    )
    row = gold.first()
    quality_row = quality.first()

    assert row.avg_temp == pytest.approx(15.0)
    assert row.min_temp == pytest.approx(5.0)
    assert row.max_temp == pytest.approx(30.0)
    assert row.rainfall_mean == pytest.approx(5.0)
    assert row.rainfall_max == pytest.approx(10.0)
    assert quality_row.observed_station_count == 2
    assert quality_row.station_coverage == pytest.approx(1.0)
    assert quality_row.weather_quality_status == "COMPLETE"


def test_weather_contract_and_versions_are_explicit():
    assert ASOS_SILVER.ASOS_SILVER_VERSION == "mvp_asos_silver_v1"
    assert WEATHER_GOLD.WEATHER_GOLD_VERSION == "mvp_regional_weather_daily_v1"
    assert WEATHER_GOLD.OUTPUT_FIELDS == (
        "weather_date",
        "region_code",
        "avg_temp",
        "min_temp",
        "max_temp",
        "rainfall_mean",
        "rainfall_max",
    )
    assert WEATHER_GOLD.validate_date_range("2025-01-01", "2025-01-02") == (
        date(2025, 1, 1),
        date(2025, 1, 2),
    )
