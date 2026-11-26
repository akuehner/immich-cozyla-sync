"""Command line interface: sync | monitor | run | list-albums | shadow."""
from __future__ import annotations

import argparse
import os
import sys

from . import __version__
from . import alerts as A
from .config import Config, ConfigError, load_env_file
from .cozyla import CozylaClient
from .immich import ImmichClient
from .state import State


def scrub(text: str, secrets: list[str]) -> str:
    for s in secrets:
        text = text.replace(s, "<secret>")
    return text


def _login(cfg: Config) -> CozylaClient:
    cfg.require_cozyla()
    cz = CozylaClient.from_config(cfg)
    cz.login()
    return cz


def cmd_list_albums(cfg, args, alerter, state) -> int:
    cfg.require_immich()
    for a in ImmichClient(cfg.immich_url, cfg.immich_api_key).albums():
        print(f"{a['assetCount']:>7}  {a['id']}  {a['albumName']}")
    return 0


def cmd_sync(cfg, args, alerter, state) -> int:
    from .sync import run_sync

    cfg.require_immich()
    cfg.require_album()
    run_sync(cfg, ImmichClient(cfg.immich_url, cfg.immich_api_key), _login(cfg), state, alerter,
             dry_run=getattr(args, "dry_run", False), limit=getattr(args, "limit", 0))
    return 0


def cmd_monitor(cfg, args, alerter, state) -> int:
    from .monitor import run_monitor

    return 1 if run_monitor(cfg, _login(cfg), state, alerter).status == "unknown" else 0


def cmd_run(cfg, args, alerter, state) -> int:
    """Sync then monitor, as a scheduled job. Each stage alerts on its own failure; non-zero exit if any failed."""
    rc = 0
    for name, fn in (("sync", cmd_sync), ("monitor", cmd_monitor)):
        try:
            rc |= fn(cfg, args, alerter, state)
        except Exception as e:  # noqa: BLE001
            msg = scrub(f"{type(e).__name__}: {e}", cfg.secrets())[:500]
            alerter.send(A.RUN_FAILED, f"immich-cozyla-sync {name} failed: {msg}")
            print(f"{name} failed: {msg}", file=sys.stderr)
            rc = 1
    return rc


def cmd_shadow(cfg, args, alerter, state) -> int:
    from . import iot
    from .sync import pick_device

    cz = _login(cfg)
    device = pick_device(cz.devices(), cfg.cozyla_device)
    doc = iot.get_shadow(iot.register_client(cz, state, cfg.iot_client_name), device["deviceUid"])
    if not doc:
        print("no shadow reply", file=sys.stderr)
        return 1
    iot.debug_print(doc)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="immich-cozyla-sync", description=__doc__)
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument("--env-file", help="KEY=VALUE file; real environment variables take precedence")
    p.add_argument("--state-dir", help="override STATE_DIR")
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("sync", help="sync the Immich album to the frame")
    s.add_argument("--dry-run", action="store_true", help="show what would be sent; upload nothing")
    s.add_argument("--limit", type=int, default=0, help="send at most N photos")
    sub.add_parser("monitor", help="alert if the frame is offline or paused too long")
    r = sub.add_parser("run", help="sync, then monitor (for schedulers)")
    r.add_argument("--dry-run", action="store_true")
    r.add_argument("--limit", type=int, default=0)
    sub.add_parser("list-albums", help="list Immich albums (count, id, name)")
    sub.add_parser("shadow", help="print the frame's reported state, secrets redacted (debugging)")
    return p


COMMANDS = {"sync": cmd_sync, "monitor": cmd_monitor, "run": cmd_run, "list-albums": cmd_list_albums,
            "shadow": cmd_shadow}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        env = load_env_file(args.env_file) if args.env_file else dict(os.environ)
        if args.state_dir:
            env["STATE_DIR"] = args.state_dir
        cfg = Config.from_env(env)
    except (ConfigError, OSError) as e:
        print(f"configuration error: {e}", file=sys.stderr)
        return 2
    alerter = A.Alerter.from_config(cfg)
    state = State(cfg.state_dir)
    try:
        return COMMANDS[args.command](cfg, args, alerter, state)
    except ConfigError as e:
        print(f"configuration error: {e}", file=sys.stderr)
        return 2
    except Exception as e:  # noqa: BLE001
        msg = scrub(f"{type(e).__name__}: {e}", cfg.secrets())[:500]
        if args.command in ("sync", "monitor"):
            alerter.send(A.RUN_FAILED, f"immich-cozyla-sync {args.command} failed: {msg}")
        print(f"{args.command} failed: {msg}", file=sys.stderr)
        return 1
