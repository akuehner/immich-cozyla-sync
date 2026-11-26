import pytest

from immich_cozyla_sync.alerts import Alerter
from immich_cozyla_sync.config import Config
from immich_cozyla_sync.state import State


class Recorder:
    """Alerter stand-in capturing (kind, message)."""

    def __init__(self):
        self.sent = []

    def send(self, kind, message):
        self.sent.append((kind, message))


@pytest.fixture
def rec():
    return Recorder()


@pytest.fixture
def state(tmp_path):
    return State(tmp_path / "state")


@pytest.fixture
def cfg(tmp_path):
    return Config(immich_url="http://immich.test", immich_api_key="K", immich_album_id="alb",
                  cozyla_email="u@example.test", cozyla_password="pw", state_dir=tmp_path / "state")
