"""Immich album -> Cozyla album sync engine (client-side dedupe, resumable, alert-aware)."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from . import alerts as A
from .cozyla import BATCH_SIZE, PHOTO_CHANNEL_TYPES
from .imaging import prepare as default_prepare
from .names import norm

SYNCED = "synced.json"  # immich asset id -> uploaded filename
META = "sync-meta.json"  # frame_total, failed ids


class SyncError(RuntimeError):
    pass


@dataclass
class SyncResult:
    target_album: str = ""
    candidates: int = 0
    duplicates: int = 0
    sent: int = 0
    failed: dict = field(default_factory=dict)
    frame_total: int = 0
    dry_run: bool = False


def pick_device(devices: list[dict], name: str) -> dict:
    if name:
        for d in devices:
            if d.get("deviceName") == name:
                return d
        raise SyncError(f"no frame named {name!r}; available: {sorted(d.get('deviceName', '?') for d in devices)}")
    if len(devices) != 1:
        raise SyncError("account has %d frames; set COZYLA_DEVICE to one of: %s" % (
            len(devices), sorted(d.get("deviceName", "?") for d in devices)))
    return devices[0]


def pick_channel(channels: list[dict], name: str) -> dict | None:
    """Default target: the frame's shared album (type FamilyShare). COZYLA_ALBUM selects any photo album by name."""
    for c in channels:
        if (c.get("channelName") == name) if name else (c.get("channelType") == "FamilyShare"):
            return c
    return None


def _created_ms(asset: dict) -> int:
    ts = asset.get("fileCreatedAt") or asset.get("localDateTime")
    return int(datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp() * 1000) if ts else 0


def run_sync(cfg, immich, cozyla, state, alerter, *, dry_run: bool = False, limit: int = 0,
             prepare: Callable = default_prepare, log: Callable = print) -> SyncResult:
    """Cozyla client must already be logged in."""
    result = SyncResult(dry_run=dry_run)
    album = immich.get_album(cfg.immich_album_id) if cfg.immich_album_id else immich.find_album(cfg.immich_album)
    synced = state.load(SYNCED)
    images = [a for a in immich.album_assets(album["id"]) if a["type"] == "IMAGE" and a["id"] not in synced]

    device = pick_device(cozyla.devices(), cfg.cozyla_device)
    uid = device["deviceUid"]
    channels = cozyla.channels(uid)
    channel = pick_channel(channels, cfg.cozyla_album)
    result.target_album = (channel or {}).get("channelName", cfg.cozyla_album or "(shared album)")

    # The server does not dedupe: skip anything already in any photo album on the frame, by normalised name.
    on_frame: set[str] = set()
    for c in channels:
        if c.get("channelType") in PHOTO_CHANNEL_TYPES:
            media = cozyla.list_media(uid, c)
            result.frame_total += len(media)
            on_frame |= {norm(m["fileName"]) for m in media}
    todo = [a for a in images if norm(a["originalFileName"]) not in on_frame]
    result.duplicates = len(images) - len(todo)
    result.candidates = len(todo)
    if limit:
        todo = todo[:limit]
    log(f"album {album['albumName']!r}: {len(todo)} to send, {result.duplicates} already on frame, "
        f"target {result.target_album!r} ({'exists' if channel else 'missing'})")

    meta = state.load(META)
    if dry_run or not todo:
        _count_check(cfg, alerter, meta, result.frame_total)
        state.save(META, meta)
        return result
    if channel is None:
        if not (cfg.cozyla_create_album and cfg.cozyla_album):
            raise SyncError("target album not found; set COZYLA_ALBUM to an existing album, or "
                            "COZYLA_ALBUM plus COZYLA_CREATE_ALBUM=1 to create one")
        channel = cozyla.create_channel(uid, cfg.cozyla_album)

    ready = []
    for a in todo:  # one bad file must not block the rest
        fname = norm(a["originalFileName"], keep_case=True) + ".jpg"
        try:
            original = immich.download_original(a["id"])
            jpeg, w, h = prepare(original, cfg.max_edge, cfg.max_bytes, cfg.jpeg_quality)
            res, key = cozyla.upload_file(fname, jpeg)
        except Exception as e:  # noqa: BLE001
            result.failed[a["id"]] = f"{a['originalFileName']}: {type(e).__name__}: {str(e)[:120]}"
            continue
        ready.append((a["id"], fname, cozyla.media_entry(fname, key, res, w, h, _created_ms(a),
                                                         hashlib.sha256(original).hexdigest())))
    batch_id = cozyla.new_batch_id()
    for i in range(0, len(ready), BATCH_SIZE):
        chunk = ready[i:i + BATCH_SIZE]
        cozyla.register(uid, channel, [m for _, _, m in chunk], batch_id, i + BATCH_SIZE >= len(ready))
        synced.update({aid: fname for aid, fname, _ in chunk})
        state.save(SYNCED, synced)  # persist per batch so a crash never re-sends registered photos
        log(f"registered {min(i + BATCH_SIZE, len(ready))}/{len(ready)}")
    result.sent = len(ready)
    log(f"sent {result.sent}, failed {len(result.failed)}")

    if result.failed and set(result.failed) != set(meta.get("failed", [])):  # once per distinct failure set
        alerter.send(A.PHOTOS_FAILED, "%d photo(s) failed to sync:\n%s" % (
            len(result.failed), "\n".join(sorted(result.failed.values())[:15])))
    meta["failed"] = sorted(result.failed)
    result.frame_total += result.sent
    _count_check(cfg, alerter, meta, result.frame_total)
    state.save(META, meta)
    return result


def _count_check(cfg, alerter, meta: dict, total_now: int) -> None:
    before = meta.get("frame_total")
    if before and total_now < before - cfg.count_drop_alert:
        alerter.send(A.COUNT_DROP, f"The frame's photo count dropped from {before} to {total_now}.")
    meta["frame_total"] = total_now
