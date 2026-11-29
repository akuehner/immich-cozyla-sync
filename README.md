# immich-cozyla-sync

Keep a [Cozyla](https://www.cozyla.com/) digital picture frame in step with an [Immich](https://immich.app/) album.
Add a photo to the album, and a scheduled run resizes it for the frame and uploads it. No manual uploads, no email.

> **Unofficial.** Cozyla publishes no API. This tool talks to the same cloud endpoints the vendor's own web portal and
> phone app use. Those endpoints can change or be blocked at any time, and using them may conflict with the vendor's
> terms of service. Use your own account, at your own risk. Not affiliated with Cozyla or Immich.

## What it does

- **Syncs** one Immich album into one album on the frame (by default the frame's existing shared album, so you never
  end up with a second album on the display).
- **Dedupes on the client**, because the frame's server does not: anything already on the frame (by normalised file
  name, across all of its photo albums) is skipped, and photos you delete from the frame are not re-added.
- **Prepares images** for the frame: longest edge 1920 px, JPEG, EXIF kept, orientation applied, and capped in size
  (the upload API rejects request bodies over about 1 MiB). HEIC is converted. Videos are skipped.
- **Isolates failures**: one corrupt photo does not stop the rest.
- **Ignores the frame's nightly sleep** when judging a pause (the frame reports "paused" while asleep).
- **Alerts** through generic hooks (a JSON webhook and/or a command of your choice) on: run failures, photos that
  failed to sync, the frame losing photos, the frame being offline for too long, and the slideshow being stuck paused.
- **Detects, but cannot fix**, a paused slideshow or an offline frame. See [docs/limitations.md](docs/limitations.md)
  for exactly what was tried, what does not work, and where deeper investigation might lead.

