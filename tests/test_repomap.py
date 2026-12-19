import os
import shutil
from pathlib import Path

import pytest

from rsp.repomap import build_brief, excerpt, resolve_path, safe_path

MINI = Path(__file__).parent / "fixtures" / "minirepo"


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "minirepo"
    shutil.copytree(MINI, root)
    (root / "big.bin").write_bytes(b"x" * 3_000_000)
    return root


def test_brief_fits_budget_and_has_docs(repo):
    text = build_brief(repo).text()
    assert len(text) <= 24000
    assert "A tiny server used to test rsp" in text
    assert "Routes registers handlers" in text


def test_brief_entry_points_and_skips(repo):
    b = build_brief(repo)
    assert "cmd/app/main.go" in b.entry_points
    assert "vendor/" not in b.tree
    assert "big.bin" not in b.tree
    assert "routes_test.go" not in b.tree
    assert b.languages.get(".go", 0) >= 2


def test_brief_small_budget(repo):
    assert len(build_brief(repo, budget_chars=2000).text()) <= 2000


def test_excerpt_finds_symbol_with_line_numbers(repo):
    text = excerpt(repo, "pkg/server/routes.go", "Routes")
    assert "func Routes(mux *Mux) {" in text
    line = next(ln for ln in text.splitlines() if "func Routes" in ln)
    assert line.split("|")[0].strip().isdigit()


def test_excerpt_unknown_symbol_falls_back_to_top(repo):
    text = excerpt(repo, "pkg/server/routes.go", "Nope", window=20)
    assert "package server" in text
    assert len(text.splitlines()) == 20


def test_excerpt_unsafe_path(repo):
    assert excerpt(repo, "../outside.go") is None


def test_symlink_outside_refused(repo, tmp_path):
    outside = tmp_path / "secret.txt"
    outside.write_text("secret")
    link = repo / "link.txt"
    try:
        os.symlink(outside, link)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks not available")
    assert safe_path(repo, "link.txt") is None
    assert "link.txt" not in build_brief(repo).tree


@pytest.fixture
def bigrepo(tmp_path):
    root = tmp_path / "big"
    for i in range(3000):
        d = root / "aaa" / f"m{i // 50:03d}"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"f{i}.go").write_text("package x\n")
    (root / "cmd" / "internal").mkdir(parents=True)
    (root / "cmd" / "internal" / "helper.go").write_text("package internal\n")
    (root / "cmd" / "tool").mkdir(parents=True)
    (root / "cmd" / "tool" / "main.go").write_text("package main\n")
    (root / "pkg" / "webhooks").mkdir(parents=True)
    (root / "pkg" / "webhooks" / "server.go").write_text("package webhooks\n")
    (root / "README.md").write_text("# Big\n" + "intro words " * 700)
    (root / "ARCHITECTURE.md").write_text(
        "# Architecture\nRequests are served by `pkg/webhooks/server.go`.\n" + "detail " * 1500
    )
    return root


def test_big_repo_brief_reaches_docs_named_paths(bigrepo):
    text = build_brief(bigrepo).text()
    assert len(text) <= 24000
    assert "Requests are served by" in text  # second doc kept even after a long README
    named = text[text.index("Paths named in the docs:") :]
    assert "pkg/webhooks/server.go" in named


def test_big_repo_tree_summarises_directories(bigrepo):
    text = build_brief(bigrepo).text()
    tree = text[text.index("Files:") :]
    assert "pkg/webhooks/" in tree
    assert "aaa/m000/ (50 files)" in tree  # summarised, not listed file by file


def test_entry_points_are_mains_not_every_cmd_file(bigrepo):
    b = build_brief(bigrepo)
    assert "cmd/tool/main.go" in b.entry_points
    assert "cmd/internal/helper.go" not in b.entry_points


def test_resolve_exact_file(repo):
    assert resolve_path(repo, "pkg/server/routes.go") == ["pkg/server/routes.go"]


def test_resolve_directory(repo):
    assert resolve_path(repo, "pkg/server") == ["pkg/server/routes.go"]
    assert resolve_path(repo, "pkg/server/") == ["pkg/server/routes.go"]


def test_resolve_made_up_file_named_after_directory(repo):
    assert resolve_path(repo, "pkg/server.go") == ["pkg/server/routes.go"]


def test_resolve_unique_basename(repo):
    assert resolve_path(repo, "server/routes.go") == ["pkg/server/routes.go"]
    assert resolve_path(repo, "routes.go") == ["pkg/server/routes.go"]


def test_resolve_refuses_outside_and_unknown(repo, tmp_path):
    (tmp_path / "secret.go").write_text("package secret\n")
    assert resolve_path(repo, "../secret.go") == []
    assert resolve_path(repo, "nothing/here.go") == []
