from dags.daily_weather_silver_processing import (
    EXPECTED_BRONZE_FILE_COUNTS,
    hdfs_uri,
    spark_submit_command,
)


def test_weather_bronze_counts_follow_d12_and_d3_issue_contract():
    assert EXPECTED_BRONZE_FILE_COUNTS == {
        "asos": 97,
        "short_d12": 201,
        "short_d3": 101,
        "mid": 5,
    }


def test_weather_spark_submit_uses_replication_and_driver_host(monkeypatch):
    monkeypatch.setenv("SPARK_MASTER_URL", "spark://spark-master:7077")
    monkeypatch.setenv("HDFS_REPLICATION", "2")

    command = spark_submit_command("weather.py", ["--mode", "overwrite"])

    assert "spark.hadoop.dfs.replication=2" in command
    assert "spark.driver.host=airflow-scheduler" in command
    assert command[-3:] == [
        "/opt/airflow/spark-jobs/weather.py",
        "--mode",
        "overwrite",
    ]


def test_hdfs_uri_preserves_double_slash(monkeypatch):
    monkeypatch.setenv("HDFS_RPC_URL", "hdfs://namenode:9000")

    assert hdfs_uri("/nongdam/dev/silver/weather") == (
        "hdfs://namenode:9000/nongdam/dev/silver/weather"
    )


def test_weather_spark_submit_distributes_python_package(monkeypatch):
    monkeypatch.setenv("SPARK_MASTER_URL", "spark://spark-master:7077")

    command = spark_submit_command(
        "weather.py",
        ["--mode", "overwrite"],
        "/tmp/nongdam_mvp_pipeline.zip",
    )

    py_files_index = command.index("--py-files")
    assert command[py_files_index + 1] == "/tmp/nongdam_mvp_pipeline.zip"
    assert py_files_index < command.index("/opt/airflow/spark-jobs/weather.py")
