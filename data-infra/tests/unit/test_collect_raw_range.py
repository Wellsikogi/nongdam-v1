from datetime import date, datetime

from mvp_pipeline.collect_raw_range import plan_units
from mvp_pipeline.common import SEOUL_TZ

NOW = datetime(2026, 10, 20, 11, 0, tzinfo=SEOUL_TZ)


def test_observation_sources_stop_before_today():
    units = plan_units("asos", date(2026, 10, 18), date(2026, 10, 20), now=NOW)
    assert [day for day, _ in units] == [date(2026, 10, 18), date(2026, 10, 19)]


def test_forecast_skips_issues_not_yet_published():
    units = plan_units(
        "short_forecast", date(2026, 10, 20), date(2026, 10, 20), now=NOW
    )
    assert units == [(date(2026, 10, 20), "08")]
    mid = plan_units("mid_forecast", date(2026, 10, 20), date(2026, 10, 20), now=NOW)
    assert mid == [(date(2026, 10, 20), None)]
