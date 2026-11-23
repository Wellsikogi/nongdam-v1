"""Operational calendar rules for daily retail and wholesale prices."""

from datetime import date


def parse_calendar_date(value):
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value).strip())


def is_price_survey_day(value):
    """Return whether the price source is expected to survey on this date.

    The current contract excludes Saturdays and Sundays. Weekday public
    holidays remain subject to source-data validation so that a mapping
    regression is not silently mistaken for a non-survey day.
    """

    return parse_calendar_date(value).weekday() < 5
