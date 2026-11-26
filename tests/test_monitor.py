from immich_cozyla_sync import alerts as A
from immich_cozyla_sync.config import Config
from immich_cozyla_sync.monitor import run_monitor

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
