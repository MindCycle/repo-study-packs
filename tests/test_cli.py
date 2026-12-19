import json
import shutil
from pathlib import Path

import pytest
import test_generate as tg

import rsp.__main__ as cli

FIX = Path(__file__).parent / "fixtures"


def test_check_ok():
    assert cli.main(["check", str(FIX / "pack_min.json")]) == 0


def test_check_quotes_with_root():
    assert cli.main(["check", str(FIX / "pack_min.json"), "--root", str(FIX / "minirepo")]) == 0


def test_check_broken(tmp_path):
    p = json.loads((FIX / "pack_min.json").read_text())
    p["url"] = "javascript:alert(1)"
    f = tmp_path / "bad.json"
    f.write_text(json.dumps(p))
    assert cli.main(["check", str(f)]) == 1


def test_review_drop_one(tmp_path, monkeypatch):
    f = tmp_path / "pack.json"
    shutil.copy(FIX / "pack_min.json", f)
    answers = iter(["k"] * 6 + ["d"] + ["k"] * 11)
    monkeypatch.setattr("builtins.input", lambda *_: next(answers))
    assert cli.main(["review", str(f)]) == 0
    out = json.loads((tmp_path / "pack.reviewed.json").read_text())
    assert len(out["cards"]) == 11
    assert len(out["evidence"]["cards"]) == 11
    assert out["review"] == {"kept": 17, "dropped": 1, "edited": 0}


def test_review_edit_and_quit(tmp_path, monkeypatch):
    f = tmp_path / "pack.json"
    shutil.copy(FIX / "pack_min.json", f)
    answers = iter(["e", "title", "A better title", "q"])
    monkeypatch.setattr("builtins.input", lambda *_: next(answers))
    assert cli.main(["review", str(f)]) == 0
    out = json.loads((tmp_path / "pack.reviewed.json").read_text())
    assert out["steps"][0][1] == "A better title"
    assert len(out["cards"]) == 12
    assert out["review"]["edited"] == 1


def test_make_with_fake_model(tmp_path, monkeypatch):
    repo = tmp_path / "minirepo"
    shutil.copytree(FIX / "minirepo", repo)
    monkeypatch.setattr(cli, "clone", lambda url, ref, dest: (repo, "c" * 40))
    chat = tg.StageChat(tg.plan(), {"cards": [tg.card(i) for i in range(12)], "explain": tg.EXPLAIN})
    monkeypatch.setattr(cli, "Chat", lambda *a, **k: chat)
    out = tmp_path / "out.json"
    assert (
        cli.main(["make", "https://github.com/example/minirepo", "--out", str(out), "--cache", str(tmp_path / "c")])
        == 0
    )
    pack = json.loads(out.read_text())
    assert pack["id"] == "minirepo"
    assert pack["commit"] == "c" * 40


def test_make_thin_exits_2(tmp_path, monkeypatch):
    repo = tmp_path / "minirepo"
    shutil.copytree(FIX / "minirepo", repo)
    monkeypatch.setattr(cli, "clone", lambda url, ref, dest: (repo, "c" * 40))
    chat = tg.StageChat(tg.plan(n_steps=3), {"cards": [], "explain": tg.EXPLAIN})
    monkeypatch.setattr(cli, "Chat", lambda *a, **k: chat)
    assert (
        cli.main(
            [
                "make",
                "https://github.com/example/minirepo",
                "--out",
                str(tmp_path / "o.json"),
                "--cache",
                str(tmp_path / "c"),
            ]
        )
        == 2
    )


def test_make_reports_unreachable_endpoint(tmp_path, monkeypatch, capsys):
    import urllib.error

    repo = tmp_path / "minirepo"
    shutil.copytree(FIX / "minirepo", repo)
    monkeypatch.setattr(cli, "clone", lambda url, ref, dest: (repo, "c" * 40))

    class Down:
        def complete(self, *a, **k):
            raise urllib.error.URLError("connection refused")

    monkeypatch.setattr(cli, "Chat", lambda *a, **k: Down())
    rc = cli.main(
        [
            "make",
            "https://github.com/example/minirepo",
            "--out",
            str(tmp_path / "o.json"),
            "--cache",
            str(tmp_path / "c"),
        ]
    )
    assert rc == 3
    assert "connection refused" in capsys.readouterr().err


def test_cache_dir_differs_by_url(tmp_path):
    a = cli.cache_dir(str(tmp_path), "foo", "https://github.com/a/foo", None)
    b = cli.cache_dir(str(tmp_path), "foo", "https://github.com/b/foo", None)
    assert a != b and a.name.startswith("foo-head-")


def test_make_rejects_bad_id_before_clone(monkeypatch, capsys):
    called = []
    monkeypatch.setattr(cli, "clone", lambda *a: called.append(a))
    assert cli.main(["make", "https://github.com/example/x", "--id", "Bad_Id"]) == 2
    assert called == []
    assert "--id" in capsys.readouterr().err


def test_make_warns_about_builtin_id(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "clone", lambda *a: (_ for _ in ()).throw(SystemExit(9)))
    with pytest.raises(SystemExit):
        cli.main(["make", "https://github.com/kyverno/kyverno", "--cache", str(tmp_path)])
    assert "built-in" in capsys.readouterr().err


def test_api_key_from_environment(tmp_path, monkeypatch):
    repo = tmp_path / "minirepo"
    shutil.copytree(FIX / "minirepo", repo)
    monkeypatch.setattr(cli, "clone", lambda url, ref, dest: (repo, "c" * 40))
    monkeypatch.setenv("RSP_API_KEY", "from-env")
    seen = {}
    chat = tg.StageChat(tg.plan(), {"cards": [tg.card(i) for i in range(12)], "explain": tg.EXPLAIN})

    def fake_chat(*a, **k):
        seen.update(k)
        return chat

    monkeypatch.setattr(cli, "Chat", fake_chat)
    cli.main(
        ["make", "https://github.com/example/minirepo", "--out", str(tmp_path / "o.json"), "--cache", str(tmp_path)]
    )
    assert seen["api_key"] == "from-env"


def test_review_end_of_input_quits(tmp_path, monkeypatch):
    f = tmp_path / "pack.json"
    shutil.copy(FIX / "pack_min.json", f)

    def eof(*_):
        raise EOFError

    monkeypatch.setattr("builtins.input", eof)
    assert cli.main(["review", str(f)]) == 0
    out = json.loads((tmp_path / "pack.reviewed.json").read_text())
    assert len(out["cards"]) == 12