## Quick start

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e '.[monitor]'          # the monitor extra adds paho-mqtt for frame status checks
cp .env.example .env && chmod 600 .env   # then edit .env
immich-cozyla-sync --env-file .env list-albums     # find your album id
immich-cozyla-sync --env-file .env sync --dry-run  # see what would be sent
immich-cozyla-sync --env-file .env sync --limit 1  # send one photo as a test
immich-cozyla-sync --env-file .env run             # sync, then check the frame (what a scheduler runs)
```

Create the Immich API key under *Account Settings > API Keys* with only `album.read`, `asset.read` and
`asset.download`. The Cozyla account must be a password account (not a social sign-in).

## Commands

| Command | Purpose |
|---|---|
| `sync [--dry-run] [--limit N]` | Sync the album to the frame |
| `monitor` | Check the frame's online and pause state and alert if it has been bad too long |
| `run` | `sync` then `monitor`, each alerting on its own failure; non-zero exit if either failed |
| `list-albums` | List Immich albums (count, id, name) |
| `shadow` | Print the frame's reported state with secrets redacted (debugging) |

## Configuration

Environment variables (or an `--env-file`; real environment variables win).

| Variable | Default | Meaning |
|---|---|---|
| `IMMICH_URL` | | Base URL of your Immich server |
| `IMMICH_API_KEY` | | API key (read-only permissions are enough) |
| `IMMICH_ALBUM_ID` | | Album to sync (preferred). Or set `IMMICH_ALBUM` to an exact, unique album name |
| `COZYLA_EMAIL`, `COZYLA_PASSWORD` | | Cozyla password-account credentials |
| `COZYLA_DEVICE` | | Frame name, required only if the account has several frames |
| `COZYLA_ALBUM` | shared album | Target album name on the frame. Default is the frame's shared album |
| `COZYLA_CREATE_ALBUM` | off | With `COZYLA_ALBUM`, create that album if missing (otherwise the tool refuses to) |
| `STATE_DIR` | `./state` | Where sync state and the cached IoT client certificate live |
| `SYNC_MAX_EDGE` | 1920 | Longest edge in pixels |
| `SYNC_MAX_BYTES` | 740000 | Maximum bytes per uploaded JPEG |
| `SYNC_JPEG_QUALITY` | 90 | Starting JPEG quality (steps down to fit `SYNC_MAX_BYTES`) |
| `PAUSE_ALERT_HOURS` | 4 | Alert when the slideshow has been paused this long |
| `PAUSE_QUIET_HOURS` | frame's own schedule | Hours when a paused state is expected (the frame sleeps). Empty = read the frame's sleep schedule; `none` = alert at any hour; or `21:00-06:00` |
| `FRAME_TIMEZONE` | read from the frame | IANA timezone for the sleep window, e.g. `America/New_York` |
| `OFFLINE_ALERT_HOURS` | 24 | Alert when the frame has been offline this long |
| `COUNT_DROP_ALERT` | 5 | Alert if the frame's photo count drops by more than this between runs |
| `ALERT_WEBHOOK_URL`, `ALERT_WEBHOOK_TEMPLATE` | | Generic JSON webhook, see [docs/alerting.md](docs/alerting.md) |
| `ALERT_COMMAND` | | Command run for each alert (message on stdin) |

Advanced overrides (`COZYLA_API_BASE`, `COZYLA_USER_POOL_ID`, `COZYLA_CLIENT_ID`, `COZYLA_IOT_CLIENT_NAME`) exist
for the case where the vendor changes its endpoints.

## Scheduling and deployment

See [docs/deployment.md](docs/deployment.md): cron, a systemd timer, and a container. Every few hours is plenty.

## Security notes

- Keep `.env` mode 600 and out of version control (`.gitignore` already excludes it).
- `STATE_DIR/iot-client.json` holds a private key for the monitor's IoT client; it is written mode 600.
- A frame's device shadow contains its **Wi-Fi password in plaintext** and account emails. The tool never prints or
  logs it unredacted, and you should do the same if you debug with your own scripts.
- Failure alerts scrub configured secrets from error text before sending.
- Registering the monitor's IoT client adds one extra "APP" client entry to your Cozyla account (the same kind the
  phone app creates). It is created once and reused.

## Limitations in one paragraph

Photo sync and status detection work. Remote **play/pause, wake/sleep and reboot do not**: the frame accepts those
commands and ignores them, and the phone app has no such controls for this model either. Details, evidence and ideas
for going deeper are in [docs/limitations.md](docs/limitations.md). Protocol notes are in
[docs/cozyla-api.md](docs/cozyla-api.md) and [docs/iot-shadow.md](docs/iot-shadow.md).

## Development

```bash
pip install -e '.[dev]'
pytest
```

Tests use fakes for Immich and the frame; nothing touches the network.

## Credits and prior art

This project stands on other people's work. Nothing here copies their code; the facts and approach they surfaced
shaped what was investigated.

- **[Fgruntjes/cozyla-sdk](https://github.com/Fgruntjes/cozyla-sdk)** (MIT): an unofficial client and API write-up for
  a *different* Cozyla backend (the Calendar apps). It showed that decompiling the vendor's apps is a workable way to
  document the cloud API, and its notes on how the vendor's apps authenticate were a useful cross-check. Its endpoints
  are not used here: the photo frame uses a different host and API.
- **XDA Forums thread "CD-3L501F (Lenovo Smart Frame), Bootloader, Firmware, ADB Enable, GSI info"**
  (user deadman96385): hardware and Android facts for a closely related frame model, used for the "deeper options"
  discussion in the limitations doc.
- **[letsteststuff/FrameRevive](https://github.com/letsteststuff/FrameRevive)**: an example of replacing the software on
  a related frame model, cited as a conceptual path in the limitations doc.
- Analysis tools: [jadx](https://github.com/skylot/jadx) (Android decompiler) and
  [hermes-dec](https://github.com/P1sec/hermes-dec) (React Native Hermes bytecode decompiler).
- Libraries: [pycognito](https://github.com/pvizeli/pycognito), [paho-mqtt](https://github.com/eclipse/paho.mqtt.python),
  [Pillow](https://python-pillow.org/), [pillow-heif](https://github.com/bigcat88/pillow_heif), [requests](https://requests.readthedocs.io/).
- The Cozyla web portal bundle and Android app were read to document the endpoints. The Immich REST API is documented
  by the Immich project.

## License

MIT, see [LICENSE](LICENSE).
