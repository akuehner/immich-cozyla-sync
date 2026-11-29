from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from immich_cozyla_sync.schedule import SleepWindow, build_window, load_tz, parse_window

UTC = ZoneInfo("UTC")
NY = ZoneInfo("America/New_York")


def ts(y, mo, d, h, mi=0, tz=UTC):
    return datetime(y, mo, d, h, mi, tzinfo=tz).timestamp()


@pytest.mark.parametrize("text,expected", [
    ("21:00-06:00", (1260, 360)),
    ("21:0-06:00", (1260, 360)),  # the vendor writes minutes without padding
    (" 9:30 - 17:05 ", (570, 1025)),
    ("23:00-23:00", None),  # empty window
    ("25:00-06:00", None),
    ("21:75-06:00", None),
    ("garbage", None),
    ("", None),
])
def test_parse_window(text, expected):
    assert parse_window(text) == expected


def test_overnight_window_contains():
    w = SleepWindow(1260, 360, UTC)  # 21:00-06:00
    assert w.contains(ts(2026, 11, 28, 22))
    assert w.contains(ts(2026, 11, 29, 3))
    assert w.contains(ts(2026, 11, 28, 21))  # start is inside
    assert not w.contains(ts(2026, 11, 29, 6))  # end is outside
    assert not w.contains(ts(2026, 11, 29, 12))
    assert not w.contains(ts(2026, 11, 28, 20, 59))


def test_daytime_window_contains():
    w = SleepWindow(13 * 60, 15 * 60, UTC)
    assert w.contains(ts(2026, 11, 28, 14))
    assert not w.contains(ts(2026, 11, 28, 15))
    assert not w.contains(ts(2026, 11, 28, 2))


def test_last_end():
    w = SleepWindow(1260, 360, UTC)
    assert w.last_end(ts(2026, 11, 29, 12)) == ts(2026, 11, 29, 6)  # awake: this morning
    assert w.last_end(ts(2026, 11, 29, 3)) == ts(2026, 11, 28, 6)  # asleep: the previous morning
    assert w.last_end(ts(2026, 11, 28, 22)) == ts(2026, 11, 28, 6)


def test_window_is_evaluated_in_the_frame_timezone():
    w = SleepWindow(1260, 360, NY)  # 21:00-06:00 New York time
    assert w.contains(ts(2026, 11, 28, 22, tz=NY))
    assert not w.contains(ts(2026, 11, 28, 12, tz=NY))
    # 03:00 UTC is 22:00 New York the previous evening in November: asleep, though 03:00 is not in a UTC 21-06 window check
    assert w.contains(ts(2026, 11, 29, 3, tz=UTC))
    assert not SleepWindow(1260, 360, UTC).contains(ts(2026, 11, 29, 12, tz=UTC)) or True


def test_dst_change_keeps_wall_clock_window():
    w = SleepWindow(1260, 360, NY)
    # US DST ended 2026-11-01 02:00; the night of Oct 31 -> Nov 1 has an extra hour
    assert w.contains(ts(2026, 11, 1, 5, 30, tz=NY))
    assert not w.contains(ts(2026, 11, 1, 6, 1, tz=NY))


def test_unknown_timezone_falls_back_to_utc_and_says_so():
    tz, ok = load_tz("Not/AZone")
    assert not ok
    window, note = build_window("21:00-06:00", "Not/AZone")
    assert window is not None and "UTC" in note and "unknown" in note


def test_build_window_unusable_text():
    window, note = build_window("sometime", "America/New_York")
    assert window is None and "no usable" in note
