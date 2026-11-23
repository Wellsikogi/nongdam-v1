import json
from types import SimpleNamespace

from mvp_pipeline.finalize_price_after_2022 import (
    build_gold_command,
    build_weight_command,
    compare_reports,
    enriched_month_ready,
)


def args(tmp_path):
    return SimpleNamespace(
        spark_master="local[4]",
        driver_memory="4g",
        shuffle_partitions=16,
        enriched_root=tmp_path / "enriched",
        quality_root=tmp_path / "quality",
        retail_weight_dir=tmp_path / "retail",
        wholesale_weight_dir=tmp_path / "wholesale",
        price_output=tmp_path / "price.csv",
        price_report=tmp_path / "price.json",
    )


def test_enriched_month_ready_requires_success_and_clean_report(tmp_path):
    output = tmp_path / "enriched/year=2022/month=01"
    output.mkdir(parents=True)
    (output / "_SUCCESS").touch()
    quality = tmp_path / "quality"
    quality.mkdir()
    (quality / "auction_enriched_silver_2022_01_validation.json").write_text(
        json.dumps({"validation_errors": {"duplicate": 0}}), encoding="utf-8"
    )

    ready, reason = enriched_month_ready(tmp_path / "enriched", quality, 2022, 1)

    assert ready is True
    assert reason == "pass"


def test_commands_use_only_2022_for_2023_weights_and_prior_mode(tmp_path):
    options = args(tmp_path)

    weight_command = build_weight_command(options, 2023, "2022-01-01", "2022-12-31")
    gold_command = build_gold_command(options)

    assert "2022-01-01" in weight_command
    assert "2022-12-31" in weight_command
    assert "2023" in weight_command
    assert "PRIOR_YEARS_PRODUCTION" in gold_command
    assert "2023-08-01" in gold_command
    assert "STRAWBERRY" in gold_command


def test_2025_weight_command_uses_three_completed_prior_years(tmp_path):
    options = args(tmp_path)

    weight_command = build_weight_command(options, 2025, "2022-01-01", "2024-12-31")

    assert "2022-01-01" in weight_command
    assert "2024-12-31" in weight_command
    assert "2025" in weight_command


def test_compare_reports_calculates_missing_and_fallback_changes():
    before = {
        "no_prior_weight_history_row_count": 100,
        "cold_start_fallback_row_counts": {"retail": 80, "wholesale": 70},
        "missing_value_counts": {
            "retail_price_mean": 50,
            "wholesale_price_mean": 40,
        },
    }
    after = {
        "no_prior_weight_history_row_count": 0,
        "cold_start_fallback_row_counts": {"retail": 0, "wholesale": 0},
        "missing_value_counts": {
            "retail_price_mean": 30,
            "wholesale_price_mean": 35,
        },
    }

    result = compare_reports(before, after)

    assert result["no_prior_weight_history_rows"]["change"] == -100
    assert result["retail_cold_start_rows"]["change"] == -80
    assert result["wholesale_missing_rows"]["change"] == -5
