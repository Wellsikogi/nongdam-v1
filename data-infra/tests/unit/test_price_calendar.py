from datetime import date

from mvp_pipeline.price_calendar import is_price_survey_day


def test_price_survey_day_accepts_weekdays():
    assert is_price_survey_day("2026-07-31")
    assert is_price_survey_day(date(2026, 8, 3))


def test_price_survey_day_rejects_weekends():
    assert not is_price_survey_day("2026-08-01")
    assert not is_price_survey_day(date(2026, 8, 2))
