import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from mvp_pipeline.process_auction_backfill import (
    count_bronze_partitions,
    gold_output_complete,
    iter_months,
    output_complete,
    parse_month,
    partition_path,
    resolve_expected_partitions,
    spark_command,
)


def test_parse_month():
    assert parse_month("2023-08") == date(2023, 8, 1)


@pytest.mark.parametrize("value", ["202308", "23-08", "2023-8", "2023-13"])
def test_parse_month_rejects_invalid_value(value):
    with pytest.raises(ValueError, match="잘못된 월 형식"):
        parse_month(value)


def test_iter_months_crosses_year_boundary():
    assert list(iter_months(date(2023, 11, 1), date(2024, 2, 1))) == [
        date(2023, 11, 1),
        date(2023, 12, 1),
        date(2024, 1, 1),
        date(2024, 2, 1),
    ]


def test_partition_path():
    assert (
        partition_path(
            root=Path("data/root"),
            month=date(2026, 7, 1),
        ).as_posix()
        == "data/root/year=2026/month=07"
    )


def test_count_bronze_partitions_and_success_marker(tmp_path):
    month_path = tmp_path / "year=2026" / "month=07"
    first_market = month_path / "market=110001"
    second_market = month_path / "market=210001"
    first_market.mkdir(parents=True)
    second_market.mkdir(parents=True)
    (first_market / "item=APPLE.json").write_text("{}", encoding="utf-8")
    (first_market / "item=ONION.json").write_text("{}", encoding="utf-8")
    (second_market / "item=APPLE.json").write_text("{}", encoding="utf-8")

    assert count_bronze_partitions(month_path) == 3
    assert not output_complete(month_path)

    (month_path / "_SUCCESS").touch()
    assert output_complete(month_path)


def test_expected_partitions_uses_item_master_count(tmp_path):
    item_master = tmp_path / "item_master.csv"
    item_master.write_text(
        "item_code,item_name\nAPPLE,사과\nCABBAGE,배추\nPOTATO,감자\n",
        encoding="utf-8",
    )

    assert resolve_expected_partitions(item_master, 33) == 99
    assert resolve_expected_partitions(item_master, 33, override=12) == 12


def test_gold_output_complete_requires_current_contract_report(tmp_path):
    output = tmp_path / "gold"
    output.mkdir()
    (output / "_SUCCESS").touch()
    report = tmp_path / "gold-report.json"

    assert not gold_output_complete(output, report)

    report.write_text(
        json.dumps(
            {
                "shipment_gold_version": "old-version",
                "validation_errors": {},
            }
        ),
        encoding="utf-8",
    )
    assert not gold_output_complete(output, report)

    report.write_text(
        json.dumps(
            {
                "shipment_gold_version": "mvp_regional_shipment_v4",
                "validation_errors": {"unknown_as_zero_count": 0},
            }
        ),
        encoding="utf-8",
    )
    assert gold_output_complete(output, report)


def test_spark_command():
    args = SimpleNamespace(
        spark_master="local[4]",
        driver_memory="4g",
        shuffle_partitions=16,
    )

    command = spark_command(args, "job.py", ["--input", "data/input"])

    assert command == [
        "spark-submit",
        "--master",
        "local[4]",
        "--driver-memory",
        "4g",
        "--conf",
        "spark.sql.shuffle.partitions=16",
        "job.py",
        "--input",
        "data/input",
    ]
