"""Frame watchdog: alert when the frame is offline or stuck paused for too long. Detection only (no remote fix exists)."""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

from . import alerts as A
from . import iot

MONITOR = "monitor.json"
PAUSED_VALUES = ("pause", "pasue")  # the firmware reports the misspelling "pasue"


@dataclass
class MonitorResult:
    status: str  # "ok" | "unknown"
    connect_status: str | None = None
    current_show: str | None = None


def run_monitor(cfg, cozyla, state, alerter, *, shadow_reader: Callable | None = None, now: Callable = time.time,
                log: Callable = print) -> MonitorResult:
    """shadow_reader(thing_uid) -> shadow document or None. Defaults to a real IoT read. Cozyla must be logged in."""
    from .sync import pick_device

    device = pick_device(cozyla.devices(), cfg.cozyla_device)
    if shadow_reader is None:
        cred = iot.register_client(cozyla, state, cfg.iot_client_name)
        shadow_reader = lambda uid: iot.get_shadow(cred, uid)  # noqa: E731
    doc = None
    for _ in range(3):  # a missing reply means "unknown", never "offline"
        doc = shadow_reader(device["deviceUid"])
        if doc:
            break
    if not doc:
        log("no shadow reply; state unchanged")
        return MonitorResult("unknown")

    s = iot.shadow_summary(doc)
    t = now()
    st = state.load(MONITOR)
    online, show = s["connect_status"], s["current_show"]
    changed = s["connect_changed"] or t
    paused_at = s["show_changed"] or t
    log(f"connect_status={online} (for {(t - changed) / 3600:.1f}h) current_show={show}")

    if online != "online":
        if t - changed >= cfg.offline_alert_hours * 3600 and not st.get("offline_alerted"):
            alerter.send(A.FRAME_OFFLINE, f"The frame has been offline for {(t - changed) / 3600:.0f}h "
                                          f"(reported state: {online!r}). Check its power and Wi-Fi.")
            st["offline_alerted"] = True
    elif st.pop("offline_alerted", False):
        alerter.send(A.FRAME_ONLINE, "The frame is back online.")

    if online == "online" and show in PAUSED_VALUES:
        if t - paused_at >= cfg.pause_alert_hours * 3600 and st.get("paused_alerted") != paused_at:
            alerter.send(A.FRAME_PAUSED, f"The frame's slideshow has been paused for {(t - paused_at) / 3600:.1f}h. "
                                         "Tap play on the frame.")
            st["paused_alerted"] = paused_at  # once per pause episode
    elif show not in PAUSED_VALUES:
        st.pop("paused_alerted", None)
    state.save(MONITOR, st)
    return MonitorResult("ok", online, show)
