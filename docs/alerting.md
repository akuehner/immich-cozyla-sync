# Alerting

Alerts are optional and vendor-neutral. Configure a JSON webhook, a command, or both. Delivery failures are printed to
stderr and never fail a sync.

## Alert kinds

| Kind | Sent when |
|---|---|
| `run_failed` | `sync` or `monitor` raised an error (message has secrets scrubbed) |
| `photos_failed` | some photos failed to download, convert or upload (once per distinct set of failures) |
| `frame_count_drop` | the frame holds more than `COUNT_DROP_ALERT` fewer photos than at the last run |
| `frame_paused` | the slideshow has been paused for `PAUSE_ALERT_HOURS` (once per pause) |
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
