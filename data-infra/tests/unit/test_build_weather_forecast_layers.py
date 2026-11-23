import importlib.util
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from pyspark.sql import SparkSession
from pyspark.sql import functions as F

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SEOUL_TZ = ZoneInfo("Asia/Seoul")


def load_module(name, filename):
    path = PROJECT_ROOT / "spark-jobs" / filename
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MID = load_module(
    "build_mid_forecast_regional_silver",
    "build_mid_forecast_regional_silver.py",
)
SHORT = load_module(
    "build_short_forecast_daily_grid_silver",
    "build_short_forecast_daily_grid_silver.py",
)
GOLD = load_module(
    "build_regional_weather_forecast_gold",
    "build_regional_weather_forecast_gold.py",
)


@pytest.fixture(scope="module")
def spark():
    session = (
        SparkSession.builder.master("local[1]")
        .appName("test-weather-forecast-layers")
        .config("spark.sql.session.timeZone", "Asia/Seoul")
        .getOrCreate()
    )
    yield session
    session.stop()


def parsed_lines(spark, values, path):
    return (
        spark.createDataFrame([(value,) for value in values], "value string")
        .withColumn("path", F.lit(path))
        .withColumn("parts", F.split("value", ","))
    )


def test_short_grid_mapping_is_loaded_by_spark(tmp_path, spark):
    mapping_path = tmp_path / "forecast_grid_mapping.csv"
    mapping_path.write_text(
        "region_code,region_name,nx,ny,grid_flat_index,"
        "forecast_grid_mapping_version\n"
        "1,서울,60,127,18833,mvp_forecast_grid_mapping_v1\n",
        encoding="utf-8",
    )

    rows = SHORT.load_grid_mapping(spark, str(mapping_path))

    assert rows == [
        {
            "region_code": 1,
            "region_name": "서울",
            "nx": 60,
            "ny": 127,
            "grid_flat_index": 18833,
        }
    ]


def test_short_local_input_expansion_selects_only_requested_issue_hour(tmp_path):
    root = tmp_path / "short_forecast_grid"
    for issue in ("2025010108", "2025010123", "2025010223"):
        (root / f"issue={issue}").mkdir(parents=True)

    selected = SHORT.expand_local_issue_inputs(
        [str(root)], "2025-01-01", "2025-01-02", 23
    )

    assert selected == [
        str(root / "issue=2025010123"),
        str(root / "issue=2025010223"),
    ]


def test_short_local_input_expansion_rejects_missing_issue(tmp_path):
    root = tmp_path / "short_forecast_grid"
    (root / "issue=2025010123").mkdir(parents=True)

    with pytest.raises(RuntimeError, match="count=1"):
        SHORT.expand_local_issue_inputs([str(root)], "2025-01-01", "2025-01-02", 23)


def test_mid_parsers_keep_d3_to_d7_and_numeric_contract(spark):
    temperature_values = [
        f"T1,202501010600,2025010{day}0000,A01,109,2,{day}.0,{day + 10}.0"
        for day in range(4, 9)
    ]
    land_values = [
        f"L1,202501010600,2025010{day}0000,A02,109,2,WB03,WB00,없음,구름많음,{day * 10}"
        for day in range(4, 9)
    ]
    temperature = MID.parse_temperature(
        parsed_lines(
            spark, temperature_values, "issue=2025010106/mid_temperature_raw.txt"
        )
    )
    land = MID.parse_land(
        parsed_lines(spark, land_values, "issue=2025010106/mid_land_raw.txt")
    )

    assert {row.horizon_day for row in temperature.collect()} == {3, 4, 5, 6, 7}
    assert {row.horizon_day for row in land.collect()} == {3, 4, 5, 6, 7}
    assert temperature.orderBy("horizon_day").first().source_min_temp == 4.0
    assert land.orderBy("horizon_day").first().source_rain_probability == 40.0


