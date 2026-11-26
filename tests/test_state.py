import stat

from immich_cozyla_sync.state import State


def test_roundtrip_and_default(tmp_path):
    s = State(tmp_path / "d")
    assert s.load("x.json") == {}
    s.save("x.json", {"a": 1})
    assert s.load("x.json") == {"a": 1}


def test_private_files_are_0600(tmp_path):
    s = State(tmp_path)
    s.save("cred.json", {"k": "v"}, private=True)
    assert stat.S_IMODE((tmp_path / "cred.json").stat().st_mode) == 0o600
    assert list(tmp_path.glob(".cred.json.*")) == []  # no temp leftovers
