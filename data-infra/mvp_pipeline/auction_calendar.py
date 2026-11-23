"""Operational calendar rules for public wholesale-market auctions."""

from datetime import date


def parse_calendar_date(value):
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value).strip())


def is_auction_trading_day(value):
    """Return whether auction data is expected for the date.

    Saturday remains a trading day: the production sample for 2026-08-01
    contained 9,293 rows. Sunday is excluded. Unexpected zero-row trading
    days (for example public holidays) are handled separately by the Silver
    empty-input guard instead of being silently classified as closed days.
    """

    return parse_calendar_date(value).weekday() < 6
