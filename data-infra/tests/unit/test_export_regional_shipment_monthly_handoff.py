import importlib.util
from pathlib import Path

MODULE_PATH = (
    Path(__file__).resolve().parents[2]
    / "spark-jobs"
    / "export_regional_shipment_monthly_handoff.py"
)
SPEC = importlib.util.spec_from_file_location("shipment_handoff_export", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_output_columns_follow_contract_and_keep_traceability_metadata():
    assert MODULE.CONTRACT_COLUMNS == (
        "shipment_month",
        "item_code",
        "region_code",
        "shipment_qty_kg",
        "shipment_share",
        "mapped_shipment_qty_kg",
        "unmapped_origin_qty_kg",
        "unknown_variety_qty_kg",
        "invalid_quantity_row_count",
        "shipment_mapping_coverage",
        "shipment_data_status",
        "source_collection_complete",
        "shipment_available_at",
    )
    assert MODULE.OUTPUT_COLUMNS == (
        MODULE.CONTRACT_COLUMNS + MODULE.TRACEABILITY_COLUMNS
    )
    assert MODULE.EXPECTED_VARIETY_VERSION == "operational_auction_variety_v1"
    assert MODULE.EXPECTED_GOLD_VERSION == "mvp_regional_shipment_v4"


def test_strict_mode_rejects_incomplete_rows():
    checks = {
        "month_count_mismatch": False,
        "row_count_mismatch": False,
        "item_code_set_mismatch": False,
        "region_code_set_mismatch": False,
        "duplicate_key_count": 0,
        "incomplete_row_count": 16,
        "null_contract_value_count": 16,
        "null_complete_value_count": 0,
        "nonnull_incomplete_value_count": 0,
        "version_mismatch_count": 0,
        "negative_complete_quantity_group_count": 0,
        "invalid_share_group_count": 0,
        "negative_mapped_quantity_count": 0,
        "invalid_mapping_coverage_count": 0,
    }

    assert MODULE.build_failure_checks(checks, allow_incomplete=False) == {
        "incomplete_row_count": 16,
        "null_contract_value_count": 16,
    }


def test_provisional_mode_allows_contractual_incomplete_nulls():
    checks = {
        "month_count_mismatch": False,
        "row_count_mismatch": False,
        "item_code_set_mismatch": False,
        "region_code_set_mismatch": False,
        "duplicate_key_count": 0,
        "incomplete_row_count": 16,
        "null_contract_value_count": 16,
        "null_complete_value_count": 0,
        "nonnull_incomplete_value_count": 0,
        "version_mismatch_count": 0,
        "negative_complete_quantity_group_count": 0,
        "invalid_share_group_count": 0,
        "negative_mapped_quantity_count": 0,
        "invalid_mapping_coverage_count": 0,
    }

    assert MODULE.build_failure_checks(checks, allow_incomplete=True) == {}


def test_provisional_mode_still_rejects_filled_incomplete_values():
    checks = {
        "month_count_mismatch": False,
        "row_count_mismatch": False,
        "item_code_set_mismatch": False,
        "region_code_set_mismatch": False,
        "duplicate_key_count": 0,
        "incomplete_row_count": 16,
        "null_contract_value_count": 0,
        "null_complete_value_count": 0,
        "nonnull_incomplete_value_count": 16,
        "version_mismatch_count": 0,
        "negative_complete_quantity_group_count": 0,
        "invalid_share_group_count": 0,
        "negative_mapped_quantity_count": 0,
        "invalid_mapping_coverage_count": 0,
    }

    assert MODULE.build_failure_checks(checks, allow_incomplete=True) == {
        "nonnull_incomplete_value_count": 16
    }


def test_provisional_mode_rejects_negative_complete_item_month():
    checks = {
        "month_count_mismatch": False,
        "row_count_mismatch": False,
        "item_code_set_mismatch": False,
        "region_code_set_mismatch": False,
        "duplicate_key_count": 0,
        "incomplete_row_count": 0,
        "null_contract_value_count": 0,
        "null_complete_value_count": 0,
        "nonnull_incomplete_value_count": 0,
        "version_mismatch_count": 0,
        "negative_complete_quantity_group_count": 1,
        "invalid_share_group_count": 0,
        "negative_mapped_quantity_count": 0,
        "invalid_mapping_coverage_count": 0,
    }

    assert MODULE.build_failure_checks(checks, allow_incomplete=True) == {
        "negative_complete_quantity_group_count": 1
    }


def test_load_master_codes_rejects_duplicates(tmp_path):
    master = tmp_path / "item_master.csv"
    master.write_text(
        "item_code,item_name\nAPPLE,사과\nAPPLE,중복\n",
        encoding="utf-8",
    )

    import pytest

    with pytest.raises(RuntimeError, match="중복"):
        MODULE.load_master_codes(master, "item_code")


def test_load_master_codes_ignores_inactive_items(tmp_path):
    master = tmp_path / "item_master.csv"
    master.write_text(
        "item_code,item_name,is_active\nAPPLE,사과,true\nSESAME,참깨,false\n",
        encoding="utf-8",
    )

    assert MODULE.load_master_codes(master, "item_code") == {"APPLE"}
