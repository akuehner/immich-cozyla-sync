import pytest

from immich_cozyla_sync import alerts as A
from immich_cozyla_sync.config import Config
from immich_cozyla_sync.sync import SyncError, pick_channel, pick_device, run_sync


class FakeImmich:
    def __init__(self, assets, album_name="Album"):
        self.assets, self.album_name = assets, album_name
        self.downloads = []

    def get_album(self, album_id):
        return {"id": album_id, "albumName": self.album_name}

    def find_album(self, name):
        return {"id": "by-name", "albumName": name}

    def album_assets(self, album_id):
        return self.assets

    def download_original(self, asset_id):
        self.downloads.append(asset_id)
        return b"orig-" + asset_id.encode()


class FakeCozyla:
    def __init__(self, media=None, channels=None, devices=None):
        self.shared = {"channelUid": "c1", "channelName": "Shared", "channelType": "FamilyShare"}
        self._channels = channels if channels is not None else [self.shared]
        self._devices = devices or [{"deviceUid": "d1", "deviceName": "Frame"}]
        self.media = media or {}
        self.uploads, self.registered, self.created = [], [], []

    def devices(self):
        return self._devices

    def channels(self, uid):
        return self._channels

    def list_media(self, uid, channel):
        return [{"fileName": n} for n in self.media.get(channel["channelUid"], [])]

    def upload_file(self, filename, data):
        self.uploads.append(filename)
        return {"imgHash": "h", "fileSize": len(data)}, f"key/{filename}"

    def register(self, uid, channel, media, batch_id, is_over):
        self.registered.append((channel["channelName"], [m["fileName"] for m in media], is_over))

    def create_channel(self, uid, name):
        self.created.append(name)
        return {"channelUid": "new", "channelName": name, "channelType": "localPhoto"}

    media_entry = staticmethod(lambda f, k, r, w, h, c, o="": {"fileName": f})
    new_batch_id = staticmethod(lambda: "b1")


def asset(i, name=None, type_="IMAGE"):
    return {"id": f"id{i}", "originalFileName": name or f"p{i}.jpg", "type": type_, "fileCreatedAt": "2026-01-01T00:00:00Z"}


def fake_prepare(data, *a):
    if data == b"orig-idbad":
        raise ValueError("corrupt")
    return b"jpeg", 100, 80


def go(cfg, immich, cz, state, rec, **kw):
    return run_sync(cfg, immich, cz, state, rec, prepare=fake_prepare, log=lambda *_: None, **kw)


def test_sends_new_and_skips_duplicates_by_normalised_name(cfg, state, rec):
    cz = FakeCozyla(media={"c1": ["p1.jpg", "PXL_9.jpg"]})
    im = FakeImmich([asset(1), asset(2), asset(9, "PXL_9.MP.jpg"), asset(3, "v.mp4", "VIDEO")])
    r = go(cfg, im, cz, state, rec)
    assert r.sent == 1 and r.duplicates == 2
    assert cz.uploads == ["p2.jpg"] and cz.registered == [("Shared", ["p2.jpg"], True)]
    assert "id1" not in im.downloads  # duplicates are never downloaded


def test_second_run_is_a_noop_via_state(cfg, state, rec):
    cz, im = FakeCozyla(), FakeImmich([asset(1), asset(2)])
    go(cfg, im, cz, state, rec)
    cz2 = FakeCozyla()
    r = go(cfg, im, cz2, state, rec)
    assert r.sent == 0 and cz2.uploads == []


def test_deleted_from_frame_is_not_resent(cfg, state, rec):
    im = FakeImmich([asset(1)])
    go(cfg, im, FakeCozyla(), state, rec)
    cz = FakeCozyla(media={})  # user deleted it from the frame afterwards
    assert go(cfg, im, cz, state, rec).sent == 0


def test_batching_marks_only_last_batch_over(cfg, state, rec):
    im = FakeImmich([asset(i) for i in range(250)])
    cz = FakeCozyla()
    go(cfg, im, cz, state, rec)
    assert [len(f) for _, f, _ in cz.registered] == [100, 100, 50]
    assert [o for *_, o in cz.registered] == [False, False, True]


def test_one_bad_file_does_not_block_and_alerts_once(cfg, state, rec):
    im = FakeImmich([asset(1), asset("bad"), asset(3)])
    cz = FakeCozyla()
    r = go(cfg, im, cz, state, rec)
    assert r.sent == 2 and len(r.failed) == 1
    assert [k for k, _ in rec.sent] == [A.PHOTOS_FAILED]
    go(cfg, im, FakeCozyla(), state, rec)  # same failure set again: no repeat alert
    assert [k for k, _ in rec.sent] == [A.PHOTOS_FAILED]


def test_dry_run_uploads_nothing(cfg, state, rec):
    im, cz = FakeImmich([asset(1)]), FakeCozyla()
    r = go(cfg, im, cz, state, rec, dry_run=True)
    assert r.candidates == 1 and r.sent == 0 and cz.uploads == [] and im.downloads == []


def test_limit(cfg, state, rec):
    r = go(cfg, FakeImmich([asset(i) for i in range(5)]), FakeCozyla(), state, rec, limit=2)
    assert r.sent == 2


def test_missing_target_album_refuses_without_create_flag(cfg, state, rec):
    cz = FakeCozyla(channels=[{"channelUid": "x", "channelName": "Other", "channelType": "localPhoto"}])
    with pytest.raises(SyncError):
        go(cfg, FakeImmich([asset(1)]), cz, state, rec)
    assert cz.created == []


def test_create_flag_creates_named_album(tmp_path, state, rec):
    cfg = Config(immich_album_id="a", cozyla_album="Family", cozyla_create_album=True, state_dir=tmp_path)
    cz = FakeCozyla(channels=[])
    go(cfg, FakeImmich([asset(1)]), cz, state, rec)
    assert cz.created == ["Family"] and cz.registered[0][0] == "Family"


def test_count_drop_alert(cfg, state, rec):
    im = FakeImmich([])
    go(cfg, im, FakeCozyla(media={"c1": [f"p{i}.jpg" for i in range(20)]}), state, rec)
    assert rec.sent == []
    go(cfg, im, FakeCozyla(media={"c1": ["p0.jpg"]}), state, rec)
    assert [k for k, _ in rec.sent] == [A.COUNT_DROP]


def test_pick_device_and_channel():
    devs = [{"deviceUid": "1", "deviceName": "A"}, {"deviceUid": "2", "deviceName": "B"}]
    assert pick_device(devs, "B")["deviceUid"] == "2"
    with pytest.raises(SyncError):
        pick_device(devs, "")
    with pytest.raises(SyncError):
        pick_device(devs, "nope")
    chans = [{"channelName": "Mine", "channelType": "localPhoto"}, {"channelName": "Sh", "channelType": "FamilyShare"}]
    assert pick_channel(chans, "")["channelName"] == "Sh"
    assert pick_channel(chans, "Mine")["channelName"] == "Mine"
    assert pick_channel(chans, "zzz") is None
