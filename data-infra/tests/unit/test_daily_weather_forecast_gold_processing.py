from datetime import date

from dags.daily_weather_forecast_gold_processing import (
    forecast_paths,
    hdfs_uri,
    spark_submit_command,
)


def test_forecast_gold_paths_follow_issue_time_contract(monkeypatch):
    monkeypatch.setenv("HDFS_ROOT", "/nongdam/dev")

    paths = forecast_paths(date(2026, 9, 7))

    assert paths["short_d12_silver"].endswith("issue=2026090708")
    assert paths["short_d3_silver"].endswith("issue=2026090723")
    assert paths["mid_silver"].endswith("issue=2026090706")
    assert paths["gold_path"].endswith("issue=20260907")
    assert paths["weather_silver_run_manifest"].endswith(
        "run_date=2026-09-07/_pipeline_manifest.json"
    )


def test_forecast_gold_spark_command_uses_cluster_settings(monkeypatch):
    monkeypatch.setenv("SPARK_MASTER_URL", "spark://spark-master:7077")
    monkeypatch.setenv("HDFS_REPLICATION", "2")

    command = spark_submit_command(
        "build_regional_weather_forecast_gold.py",
        ["--mode", "overwrite"],
    )

    assert "spark.hadoop.dfs.replication=2" in command
    assert "spark.driver.host=airflow-scheduler" in command
    assert command[-3:] == [
        "/opt/airflow/spark-jobs/build_regional_weather_forecast_gold.py",
        "--mode",
        "overwrite",
    ]


def test_forecast_gold_hdfs_uri(monkeypatch):
    monkeypatch.setenv("HDFS_RPC_URL", "hdfs://namenode:9000")

    assert hdfs_uri("/nongdam/dev/gold/weather/forecast") == (
        "hdfs://namenode:9000/nongdam/dev/gold/weather/forecast"
    )
