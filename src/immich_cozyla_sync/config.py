"""Configuration from environment variables (optionally seeded from an env file)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping


class ConfigError(ValueError):
    """Missing or invalid configuration. The message names the variables, never their values."""


def parse_env_file(text: str) -> dict[str, str]:
    """Parse KEY=VALUE lines. Ignores blanks and # comments; strips one pair of surrounding quotes."""
    out: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        out[key] = value
    return out


def load_env_file(path: str | Path, env: dict[str, str] | None = None) -> dict[str, str]:
    """Merge an env file under the given environment (real environment variables win)."""
    merged = dict(parse_env_file(Path(path).read_text()))
    merged.update(os.environ if env is None else env)
    return merged


def _flag(value: str) -> bool:
    return value.strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Config:
    # Immich
    immich_url: str = ""
    immich_api_key: str = ""
    immich_album_id: str = ""
    immich_album: str = ""
    # Cozyla
    cozyla_email: str = ""
    cozyla_password: str = ""
    cozyla_device: str = ""
    cozyla_album: str = ""
    cozyla_create_album: bool = False
    # Behaviour
    state_dir: Path = Path("state")
    max_edge: int = 1920
    max_bytes: int = 740_000
    jpeg_quality: int = 90
    pause_alert_hours: float = 4.0
    pause_quiet_hours: str = ""  # "" = use the frame's own sleep schedule, "none" = alert at any hour, or "21:00-06:00"
    frame_timezone: str = ""  # "" = read it from the frame; IANA name such as "America/New_York"
    offline_alert_hours: float = 24.0
    count_drop_alert: int = 5
    # Alerts (all optional; both channels can be used together)
    alert_webhook_url: str = ""
    alert_webhook_template: str = '{"text": "$MESSAGE"}'
    alert_command: str = ""
    # Vendor endpoints (override only if the vendor changes them)
    cozyla_api_base: str = "https://album-server.api.prod.mycozyla.com/"
    cozyla_user_pool_id: str = "us-east-1_Lxd9lNQrO"
    cozyla_client_id: str = "6klsa2da1ipbt1ajfh0d3cueq5"
    iot_client_name: str = "immich-cozyla-sync"

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Config":
        e = os.environ if env is None else env

        def s(name: str, default: str = "") -> str:
            return e.get(name, default).strip()

        def num(name: str, default, cast):
            raw = s(name)
            if not raw:
                return default
            try:
                return cast(raw)
            except ValueError:
                raise ConfigError(f"{name} must be a number") from None

        defaults = cls()
        return cls(
            immich_url=s("IMMICH_URL").rstrip("/"),
            immich_api_key=s("IMMICH_API_KEY"),
            immich_album_id=s("IMMICH_ALBUM_ID"),
            immich_album=s("IMMICH_ALBUM"),
            cozyla_email=s("COZYLA_EMAIL"),
            cozyla_password=e.get("COZYLA_PASSWORD", ""),
            cozyla_device=s("COZYLA_DEVICE"),
            cozyla_album=s("COZYLA_ALBUM"),
            cozyla_create_album=_flag(s("COZYLA_CREATE_ALBUM")),
            state_dir=Path(s("STATE_DIR") or defaults.state_dir),
            max_edge=num("SYNC_MAX_EDGE", defaults.max_edge, int),
            max_bytes=num("SYNC_MAX_BYTES", defaults.max_bytes, int),
            jpeg_quality=num("SYNC_JPEG_QUALITY", defaults.jpeg_quality, int),
            pause_alert_hours=num("PAUSE_ALERT_HOURS", defaults.pause_alert_hours, float),
            pause_quiet_hours=s("PAUSE_QUIET_HOURS"),
            frame_timezone=s("FRAME_TIMEZONE"),
            offline_alert_hours=num("OFFLINE_ALERT_HOURS", defaults.offline_alert_hours, float),
            count_drop_alert=num("COUNT_DROP_ALERT", defaults.count_drop_alert, int),
            alert_webhook_url=s("ALERT_WEBHOOK_URL"),
            alert_webhook_template=s("ALERT_WEBHOOK_TEMPLATE") or defaults.alert_webhook_template,
            alert_command=s("ALERT_COMMAND"),
            cozyla_api_base=s("COZYLA_API_BASE") or defaults.cozyla_api_base,
            cozyla_user_pool_id=s("COZYLA_USER_POOL_ID") or defaults.cozyla_user_pool_id,
            cozyla_client_id=s("COZYLA_CLIENT_ID") or defaults.cozyla_client_id,
            iot_client_name=s("COZYLA_IOT_CLIENT_NAME") or defaults.iot_client_name,
        )

    def _require(self, pairs: dict[str, str]) -> None:
        missing = [name for name, value in pairs.items() if not value]
        if missing:
            raise ConfigError("missing required settings: " + ", ".join(missing))

    def require_immich(self) -> None:
        self._require({"IMMICH_URL": self.immich_url, "IMMICH_API_KEY": self.immich_api_key})

    def require_album(self) -> None:
        if not (self.immich_album_id or self.immich_album):
            raise ConfigError("set IMMICH_ALBUM_ID (preferred) or IMMICH_ALBUM (exact name)")

    def require_cozyla(self) -> None:
        self._require({"COZYLA_EMAIL": self.cozyla_email, "COZYLA_PASSWORD": self.cozyla_password})

    def secrets(self) -> list[str]:
        """Values that must never appear in logs or alerts."""
        return [v for v in (self.immich_api_key, self.cozyla_password, self.alert_webhook_url) if v]
