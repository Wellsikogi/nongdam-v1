from dags.daily_short_forecast_d3_collection import collection_arguments


def test_d3_collection_arguments_use_23_hour_and_only_d3(monkeypatch):
    monkeypatch.setenv("FORECAST_REQUEST_INTERVAL", "0.75")

    arguments = collection_arguments("20260908", "/tmp/forecast")

    assert arguments[arguments.index("--issue-hour") + 1] == "23"
    assert arguments[arguments.index("--horizons") + 1] == "3"
    assert arguments[arguments.index("--request-interval") + 1] == "0.75"
    assert arguments[arguments.index("--output-root") + 1] == "/tmp/forecast"
