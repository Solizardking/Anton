from datetime import datetime, timedelta, timezone

from aristotle_api.gateway import _iso


def test_naive_datetime_is_treated_as_utc(monkeypatch):
    monkeypatch.setenv("TZ", "America/New_York")
    import time
    time.tzset()
    assert _iso(datetime(2026, 12, 5, 0, 32, 42)) == "2026-12-05T00:32:42+00:00"


def test_aware_datetime_is_converted_to_utc():
    est = timezone(timedelta(hours=-5))
    assert _iso(datetime(2026, 12, 4, 19, 32, 42, tzinfo=est)) == "2026-12-05T00:32:42+00:00"


def test_none_and_strings_pass_through():
    assert _iso(None) is None
    assert _iso("2026-12-05") == "2026-12-05"
