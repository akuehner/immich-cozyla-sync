from immich_cozyla_sync.cli import main, scrub


def test_scrub_removes_secrets():
    assert scrub("login failed for pw123 at http://hook", ["pw123", "http://hook"]) == "login failed for <secret> at <secret>"


def test_missing_config_exits_2(monkeypatch, tmp_path, capsys):
    for k in ("IMMICH_URL", "IMMICH_API_KEY", "COZYLA_EMAIL", "COZYLA_PASSWORD"):
        monkeypatch.delenv(k, raising=False)
    assert main(["--state-dir", str(tmp_path), "list-albums"]) == 2
    assert "IMMICH_URL" in capsys.readouterr().err


def test_env_file_is_loaded(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("IMMICH_URL", raising=False)
    env = tmp_path / "e.env"
    env.write_text("IMMICH_URL=http://example.invalid\n")
    assert main(["--env-file", str(env), "list-albums"]) == 2  # URL ok, API key still missing
    err = capsys.readouterr().err
    assert "IMMICH_API_KEY" in err and "IMMICH_URL" not in err