def test_mid_silver_uses_temperature_extremes_and_max_rain_probability(spark):
    issue = datetime(2025, 1, 1, 6)
    temperature = spark.createDataFrame(
        [("T1", issue, date(2025, 1, day), day - 1, 5.0, 15.0) for day in range(4, 9)]
        + [
            ("T2", issue, date(2025, 1, day), day - 1, 3.0, 18.0) for day in range(4, 9)
        ],
        (
            "source_region_id string, forecast_issued_at timestamp, "
            "forecast_valid_date date, horizon_day int, "
            "source_min_temp double, source_max_temp double"
        ),
    )
    land = spark.createDataFrame(
        [("L1", issue, date(2025, 1, day), day - 1, 20.0) for day in range(4, 9)]
        + [("L1", issue, date(2025, 1, day), day - 1, 60.0) for day in range(4, 9)],
        (
            "source_region_id string, forecast_issued_at timestamp, "
            "forecast_valid_date date, horizon_day int, "
            "source_rain_probability double"
        ),
    )
    mapping = spark.createDataFrame(
        [
            ("mid_temperature", "T1", 1, "서울"),
            ("mid_temperature", "T2", 1, "서울"),
            ("mid_land", "L1", 1, "서울"),
        ],
        "source_dataset string, source_region_id string, region_code int, region_name string",
    )
    region_master = spark.createDataFrame(
        [(1, "서울")], "region_code int, region_name string"
    )

    silver, _ = MID.build_mid_forecast_silver(
        temperature,
        land,
        mapping,
        region_master,
        date(2025, 1, 1),
        date(2025, 1, 1),
    )
    row = silver.orderBy("horizon_day").first()

    assert silver.count() == 5
    assert row.forecast_avg_temp is None
    assert row.forecast_min_temp == pytest.approx(3.0)
    assert row.forecast_max_temp == pytest.approx(18.0)
    assert row.forecast_rainfall is None
    assert row.forecast_rain_probability == pytest.approx(60.0)
    assert row.forecast_quality_status == "COMPLETE"


