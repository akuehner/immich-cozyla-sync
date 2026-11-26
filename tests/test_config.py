import pytest

from immich_cozyla_sync.config import Config, ConfigError, parse_env_file


def test_parse_env_file():
    text = "# c\nA=1\n\nB='two words'\nC=\"x\"\nD = spaced \nbad line\n"
    assert parse_env_file(text) == {"A": "1", "B": "two words", "C": "x", "D": "spaced"}


def test_defaults_and_overrides():
    c = Config.from_env({"IMMICH_URL": "http://h/", "SYNC_MAX_EDGE": "1280", "COZYLA_CREATE_ALBUM": "yes"})
    assert c.immich_url == "http://h" and c.max_edge == 1280 and c.cozyla_create_album
    assert c.max_bytes == 740_000 and c.pause_alert_hours == 4.0


def test_bad_number_names_variable_not_value():
    with pytest.raises(ConfigError) as e:
        Config.from_env({"SYNC_MAX_EDGE": "secret-ish"})
    assert "SYNC_MAX_EDGE" in str(e.value) and "secret-ish" not in str(e.value)


def test_require_lists_missing_names_only():
    c = Config.from_env({"IMMICH_URL": "http://h"})
    with pytest.raises(ConfigError) as e:
        c.require_immich()
    assert "IMMICH_API_KEY" in str(e.value)
    with pytest.raises(ConfigError):
        c.require_album()


def test_secrets_listed():
    c = Config.from_env({"IMMICH_API_KEY": "k", "COZYLA_PASSWORD": "p", "ALERT_WEBHOOK_URL": "http://w"})
    assert set(c.secrets()) == {"k", "p", "http://w"}
