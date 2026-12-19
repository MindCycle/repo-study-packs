"""Clone a repository read-only: https only, shallow, no hooks, no submodules, no symlinks, nothing run."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlparse

REF_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,199}$")


def _check_url(url: str) -> None:
    p = urlparse(url)
    if p.scheme != "https" or not p.hostname or any(c.isspace() for c in url) or url.startswith("-"):
        raise ValueError(f"only https:// repository URLs are allowed: {url!r}")


def git_clone_args(url: str, ref: str | None, dest: Path) -> list[list[str]]:
    """The git commands that make a shallow, inert checkout of url at ref (or the default branch)."""
    _check_url(url)
    if ref is not None and not REF_RE.match(ref):
        raise ValueError(f"not a branch, tag or commit: {ref!r}")
    dest = Path(dest)
    no_hooks = dest.with_name(dest.name + ".nohooks")
    safe = [
        "-c", f"core.hooksPath={no_hooks}",
        "-c", "protocol.file.allow=never",
        "-c", "core.symlinks=false",
        "-c", "submodule.recurse=false",
        "-c", "filter.lfs.process=",
        "-c", "filter.lfs.smudge=",
        "-c", "filter.lfs.required=false",
    ]  # fmt: skip
    g = ["git", *safe, "-C", str(dest)]
    return [
        ["git", *safe, "init", "--quiet", "--template=", str(dest)],
        [*g, "remote", "add", "origin", url],
        [*g, "fetch", "--quiet", "--depth", "1", "--no-tags", "--no-recurse-submodules", "origin", ref or "HEAD"],
        [*g, "checkout", "--quiet", "--detach", "FETCH_HEAD"],
    ]


def git_env(empty_config: Path) -> dict[str, str]:
    """Environment for git: no inherited GIT_* settings, no system or user config (so no filters, LFS or
    fsmonitor the user configured can run), no prompts."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(
        GIT_TERMINAL_PROMPT="0",
        GIT_LFS_SKIP_SMUDGE="1",
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=str(empty_config),
    )
    return env


def _run(cmd: list[str], env: dict[str, str], timeout: int = 900) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=timeout, env=env)  # noqa: S603


def cached_ok(dest: Path, url: str) -> bool:
    """True when dest is a finished checkout of url (right remote, has a commit)."""
    env = git_env(Path(dest).with_name(Path(dest).name + ".gitconfig"))
    try:
        origin = _run(["git", "-C", str(dest), "remote", "get-url", "origin"], env, 60).stdout.strip()
        _run(["git", "-C", str(dest), "rev-parse", "--verify", "HEAD"], env, 60)
    except (subprocess.CalledProcessError, OSError):
        return False
    return origin == url


def clone(url: str, ref: str | None, dest: Path) -> tuple[Path, str]:
    """Clone into dest, reusing it only if it is a finished checkout of the same URL; return (path, full SHA)."""
    dest = Path(dest)
    empty = dest.with_name(dest.name + ".gitconfig")
    dest.parent.mkdir(parents=True, exist_ok=True)
    empty.touch()
    env = git_env(empty)
    if dest.exists() and not cached_ok(dest, url):
        shutil.rmtree(dest)
    if not dest.exists():
        dest.with_name(dest.name + ".nohooks").mkdir(exist_ok=True)
        for cmd in git_clone_args(url, ref, dest):
            _run(cmd, env)
    sha = _run(["git", "-C", str(dest), "rev-parse", "HEAD"], env, 60).stdout.strip()
    return dest, sha
