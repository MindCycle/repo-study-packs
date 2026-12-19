"""Clone a repository read-only: https only, shallow, no hooks, no submodules, no symlinks, nothing run."""

from __future__ import annotations

import os
import re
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
    ]  # fmt: skip
    g = ["git", *safe, "-C", str(dest)]
    return [
        ["git", *safe, "init", "--quiet", "--template=", str(dest)],
        [*g, "remote", "add", "origin", url],
        [*g, "fetch", "--quiet", "--depth", "1", "--no-tags", "--no-recurse-submodules", "origin", ref or "HEAD"],
        [*g, "checkout", "--quiet", "--detach", "FETCH_HEAD"],
    ]


def _git_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


def clone(url: str, ref: str | None, dest: Path) -> tuple[Path, str]:
    """Clone into dest (reused if it already holds a checkout) and return (path, full commit SHA)."""
    dest = Path(dest)
    env = _git_env()
    if not (dest / ".git").exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.with_name(dest.name + ".nohooks").mkdir(exist_ok=True)
        for cmd in git_clone_args(url, ref, dest):
            subprocess.run(cmd, check=True, timeout=900, env=env)  # noqa: S603
    sha = subprocess.run(  # noqa: S603
        ["git", "-C", str(dest), "rev-parse", "HEAD"],  # noqa: S607
        check=True, capture_output=True, text=True, timeout=60, env=env,
    ).stdout.strip()  # fmt: skip
    return dest, sha
