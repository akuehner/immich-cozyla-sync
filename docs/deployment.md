# Deployment

The tool is a short-lived job: run it every few hours. `run` performs a sync and then a frame check, alerts on its own
failures, and exits non-zero if either stage failed.

## cron

```cron
5 */4 * * * cd /opt/immich-cozyla-sync && .venv/bin/immich-cozyla-sync --env-file .env run >> run.log 2>&1
```

Use `flock -n /tmp/ics.lock -c '...'` if a run could outlast the interval.

## systemd timer

`/etc/systemd/system/immich-cozyla-sync.service`:

```ini
[Unit]
Description=Sync Immich album to Cozyla frame

[Service]
Type=oneshot
WorkingDirectory=/opt/immich-cozyla-sync
EnvironmentFile=/opt/immich-cozyla-sync/.env
ExecStart=/opt/immich-cozyla-sync/.venv/bin/immich-cozyla-sync run
```

`/etc/systemd/system/immich-cozyla-sync.timer`:

```ini
[Timer]
OnCalendar=*-*-* 00/4:05:00
Persistent=true

[Install]
WantedBy=timers.target
```

Enable with `systemctl enable --now immich-cozyla-sync.timer`.

## Container

```bash
docker build -t immich-cozyla-sync .
docker run --rm --env-file .env -v ics-state:/state immich-cozyla-sync run
```

Schedule that command with cron or your orchestrator. The `/state` volume must persist: it holds the record of synced
photos and the cached IoT client certificate. Losing it means the next run re-checks every photo (dedupe by file name still
prevents duplicates on the frame) and registers a new IoT client.

## First run checklist

1. `list-albums` to confirm the Immich key works and to find the album id.
2. `sync --dry-run` to see the plan, then `sync --limit 1` to send one photo.
3. Check the frame shows it, then `run` and schedule it.
4. Send yourself a test alert, for example by running with a wrong `COZYLA_PASSWORD` once.
