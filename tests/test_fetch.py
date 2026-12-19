import pytest

from rsp.fetch import git_clone_args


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