def test_gold_aggregates_short_grids_and_preserves_mid_contract(spark):
    short_d12_issue = datetime(2025, 1, 1, 8, tzinfo=SEOUL_TZ)
    short_d3_issue = datetime(2025, 1, 1, 23, tzinfo=SEOUL_TZ)
    short_d12_rows = []
    for horizon in (1, 2):
        valid_date = date(2025, 1, horizon + 1)
        short_d12_rows.extend(
            [
                (
                    short_d12_issue,
                    valid_date,
                    horizon,
                    1,
                    "서울",
                    10,
                    10.0,
                    5.0,
                    20.0,
                    2.0,
                ),
                (
                    short_d12_issue,
                    valid_date,
                    horizon,
                    1,
                    "서울",
                    20,
                    20.0,
                    7.0,
                    30.0,
                    4.0,
                ),
            ]
        )
    short_d3_rows = [
        (short_d3_issue, date(2025, 1, 4), 3, 1, "서울", 10, 11.0, 6.0, 21.0, 3.0),
        (short_d3_issue, date(2025, 1, 4), 3, 1, "서울", 20, 21.0, 8.0, 31.0, 5.0),
    ]
    short_schema = (
        "forecast_issued_at timestamp, forecast_valid_date date, horizon_day int, "
        "region_code int, region_name string, grid_flat_index int, "
        "forecast_avg_temp double, forecast_min_temp double, "
        "forecast_max_temp double, forecast_rainfall double"
    )
    short_d12_silver = spark.createDataFrame(
        short_d12_rows,
        short_schema,
    )
    short_d3_silver = spark.createDataFrame(
        short_d3_rows,
        (short_schema),
    )
    mid_issue = datetime(2025, 1, 1, 6, tzinfo=SEOUL_TZ)
    mid_silver = spark.createDataFrame(
        [
            (
                mid_issue,
                2025,
                date(2025, 1, horizon + 1),
                horizon,
                1,
                "서울",
                None,
                3.0,
                18.0,
                None,
                60.0,
                2,
                0,
                2,
                1,
                1,
                1.0,
                1.0,
                "COMPLETE",
                "mvp_mid_forecast_region_mapping_v1",
                "mvp_mid_forecast_bronze_v1",
                "mvp_mid_forecast_regional_silver_v2",
                "v0.2",
            )
            for horizon in (3, 4, 5, 6, 7)
        ],
        (
            "forecast_issued_at timestamp, forecast_issue_year int, "
            "forecast_valid_date date, horizon_day int, region_code int, "
            "region_name string, forecast_avg_temp double, "
            "forecast_min_temp double, forecast_max_temp double, "
            "forecast_rainfall double, forecast_rain_probability double, "
            "temperature_source_count long, invalid_temperature_source_count long, "
            "expected_temperature_source_count long, "
            "land_source_count long, expected_land_source_count long, "
            "temperature_source_coverage double, land_source_coverage double, "
            "forecast_quality_status string, "
            "mid_forecast_region_mapping_version string, "
            "mid_forecast_bronze_version string, "
            "mid_forecast_silver_version string, data_contract_version string"
        ),
    )
    expected_counts = spark.createDataFrame(
        [(1, 2)], "region_code int, expected_source_count long"
    )

    gold = GOLD.build_gold(
        short_d12_silver,
        short_d3_silver,
        mid_silver,
        expected_counts,
    )
    short = gold.filter(F.col("horizon_day") == 1).first()
    day3 = gold.filter(F.col("horizon_day") == 3).first()
    mid = gold.filter(F.col("horizon_day") == 4).first()

    assert gold.count() == 7
    assert GOLD.duplicate_key_count(gold) == 0
    assert GOLD.duplicate_bundle_key_count(gold) == 0
    assert short.forecast_avg_temp == pytest.approx(15.0)
    assert short.forecast_min_temp == pytest.approx(5.0)
    assert short.forecast_max_temp == pytest.approx(30.0)
    assert short.forecast_rainfall == pytest.approx(3.0)
    assert short.forecast_rain_probability is None
    assert day3.forecast_avg_temp == pytest.approx(16.0)
    assert day3.forecast_min_temp == pytest.approx(6.0)
    assert day3.forecast_max_temp == pytest.approx(31.0)
    assert day3.forecast_rainfall == pytest.approx(4.0)
    assert day3.forecast_rain_probability is None
    day3_times = (
        gold.filter(F.col("horizon_day") == 3)
        .select(
            F.date_format("forecast_issued_at", "yyyy-MM-dd HH:mm").alias("issued"),
            F.date_format("source_forecast_issued_at", "yyyy-MM-dd HH:mm").alias(
                "source"
            ),
            F.date_format("bundle_available_at", "yyyy-MM-dd HH:mm").alias("available"),
        )
        .first()
    )
    assert day3_times.issued == "2025-01-01 23:00"
    assert day3_times.source == "2025-01-01 23:00"
    assert day3_times.available == "2025-01-01 23:00"
    assert mid.forecast_avg_temp is None
    assert mid.forecast_rainfall is None
    assert mid.forecast_rain_probability == pytest.approx(60.0)
    mid_source = (
        gold.filter(F.col("horizon_day") == 4)
        .select(
            F.date_format("source_forecast_issued_at", "yyyy-MM-dd HH:mm").alias(
                "source"
            )
        )
        .first()
    )
    assert mid_source.source == "2025-01-01 06:00"
    assert day3.forecast_source == "SHORT_GRID_23_D3"
    assert mid.forecast_source == "MID_REGIONAL"


def test_forecast_gold_columns_match_ai_contract():
    assert GOLD.WEATHER_FORECAST_GOLD_VERSION == "mvp_regional_weather_forecast_v3"
    assert GOLD.CONTRACT_FIELDS == (
        "forecast_issued_at",
        "forecast_valid_date",
        "region_code",
        "forecast_avg_temp",
        "forecast_min_temp",
        "forecast_max_temp",
        "forecast_rainfall",
        "forecast_rain_probability",
    )
