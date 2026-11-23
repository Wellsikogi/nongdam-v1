import csv
import importlib.util
from datetime import date, timedelta
from pathlib import Path

MODULE_PATH = (
    Path(__file__).resolve().parents[2]
    / "spark-jobs"
    / "export_regional_weather_forecast_handoff.py"
)
SPEC = importlib.util.spec_from_file_location("weather_forecast_handoff", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def write_forecast_csv(path, hours=None, horizon_order=None):
    hours = hours or MODULE.EXPECTED_ISSUE_HOUR_BY_HORIZON
    horizon_order = horizon_order or list(range(1, 8))
    issue_date = date(2026, 9, 10)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=MODULE.OUTPUT_COLUMNS)
        writer.writeheader()
        for horizon in horizon_order:
            writer.writerow(
                {
                    "forecast_issued_at": (
                        f"{issue_date.isoformat()}T{hours[horizon]:02d}:00:00+09:00"
                    ),
                    "forecast_valid_date": (
                        issue_date + timedelta(days=horizon)
                    ).isoformat(),
                    "region_code": "1",
                    "forecast_avg_temp": "20" if horizon <= 3 else "",
                    "forecast_min_temp": "15",
                    "forecast_max_temp": "25",
                    "forecast_rainfall": "0" if horizon <= 3 else "",
                    "forecast_rain_probability": "" if horizon <= 3 else "30",
                }
            )


def test_audit_accepts_actual_source_hours_by_horizon(tmp_path):
    output = tmp_path / "forecast.csv"
    write_forecast_csv(output)

    audit = MODULE.audit_csv(output, expected_row_count=7)

    assert audit["invalid_snapshot_hour_count"] == 0
    assert audit["invalid_horizon_count"] == 0
    assert audit["incomplete_snapshot_region_count"] == 0
    assert audit["out_of_order_count"] == 0


def test_audit_rejects_wrong_d3_source_hour(tmp_path):
    output = tmp_path / "forecast.csv"
    hours = dict(MODULE.EXPECTED_ISSUE_HOUR_BY_HORIZON)
    hours[3] = 8
    write_forecast_csv(output, hours=hours)

    audit = MODULE.audit_csv(output, expected_row_count=7)

    assert audit["invalid_snapshot_hour_count"] == 1


def test_audit_detects_forecast_date_order_error(tmp_path):
    output = tmp_path / "forecast.csv"
    write_forecast_csv(output, horizon_order=[4, 5, 6, 7, 1, 2, 3])

    audit = MODULE.audit_csv(output, expected_row_count=7)

    assert audit["out_of_order_count"] == 1
