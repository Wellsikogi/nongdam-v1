from dags.daily_bronze_collection import (
    auction_collection_branch,
    manual_bronze_collection,
    market_bronze_collection,
    price_collection_branch,
    short_forecast_d12_arguments,
    weather_bronze_collection,
)


def test_daily_short_forecast_uses_08_issue_and_only_d1_d2(monkeypatch):
    monkeypatch.setenv("FORECAST_REQUEST_INTERVAL", "0.75")

    arguments = short_forecast_d12_arguments("20260910", "8", "/tmp/forecast")

    issue_index = arguments.index("--issue-hour")
    horizon_index = arguments.index("--horizons")
    assert arguments[issue_index + 1] == "8"
    assert arguments[horizon_index + 1 : horizon_index + 3] == ("1", "2")
    assert "3" not in arguments[horizon_index + 1 : horizon_index + 3]
    assert arguments[arguments.index("--request-interval") + 1] == "0.75"
    assert arguments[arguments.index("--output-root") + 1] == "/tmp/forecast"


def test_price_collection_branch_runs_for_weekday_observation():
    assert (
        price_collection_branch({"observation_date": "2026-07-31"}) == "collect_prices"
    )


def test_price_collection_branch_skips_weekend_observation():
    assert (
        price_collection_branch({"observation_date": "2026-08-01"})
        == "price_not_survey_day"
    )


def test_auction_collection_runs_on_saturday():
    assert (
        auction_collection_branch({"observation_date": "2026-08-01"})
        == "collect_auction"
    )


def test_auction_collection_skips_sunday():
    assert (
        auction_collection_branch({"observation_date": "2026-08-02"})
        == "auction_not_trading_day"
    )


def test_daily_bronze_is_split_by_publication_time():
    assert manual_bronze_collection.schedule is None
    assert market_bronze_collection.schedule == "30 5 * * *"
    assert weather_bronze_collection.schedule == "30 18 * * *"
    assert "collect_auction" in market_bronze_collection.task_ids
    assert "collect_prices" in market_bronze_collection.task_ids
    assert "collect_asos" not in market_bronze_collection.task_ids
    assert "collect_short_forecast" not in market_bronze_collection.task_ids
    assert "collect_mid_forecast" not in market_bronze_collection.task_ids
    assert "build_price_silver" in market_bronze_collection.task_ids
    assert "build_price_gold" in market_bronze_collection.task_ids
    assert "publish_prices" in market_bronze_collection.get_task(
        "build_price_silver"
    ).upstream_task_ids
    assert "build_price_silver" in market_bronze_collection.get_task(
        "build_price_gold"
    ).upstream_task_ids
    assert "build_price_silver" not in manual_bronze_collection.task_ids
    assert "build_price_gold" not in manual_bronze_collection.task_ids
    assert "collect_asos" in weather_bronze_collection.task_ids
    assert "collect_short_forecast" in weather_bronze_collection.task_ids
    assert "collect_mid_forecast" in weather_bronze_collection.task_ids
    assert "collect_auction" not in weather_bronze_collection.task_ids
    assert "collect_prices" not in weather_bronze_collection.task_ids
