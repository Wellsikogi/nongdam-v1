import importlib.util
from pathlib import Path

MODULE_PATH = (
    Path(__file__).resolve().parents[2]
    / "mvp_pipeline"
    / "validate_ai_handoff_bundle.py"
)
SPEC = importlib.util.spec_from_file_location("validate_ai_handoff_bundle", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_36_item_contract_uses_operational_row_counts():
    contracts = {row.name: row for row in MODULE.build_contracts(36)}

    assert contracts["item_master"].expected_rows == 36
    assert contracts["price_daily"].expected_rows == 39_456
    assert contracts["regional_shipment_monthly"].expected_rows == 20_736
    assert contracts["regional_weather_daily"].expected_rows == 17_536
    assert contracts["regional_weather_forecast"].expected_rows == 122_640
    assert contracts["regional_weather_forecast"].expected_min_date == "2023-08-02"
