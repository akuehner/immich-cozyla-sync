import json
import sys

import pytest

from immich_cozyla_sync.alerts import Alerter, render_template


def test_template_escapes_message():
    body = render_template('{"content": "$MESSAGE", "k": "$KIND"}', "frame_paused", 'He said "hi"\nline2')
    assert json.loads(body) == {"content": 'He said "hi"\nline2', "k": "frame_paused"}


def test_broken_template_rejected():
    with pytest.raises(ValueError):
        render_template('{"text": $MESSAGE', "k", "m")


def test_webhook_post_and_command_env():
    posts, runs = [], []
    a = Alerter("http://hook", '{"text": "$MESSAGE"}', "my-notify --flag",
                post=lambda url, **kw: posts.append((url, kw)),
                run=lambda argv, **kw: runs.append((argv, kw)))
    a.send("run_failed", "boom")
    assert posts[0][0] == "http://hook" and json.loads(posts[0][1]["data"]) == {"text": "boom"}
    argv, kw = runs[0]
    assert argv == ["my-notify", "--flag"] and kw["input"] == "boom"
    assert kw["env"]["ALERT_KIND"] == "run_failed" and kw["env"]["ALERT_MESSAGE"] == "boom"


def test_delivery_failures_never_raise(capsys):
    def bad(*a, **k):
        raise RuntimeError("down")

    Alerter("http://hook", post=bad, run=bad, command="x").send("k", "m")
    assert "failed" in capsys.readouterr().err


def test_disabled_when_unconfigured():
    a = Alerter()
    assert not a.enabled
    a.send("k", "m")  # no-op, no error


def test_real_command_receives_stdin(tmp_path):
    out = tmp_path / "out.txt"
    script = tmp_path / "n.py"
    script.write_text(f"import sys,os;open({str(out)!r},'w').write(os.environ['ALERT_KIND']+':'+sys.stdin.read())")
    Alerter(command=f"{sys.executable} {script}").send("frame_online", "hello")
    assert out.read_text() == "frame_online:hello"
