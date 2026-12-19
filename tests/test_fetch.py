import subprocess

import pytest

from rsp.fetch import cached_ok, git_clone_args, git_env


def _flat(cmds):
    return [a for c in cmds for a in c]


def test_clone_args_safe(tmp_path):
    cmds = git_clone_args("https://github.com/example/repo", None, tmp_path / "r")
    flat = _flat(cmds)
    assert "--depth" in flat and "1" in flat
    assert "--no-recurse-submodules" in flat
    assert "protocol.file.allow=never" in flat
    assert any(a.startswith("core.hooksPath=") for a in flat)
    assert "core.symlinks=false" in flat
    assert "--template=" in flat


def test_clone_args_ref(tmp_path):
    flat = _flat(git_clone_args("https://github.com/example/repo", "abc123", tmp_path / "r"))
    assert "abc123" in flat


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc",
        "ssh://git@github.com/x",
        "--upload-pack=touch /tmp/x",
        "git@github.com:x/y",
        "https://",
        "https://a b/c",
    ],
)
def test_clone_rejects_non_https(tmp_path, url):
    with pytest.raises(ValueError):
        git_clone_args(url, None, tmp_path / "r")


def test_ref_cannot_be_an_option(tmp_path):
    with pytest.raises(ValueError):
        git_clone_args("https://github.com/example/repo", "--upload-pack=x", tmp_path / "r")


def test_clone_args_disable_lfs_filters(tmp_path):
    flat = _flat(git_clone_args("https://github.com/example/repo", None, tmp_path / "r"))
    assert "filter.lfs.process=" in flat and "filter.lfs.smudge=" in flat and "filter.lfs.required=false" in flat


def test_git_env_ignores_user_config(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_DIR", "/elsewhere")
    env = git_env(tmp_path / "empty.gitconfig")
    assert "GIT_DIR" not in env
    assert env["GIT_LFS_SKIP_SMUDGE"] == "1"
    assert env["GIT_CONFIG_NOSYSTEM"] == "1"
    assert env["GIT_CONFIG_GLOBAL"] == str(tmp_path / "empty.gitconfig")


def _git(*args, cwd):
    subprocess.run(  # noqa: S603
        ["git", *args],  # noqa: S607
        cwd=cwd,
        check=True,
        capture_output=True,
        env={
            **git_env(cwd / "x.gitconfig"),
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@t",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@t",
        },
    )


def test_cached_clone_must_match_url_and_have_a_commit(tmp_path):
    d = tmp_path / "r"
    d.mkdir()
    _git("init", "-q", cwd=d)
    _git("remote", "add", "origin", "https://github.com/a/foo", cwd=d)
    assert not cached_ok(d, "https://github.com/a/foo")  # no commit yet (failed fetch)
    (d / "f.txt").write_text("x")
    _git("add", "f.txt", cwd=d)
    _git("commit", "-qm", "x", cwd=d)
    assert cached_ok(d, "https://github.com/a/foo")
    assert not cached_ok(d, "https://github.com/b/foo")
