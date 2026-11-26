"""Minimal Immich REST client (API key auth). Needs album.read, asset.read and asset.download permissions."""
from __future__ import annotations

import requests


class ImmichClient:
    def __init__(self, base_url: str, api_key: str, session: requests.Session | None = None):
        self._base = base_url.rstrip("/") + "/api"
        self._s = session or requests.Session()
        self._s.headers["x-api-key"] = api_key

    def _get(self, path: str, timeout: int = 60):
        r = self._s.get(f"{self._base}{path}", timeout=timeout)
        r.raise_for_status()
        return r

    def albums(self) -> list[dict]:
        return self._get("/albums", 30).json()

    def get_album(self, album_id: str) -> dict:
        return self._get(f"/albums/{album_id}").json()

    def find_album(self, name: str) -> dict:
        matches = [a for a in self.albums() if a["albumName"] == name]
        if len(matches) != 1:
            raise LookupError(f"{len(matches)} Immich albums named {name!r}; use IMMICH_ALBUM_ID instead")
        return matches[0]

    def album_assets(self, album_id: str) -> list[dict]:
        """Immich 3.x no longer embeds assets in GET /albums/{id}; page through /search/metadata."""
        out, page = [], 1
        while page:
            r = self._s.post(f"{self._base}/search/metadata", timeout=60,
                             json={"albumIds": [album_id], "size": 500, "page": page})
            r.raise_for_status()
            assets = r.json()["assets"]
            out += assets["items"]
            page = int(assets["nextPage"]) if assets.get("nextPage") else 0
        return out

    def download_original(self, asset_id: str) -> bytes:
        return self._get(f"/assets/{asset_id}/original", 300).content
