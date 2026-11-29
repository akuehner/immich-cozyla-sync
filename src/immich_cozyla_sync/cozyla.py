"""Unofficial Cozyla photo-frame client (the JSON API behind the vendor's web portal). See docs/cozyla-api.md."""
from __future__ import annotations

import base64
import json
import time
import uuid

import requests

PHOTO_CHANNEL_TYPES = ("localPhoto", "photo", "FamilyShare")
HIDDEN_CHANNEL_TYPES = {"clock", "recommendation", "gallery"}
BATCH_SIZE = 100


class CozylaError(RuntimeError):
    pass


class CozylaClient:
    def __init__(self, email: str, password: str, *, base_url: str, user_pool_id: str, client_id: str,
                 session: requests.Session | None = None):
        self._email, self._password = email, password
        self._base, self._pool, self._client = base_url, user_pool_id, client_id
        self._s = session or requests.Session()
        self._cognito = None
        self._username = ""

    @classmethod
    def from_config(cls, cfg) -> "CozylaClient":
        return cls(cfg.cozyla_email, cfg.cozyla_password, base_url=cfg.cozyla_api_base,
                   user_pool_id=cfg.cozyla_user_pool_id, client_id=cfg.cozyla_client_id)

    # --- auth / transport -------------------------------------------------
    def login(self) -> None:
        from pycognito import Cognito  # imported lazily so tests and --help stay light

        self._cognito = Cognito(self._pool, self._client, username=self._email)
        self._cognito.authenticate(password=self._password)
        payload = self._cognito.id_token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        self._username = claims.get("cognito:username", self._email)

    def _post(self, path: str, body: dict | None = None) -> dict:
        self._cognito.check_token()  # refreshes near expiry
        r = self._s.post(self._base + path.lstrip("/"), json=body or {}, timeout=300,
                         headers={"Authorization": self._cognito.id_token, "username": self._username})
        if r.status_code == 413:
            raise CozylaError("request body too large (413); lower SYNC_MAX_BYTES")
        r.raise_for_status()
        if not r.content:
            raise CozylaError(f"{path}: empty response")
        return r.json()

    def _ok(self, path: str, body: dict | None = None) -> dict:
        data = self._post(path, body)
        if "code" in data and str(data["code"]) != "0":
            raise CozylaError(f"{path}: code={data.get('code')} message={data.get('message')}")
        return data

    # --- devices / albums -------------------------------------------------
    def devices(self) -> list[dict]:
        return self._ok("/gift-server/webClient/deviceList")["result"]

    def sleep_schedule(self, device_uid: str) -> dict:
        """The frame's configured sleep schedule: {"enabled": bool, "window": "21:0-06:00", "timezone": "America/..."}.

        Missing pieces come back as None/empty rather than raising: the schedule only refines alerting.
        """
        out: dict = {"enabled": None, "window": "", "timezone": ""}
        try:
            res = self._ok("/device/channel/settings/deviceSettingsConfigQuery", {"deviceUid": device_uid})["result"]
            sleep = json.loads(res.get("sleepMode") or "{}")
            out["enabled"] = sleep.get("sleep_mode")
            out["window"] = sleep.get("sleep_mode_time") or ""
        except (CozylaError, ValueError, KeyError, TypeError, requests.RequestException):
            pass
        try:
            res = self._ok("/device/channel/settings/info", {"deviceUid": device_uid})["result"]
            content = json.loads(res.get("channelSettingsContent") or "{}")
            out["timezone"] = (content.get("deviceConfigure") or {}).get("deviceTimeZone") or ""
        except (CozylaError, ValueError, KeyError, TypeError, requests.RequestException):
            pass
        return out

    def channels(self, device_uid: str) -> list[dict]:
        res = self._ok("/gift-server/webClient/deviceChannelList", {"deviceUid": device_uid})["result"]
        return [c for c in res if c.get("channelType") not in HIDDEN_CHANNEL_TYPES]

    def create_channel(self, device_uid: str, name: str) -> dict:
        order = max([c.get("channelOrder", 0) for c in self.channels(device_uid)] + [0]) + 1
        res = self._ok("/gift-server/webClient/createNewChannel", {
            "channelName": name, "deviceUid": device_uid, "channelOrder": order, "channelType": "localPhoto"})
        for c in res["result"]:
            if c.get("channelName") == name and c.get("channelOrder") == order:
                return c
        raise CozylaError("created album not found in response")

    def list_media(self, device_uid: str, channel: dict, page_size: int = 50) -> list[dict]:
        page, out = 1, []
        while True:
            res = self._ok("/gift-server/webClient/deviceChannelMediaList", {
                "deviceUid": device_uid, "channelUid": channel["channelUid"],
                "channelType": channel["channelType"], "pageNum": page, "pageSize": page_size})
            rl = res["result"].get("resultList") or {}
            items = rl.get("resultList") or []
            out += items
            if len(out) >= rl.get("total", 0) or not items:
                return out
            page += 1

    # --- upload -----------------------------------------------------------
    def upload_file(self, filename: str, data: bytes) -> tuple[dict, str]:
        """Step 1: upload content, get the server-side key and hashes."""
        res = self._post("/gift-server/webClient/generatePresignedUrl",
                         {"fileName": filename, "file": base64.b64encode(data).decode()})
        key = res.get("file_key") or res.get("file_full_path")
        if not key:
            raise CozylaError(f"upload {filename}: unexpected response keys {sorted(res)}")
        return res, key

    def register(self, device_uid: str, channel: dict, media: list[dict], batch_id: str, is_over: bool) -> None:
        """Step 2: attach uploaded files to an album."""
        self._ok("/gift-server/webClient/webUpload/upload", {
            "deviceUid": device_uid, "channelUid": channel["channelUid"],
            "channelName": channel["channelName"], "channelType": channel["channelType"],
            "mediaDetailDtoList": media, "uploadBatchId": batch_id, "isOver": is_over})

    @staticmethod
    def media_entry(filename: str, key: str, upload_res: dict, width: int, height: int, created_ms: int,
                    origin_hash: str = "") -> dict:
        return {"fileType": "localPhoto", "fileName": filename, "direction": 1 if width > height else 0,
                "filePath": key, "width": width, "height": height, "location": "",
                "originImgHash": origin_hash, "imgHash": upload_res.get("imgHash", ""),
                "fileSize": upload_res.get("fileSize", ""), "createDate": created_ms,
                "longitude": "", "latitude": ""}

    @staticmethod
    def new_batch_id() -> str:
        return f"{int(time.time() * 1000)}-{uuid.uuid4().hex[:8]}"
