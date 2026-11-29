# Alerting

Alerts are optional and vendor-neutral. Configure a JSON webhook, a command, or both. Delivery failures are printed to
stderr and never fail a sync.

## Alert kinds

| Kind | Sent when |
|---|---|
| `run_failed` | `sync` or `monitor` raised an error (message has secrets scrubbed) |
| `photos_failed` | some photos failed to download, convert or upload (once per distinct set of failures) |
| `frame_count_drop` | the frame holds more than `COUNT_DROP_ALERT` fewer photos than at the last run |
| `frame_paused` | the slideshow has been paused for `PAUSE_ALERT_HOURS`, not counting time the frame is scheduled to sleep (once per pause) |
| `frame_offline` | the frame has been offline for `OFFLINE_ALERT_HOURS` (once) |
| `frame_online` | the frame came back after an offline alert |

## Webhook

`ALERT_WEBHOOK_URL` receives an HTTP POST with `Content-Type: application/json`. The body is
`ALERT_WEBHOOK_TEMPLATE` with `$MESSAGE` and `$KIND` replaced. Both are JSON-escaped for you, and the rendered body must
be valid JSON.

| Service | Template |
|---|---|
| Slack, Mattermost, many others (default) | `{"text": "$MESSAGE"}` |
| Discord | `{"content": "$MESSAGE"}` |
| Teams (simple) | `{"text": "$MESSAGE"}` |
| Gotify | `{"title": "frame sync: $KIND", "message": "$MESSAGE", "priority": 5}` |
| ntfy (JSON publish to the server root) | `{"topic": "my-topic", "title": "$KIND", "message": "$MESSAGE"}` |

## Command

`ALERT_COMMAND` is split with shell quoting rules and run **without a shell**. The message is on stdin and in
`ALERT_MESSAGE`; the kind is in `ALERT_KIND`. Examples:

```bash
# plain mail
ALERT_COMMAND="/usr/local/bin/notify-mail"
# /usr/local/bin/notify-mail:
#   #!/bin/sh
#   mail -s "frame sync: $ALERT_KIND" you@example.com
# (the message arrives on stdin, which mail reads as the body)

# only forward some kinds to a pager
ALERT_COMMAND="/usr/local/bin/notify-filtered"
```

Because the command runs without a shell, put pipes and conditionals inside your own script.

## Sleep and the paused alert

A sleeping frame reports the same paused state as a touch-pause, and reports play again when it wakes. A sleep window
longer than `PAUSE_ALERT_HOURS` would therefore raise a false `frame_paused` alert every night. The monitor avoids this:

- It reads the frame's configured sleep window and timezone (`sleep_schedule` in the cloud settings), falling back to the
  sleep window in the device shadow. Set `PAUSE_QUIET_HOURS` (for example `21:00-06:00`) and `FRAME_TIMEZONE` to override,
  or `PAUSE_QUIET_HOURS=none` to alert at any hour.
- While the frame is inside its sleep window no pause alert is sent.
- After the window ends, the pause is measured from the wake time, so a pause that started before or during sleep and is
  still in place hours after wake does alert, and the message says the sleeping time was not counted.
- If the frame has sleep mode turned off, nothing is discounted.

Limits: if the frame uses ambient-light "auto sleep" to turn the screen off outside its scheduled window, that also
reports as paused and cannot be told apart from a stuck slideshow; set `PAUSE_ALERT_HOURS` high enough to cover it.
