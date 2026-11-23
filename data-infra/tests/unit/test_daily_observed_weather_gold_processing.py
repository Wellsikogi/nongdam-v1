from dags.daily_observed_weather_gold_processing import (
    hdfs_uri,
    spark_submit_command,
)


def test_observed_weather_gold_spark_command_uses_cluster_settings(monkeypatch):
    monkeypatch.setenv("SPARK_MASTER_URL", "spark://spark-master:7077")
    monkeypatch.setenv("HDFS_REPLICATION", "2")

    command = spark_submit_command(
        "build_regional_weather_daily_gold.py",
        ["--mode", "overwrite"],
    )

    assert "spark.hadoop.dfs.replication=2" in command
    assert "spark.driver.host=airflow-scheduler" in command
    assert command[-3:] == [
        "/opt/airflow/spark-jobs/build_regional_weather_daily_gold.py",
        "--mode",
        "overwrite",
    ]


def test_observed_weather_gold_hdfs_uri(monkeypatch):
    monkeypatch.setenv("HDFS_RPC_URL", "hdfs://namenode:9000")

    assert hdfs_uri("/nongdam/dev/gold/weather/observed") == (
        "hdfs://namenode:9000/nongdam/dev/gold/weather/observed"
    )
