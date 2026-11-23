from dags.daily_price_silver_processing import (
    daily_price_silver_processing,
    spark_submit_command,
)


def test_price_spark_submit_uses_cluster_and_hdfs_replication(monkeypatch):
    monkeypatch.setenv("SPARK_MASTER_URL", "spark://spark-master:7077")
    monkeypatch.setenv("HDFS_REPLICATION", "2")

    command = spark_submit_command("build_price_silver.py", ["--mode", "overwrite"])

    assert "spark.hadoop.dfs.replication=2" in command
    assert "spark.driver.host=airflow-scheduler" in command
    assert command[-3:] == [
        "/opt/airflow/spark-jobs/build_price_silver.py",
        "--mode",
        "overwrite",
    ]


def test_price_silver_is_triggered_after_bronze_instead_of_by_clock():
    assert daily_price_silver_processing().schedule is None
