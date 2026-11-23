from dags.daily_silver_processing import (
    auction_data_branch,
    auction_processing_branch,
    silver_validation_arguments,
    spark_submit_command,
)


def test_auction_data_branch_processes_non_empty_input():
    assert auction_data_branch({"bronze_row_count": 1}) == "build_base_silver"


def test_auction_data_branch_finalizes_empty_input_without_spark():
    assert auction_data_branch({"bronze_row_count": 0}) == "finalize_empty_silver"


def test_auction_processing_branch_keeps_saturday_and_skips_sunday():
    assert auction_processing_branch({"auction_trading_day": True}) == (
        "validate_hdfs_inputs"
    )
    assert auction_processing_branch({"auction_trading_day": False}) == (
        "auction_not_trading_day"
    )


def test_spark_submit_command_matches_hdfs_replication(monkeypatch):
    monkeypatch.setenv("HDFS_REPLICATION", "2")

    command = spark_submit_command("example.py", ["--input", "hdfs:///bronze"])

    assert "spark.hadoop.dfs.replication=2" in command
    assert command[-3:] == [
        "/opt/airflow/spark-jobs/example.py",
        "--input",
        "hdfs:///bronze",
    ]


def test_spark_submit_command_uses_local_master_without_driver_host(monkeypatch):
    monkeypatch.setenv("SPARK_MASTER_URL", "local[2]")

    command = spark_submit_command("example.py", [])

    assert "spark.driver.host=airflow-scheduler" not in command
    assert command[-1] == "/opt/airflow/spark-jobs/example.py"


def test_daily_validation_keeps_unknown_varieties_as_warning(monkeypatch):
    monkeypatch.delenv("AUCTION_REQUIRE_KNOWN_VARIETIES", raising=False)

    arguments = silver_validation_arguments("hdfs:///silver", "/tmp/report.json")

    assert "--require-known-varieties" not in arguments


def test_daily_validation_can_enable_strict_unknown_variety_check(monkeypatch):
    monkeypatch.setenv("AUCTION_REQUIRE_KNOWN_VARIETIES", "true")

    arguments = silver_validation_arguments("hdfs:///silver", "/tmp/report.json")

    assert "--require-known-varieties" in arguments
