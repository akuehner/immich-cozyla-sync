"""The frame's nightly sleep window, used so that sleeping is not mistaken for a stuck slideshow.

While the frame sleeps it reports the same paused state as a touch-pause, and it reports play again when it wakes.
Without this, any sleep window longer than PAUSE_ALERT_HOURS produces a false "paused" alert every night.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

_WINDOW = re.compile(r"^\s*(\d{1,2}):(\d{1,2})\s*-\s*(\d{1,2}):(\d{1,2})\s*$")


def parse_window(text: str) -> tuple[int, int] | None:
    """'21:00-06:00' or the vendor's '21:0-06:00' -> (start_minute, end_minute) of the day. None if unusable."""
    m = _WINDOW.match(text or "")
    if not m:
        return None
    sh, sm, eh, em = (int(x) for x in m.groups())
    if not (0 <= sh < 24 and 0 <= eh < 24 and 0 <= sm < 60 and 0 <= em < 60):
        return None
    start, end = sh * 60 + sm, eh * 60 + em
    return None if start == end else (start, end)


def load_tz(name: str):
    """A ZoneInfo, or UTC (with ok=False) if the name is empty or unknown."""
    try:
        return ZoneInfo(name), True
    except (ZoneInfoNotFoundError, ValueError, KeyError):
        return timezone.utc, False


@dataclass(frozen=True)
class SleepWindow:
    start: int  # minutes after local midnight
    end: int
    tz: object

    @property
    def duration(self) -> timedelta:
        return timedelta(minutes=(self.end - self.start) % 1440)

    def _starts_near(self, ts: float):
        """Window start instants for the local days around ts (enough to cover any window up to 24 h)."""
        local = datetime.fromtimestamp(ts, self.tz)
        midnight = local.replace(hour=0, minute=0, second=0, microsecond=0)
        for day in (-2, -1, 0, 1):
            yield midnight + timedelta(days=day, minutes=self.start)

    def contains(self, ts: float) -> bool:
        """True if the frame is scheduled to be asleep at epoch time ts."""
        return any(s.timestamp() <= ts < (s + self.duration).timestamp() for s in self._starts_near(ts))

    def last_end(self, ts: float) -> float | None:
        """Epoch time the most recent sleep window ended at or before ts (None if the lookback finds none)."""
        ends = [(s + self.duration).timestamp() for s in self._starts_near(ts)]
        past = [e for e in ends if e <= ts]
        return max(past) if past else None


def build_window(text: str, tz_name: str) -> tuple[SleepWindow | None, str]:
    """(window or None, note for the log)."""
    parsed = parse_window(text)
    if parsed is None:
        return None, f"no usable sleep window ({text!r})"
    tz, ok = load_tz(tz_name)
    note = f"sleep window {text} in {tz_name if ok else 'UTC (frame timezone unknown)'}"
    return SleepWindow(parsed[0], parsed[1], tz), note
