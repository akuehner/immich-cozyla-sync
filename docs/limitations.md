# Limitations, and what is known not to work

Everything here was tested on one frame (model CD-3N341F, Android-based) with the vendor's Android app v1.1.20260428
and an Immich 3.x server. Other models and firmware builds may differ. Labels: **Verified** (tested live),
**Observed** (seen in app code or traffic), **Unverified** (idea only).

## 1. Capability summary

| Capability | Status |
|---|---|
| Upload photos into an album (and into the shared album) | Works |
| Online / offline detection from the device shadow | Works |
| Pause detection (`current_show` becomes `"pasue"`) with exact timing | Works |
| Server-side duplicate detection on upload | None (the tool dedupes on the client) |
| Remote **resume** of a touch-paused slideshow | Does not work (every tested route failed) |
| Remote play / pause commands | Accepted by the cloud, ignored by the frame |
| Remote wake / sleep commands | Accepted by the cloud, no visible effect |
| Remote **reboot** | No such command found in the app or the cloud API |
| Firmware update check via the app's OTA action | Returns nothing (no update available) |

## 2. What was tried, so nobody has to repeat it

Commands are shadow updates published to `$aws/things/<frame>/shadow/update`, in the shape the vendor app uses:

```json
{"state": {"desired": {"action_show": {
  "origin": "<client id>", "aciton_timestamp": 1700000000000, "last_timestamp": 1700000000000,
  "type": "content", "action": "play"}}}}
```

(`aciton_timestamp` is the app's own misspelling.) The app also injects `state.reported.used_user = <current user>`
into every message.

All of the following were **Verified** to have no effect on a paused or playing frame (confirmed through the reported
state and, for the screen tests, with a person watching the frame):

- `action_show` with `type: content` and `action: play`, `pause`, `photo`, `main`.
- `action_show` with `type: turnOnOff` (`action: on`, `actionType: frame` and `sleep_mode`): the screen did not go dark.
- `action_show` with `type: ambientOff`.
- `action_ota` with `type: query`.
- Each of the above with and without `reported.used_user`, with this tool's own client id and with a phone-style
  origin string.
- REST calls that make the frame refresh: re-saving the channel settings and the channel content with identical
  payloads (both returned success) and `queryChannelUpdateTime`. None cleared a stuck pause.

Two findings explain why this is a dead end rather than a bug in the message format:

1. **Accepted and cleared is not evidence of handling.** AWS accepts each update, emits a delta, and the frame clears
   `desired` within about a second. It does this for every action, including ones that visibly do nothing, and for
   the vendor phone app's own messages. So the clear is just the frame's generic bookkeeping.
2. **The phone app has no play/pause control for this frame.** A capture of the shadow update stream while the official
   app was used showed it sending only an OTA query. Pause and resume exist only on the frame's own touch overlay.
   Touching the screen pauses the slideshow and tapping play resumes it; both are reported in the shadow but cannot be
   triggered from the cloud as far as we found.

## 3. Things never to send

- `action_reset` with `type: reset` or `factoryreset`, and the REST `device/reset`: these are the app's "Reset frame"
  and "Backup/Delete and reset" flows. They unpair or wipe the frame. They are not a reboot.
- `action_new_network`: changes the frame's Wi-Fi. On a frame you cannot physically reach, a wrong value strands it offline.
- Do not subscribe to wildcard topics that span other customers' devices. The client certificate's permissions looked broad
  during testing (every subscription scoped to our own frame was granted); that is not a licence to probe beyond it.

## 4. Ideas for going deeper (all **Unverified**)

These are directions, not promises. Each lists what it would need and what could go wrong.

1. **Capture a command that does work.** Hook the vendor app on a phone (for example with Frida) or intercept its MQTT
   traffic to see the exact messages it sends for features that do take effect, then compare formats. Needs a rooted or
   instrumented phone; low risk. Benefit: confirms whether the format is the problem (current evidence says it is not).
2. **Try another frame model or firmware in the app.** The app contains play/pause code (`actionShowPlay`), so some
   frame generations probably honour it. If you own one, the same message may work there.
3. **Read the firmware.** Obtain an update package (for example by capturing the frame's OTA download on a network you
   control while an update is offered), unpack the Android system image, and read which `action_*` keys the frame's
   service handles. Needs an available update and network control; may conflict with the vendor's terms.
4. **On-device access.** The frame runs Android. Developer options and ADB may or may not be reachable on this model
   (not found in any documentation we could locate). For a related frame, community notes describe enabling developer
   settings with a USB mouse and a USB cable on a service port. With on-device access, `adb shell input tap` could resume
   the slideshow and `adb reboot` could restart the frame. This only helps when you can touch the frame or reach it
   on your LAN, which is exactly the case this project assumed it could not rely on.
5. **Replace the frame's software.** Community projects exist for a related frame model. A drastic route, specific to
   hardware we did not test, and it would discard the vendor's cloud features.
6. **Voice path.** The frame has a built-in voice assistant and the app has a voice-publish path. A spoken "resume"
   might map to a local action. Speculative; it needs a voice source near the frame.
7. **Ask the vendor.** An auto-resume timeout or a remote-restart control is a reasonable feature request, and the
   cheapest thing to try.
8. **Blind fuzzing of other desired keys.** Low yield, because the only feedback is whether the reported state changes,
   and risky because reset-type keys exist. Not recommended. If attempted, use an allow-list and never include reset keys.

## 5. Not tested

- Whether the frame's scheduled sleep and wake window clears a *touch*-pause. Observed: the frame reports play again at the
  end of every sleep window, so it very likely does. A cheap check: touch-pause the frame in the evening and see whether it is
  playing the next morning. If so, a stuck pause costs at most one day.
- Other firmware builds and other frame models.
- What `device/event/doSync` does (it requires an `eventUid` we did not find a source for).

## 6. What this means for the tool

The tool therefore does detection and alerting only. When the slideshow has been paused longer than `PAUSE_ALERT_HOURS`
it sends an alert; it never sends playback or power commands. If you find a working remote resume or reboot, the place
to add it is `iot.py` and `monitor.py`; please document the evidence here.
