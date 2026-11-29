from datetime import datetime
from zoneinfo import ZoneInfo

from immich_cozyla_sync import alerts as A
from immich_cozyla_sync.config import Config
from immich_cozyla_sync.monitor import effective_paused_since, run_monitor
from immich_cozyla_sync.schedule import SleepWindow

HOUR = 3600
NOW = 1_000_000_000


class Cz:
    def devices(self):
        return [{"deviceUid": "d1", "deviceName": "Frame"}]


def doc(online="online", show="play", conn_age_h=1.0, show_age_h=1.0):
    return {"state": {"reported": {"connect_status": online, "current_show": show}},
            "metadata": {"reported": {"connect_status": {"timestamp": NOW - conn_age_h * HOUR},
                                      "current_show": {"timestamp": NOW - show_age_h * HOUR}}}}


def mon(state, rec, document, cfg=None):
    return run_monitor(cfg or Config(), Cz(), state, rec, shadow_reader=lambda uid: document,
                       now=lambda: NOW, log=lambda *_: None)


def test_healthy_no_alerts(state, rec):
    assert mon(state, rec, doc()).status == "ok" and rec.sent == []


def test_no_reply_is_unknown_not_offline(state, rec):
    assert mon(state, rec, None).status == "unknown"
    assert rec.sent == [] and state.load("monitor.json") == {}


def test_offline_alert_after_threshold_once_then_recovery(state, rec):
    mon(state, rec, doc(online="offline", conn_age_h=5))
    assert rec.sent == []  # under 24h
    mon(state, rec, doc(online="offline", conn_age_h=30))
    mon(state, rec, doc(online="offline", conn_age_h=31))
    assert [k for k, _ in rec.sent] == [A.FRAME_OFFLINE]
    mon(state, rec, doc(online="online"))
    assert [k for k, _ in rec.sent] == [A.FRAME_OFFLINE, A.FRAME_ONLINE]


def test_pause_alert_once_per_episode_and_handles_misspelling(state, rec):
    mon(state, rec, doc(show="pasue", show_age_h=1))
    assert rec.sent == []
    mon(state, rec, doc(show="pasue", show_age_h=5))
    mon(state, rec, doc(show="pasue", show_age_h=5))
    assert [k for k, _ in rec.sent] == [A.FRAME_PAUSED]
    mon(state, rec, doc(show="play"))  # resumed: episode over
    d2 = doc(show="pause", show_age_h=6)
    d2["metadata"]["reported"]["current_show"]["timestamp"] = NOW - 6 * HOUR - 99  # a new pause
    mon(state, rec, d2)
    assert [k for k, _ in rec.sent] == [A.FRAME_PAUSED, A.FRAME_PAUSED]


def test_thresholds_configurable(state, rec):
    cfg = Config(pause_alert_hours=0.5)
    mon(state, rec, doc(show="pasue", show_age_h=1), cfg)
    assert [k for k, _ in rec.sent] == [A.FRAME_PAUSED]


# --- sleep window: sleeping must not look like a stuck slideshow -------------------------------------------

NY = ZoneInfo("America/New_York")


def ny(day, h, mi=0):
    """Epoch for 2026-11-<day> h:mi New York time."""
    return datetime(2026, 11, day, h, mi, tzinfo=NY).timestamp()


class SchedCz(Cz):
    def __init__(self, schedule):
        self._schedule = schedule

    def sleep_schedule(self, uid):
        if isinstance(self._schedule, Exception):
            raise self._schedule
        return self._schedule


REST = {"enabled": True, "window": "21:0-06:00", "timezone": "America/New_York"}


def mon_at(state, rec, now_ts, paused_at, cz, cfg=None, settings=None):
    d = {"state": {"reported": {"connect_status": "online", "current_show": "pasue", "settings": settings or {}}},
         "metadata": {"reported": {"connect_status": {"timestamp": now_ts - 99 * HOUR},
                                   "current_show": {"timestamp": paused_at}}}}
    return run_monitor(cfg or Config(), cz, state, rec, shadow_reader=lambda uid: d, now=lambda: now_ts,
                       log=lambda *_: None)


def test_sleeping_overnight_does_not_alert(state, rec):
    # paused since 21:00, checked at 04:05 (7 h later) while the frame is scheduled to sleep
    mon_at(state, rec, ny(29, 4, 5), ny(28, 21), SchedCz(REST))
    assert rec.sent == []


def test_just_after_wake_does_not_alert(state, rec):
    # 08:05: the frame woke at 06:00 and the pause is only 2.1 h old once the night is discounted
    mon_at(state, rec, ny(29, 8, 5), ny(28, 21), SchedCz(REST))
    assert rec.sent == []


def test_still_paused_long_after_wake_alerts_and_counts_from_wake(state, rec):
    mon_at(state, rec, ny(29, 12, 5), ny(28, 21), SchedCz(REST))
    assert [k for k, _ in rec.sent] == [A.FRAME_PAUSED]
    assert "6.1h" in rec.sent[0][1] and "asleep not counted" in rec.sent[0][1]


def test_daytime_touch_pause_alerts_on_normal_threshold(state, rec):
    mon_at(state, rec, ny(29, 19), ny(29, 14), SchedCz(REST))  # 5 h, before sleep starts
    assert [k for k, _ in rec.sent] == [A.FRAME_PAUSED]


def test_explicit_none_disables_the_discount(state, rec):
    mon_at(state, rec, ny(29, 4, 5), ny(28, 21), SchedCz(REST), Config(pause_quiet_hours="none"))
    assert [k for k, _ in rec.sent] == [A.FRAME_PAUSED]


def test_sleep_mode_off_means_no_discount(state, rec):
    mon_at(state, rec, ny(29, 4, 5), ny(28, 21), SchedCz({**REST, "enabled": False}))
    assert [k for k, _ in rec.sent] == [A.FRAME_PAUSED]


def test_explicit_window_overrides_the_frame_settings(state, rec):
    # the frame's own settings say 21:00-06:00 (asleep at 04:05, no alert); the override says 22:00-23:00,
    # so at 04:05 the frame is awake and has been paused 5.1 h since that window ended
    cfg = Config(pause_quiet_hours="22:00-23:00", frame_timezone="America/New_York")
    mon_at(state, rec, ny(29, 4, 5), ny(28, 21), SchedCz(REST), cfg)
    assert [k for k, _ in rec.sent] == [A.FRAME_PAUSED]


def test_rest_failure_falls_back_to_shadow_settings(state, rec):
    settings = {"sleep_mode": True, "sleep_mode_time": "21:00-06:00"}
    cfg = Config(frame_timezone="America/New_York")
    mon_at(state, rec, ny(29, 4, 5), ny(28, 21), SchedCz(RuntimeError("down")), cfg, settings)
    assert rec.sent == []


def test_no_schedule_anywhere_keeps_the_old_behaviour(state, rec):
    mon_at(state, rec, ny(29, 4, 5), ny(28, 21), SchedCz({"enabled": None, "window": "", "timezone": ""}))
    assert [k for k, _ in rec.sent] == [A.FRAME_PAUSED]


def test_effective_paused_since_unit():
    w = SleepWindow(1260, 360, NY)
    assert effective_paused_since(ny(28, 21), ny(29, 3), w) is None  # asleep now
    assert effective_paused_since(ny(28, 21), ny(29, 8), w) == ny(29, 6)  # night discounted
    assert effective_paused_since(ny(29, 14), ny(29, 19), w) == ny(29, 14)  # daytime pause untouched
    assert effective_paused_since(ny(28, 21), ny(29, 3), None) == ny(28, 21)  # no window: unchanged
