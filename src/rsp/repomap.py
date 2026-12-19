"""Build a trimmed, model-free summary of a repository, and pull excerpts from its files."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from rsp.check import safe_path

__all__ = ["Brief", "build_brief", "excerpt", "safe_path"]

SKIP_DIRS = {".git", "vendor", "node_modules", "third_party", "testdata", "dist", "build", ".github", "__pycache__"}
MAX_FILE = 1_000_000
DOC_CAP = 6000
DOC_NAMES = ("README", "ARCHITECTURE", "AGENTS", "CONTRIBUTING")
ENTRY_NAMES = re.compile(r"^(main|__main__|cli|server|routes?|handlers?|app)\.[A-Za-z]+$")
TEST_FILE = re.compile(r"(_test\.|\.test\.|\.spec\.|^test_)")
CODE_EXT = {".go", ".py", ".rs", ".ts", ".js", ".java", ".cs", ".c", ".cc", ".cpp", ".h", ".rb", ".kt", ".swift"}


@dataclass
class Brief:
    tree: str
    docs: str
    entry_points: list[str] = field(default_factory=list)
    languages: dict[str, int] = field(default_factory=dict)
    budget: int = 24000

    def text(self) -> str:
        langs = ", ".join(f"{ext} {n}" for ext, n in sorted(self.languages.items(), key=lambda x: -x[1])[:8])
        head = f"Languages (files): {langs}\nLikely entry points:\n" + "\n".join(self.entry_points[:25])
        parts = [head, "Docs:\n" + self.docs, "Files:\n" + self.tree]
        out = "\n\n".join(parts)
        return out[: self.budget]


def _files(root: Path) -> list[str]:
    base = root.resolve()
    found: list[str] = []
    for p in sorted(base.rglob("*")):
        rel = p.relative_to(base)
        if any(part in SKIP_DIRS or part.startswith(".") for part in rel.parts[:-1]):
            continue
        if p.is_symlink() or not p.is_file():
            continue
        if safe_path(base, rel.as_posix()) is None or p.stat().st_size > MAX_FILE:
            continue
        if TEST_FILE.search(p.name):
            continue
        found.append(rel.as_posix())
    return found


def _read(root: Path, rel: str) -> str | None:
    p = safe_path(root, rel)
    if p is None or not p.is_file() or p.stat().st_size > MAX_FILE:
        return None
    try:
        return p.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return None


def build_brief(root: Path, budget_chars: int = 24000) -> Brief:
    files = _files(root)
    langs = Counter(Path(f).suffix for f in files if Path(f).suffix in CODE_EXT)
    docs_files = [f for f in files if "/" not in f and f.upper().startswith(DOC_NAMES)]
    docs_files += [f for f in files if f.startswith("docs/") and Path(f).stem.lower() in ("index", "readme")]
    docs = []
    used = 0
    for f in docs_files:
        text = _read(root, f)
        if text is None:
            continue
        chunk = f"--- {f}\n{text[:DOC_CAP]}"
        if used + len(chunk) > budget_chars // 2:
            break
        docs.append(chunk)
        used += len(chunk)
    entries = [
        f for f in files if Path(f).suffix in CODE_EXT and (ENTRY_NAMES.match(Path(f).name) or f.startswith("cmd/"))
    ]
    entries.sort(key=lambda f: (f.count("/"), f))
    return Brief(
        tree="\n".join(files), docs="\n\n".join(docs), entry_points=entries, languages=dict(langs), budget=budget_chars
    )


def _def_pattern(symbol: str) -> re.Pattern[str]:
    s = re.escape(symbol)
    return re.compile(rf"\b(func|def|class|type|function|fn|interface|struct|const|var)\s+(\([^)]*\)\s*)?{s}\b")


def excerpt(root: Path, rel: str, symbol: str | None = None, window: int = 150) -> str | None:
    text = _read(root, rel)
    if text is None:
        return None
    lines = text.splitlines()
    start = 0
    if symbol:
        pat = _def_pattern(symbol)
        hit = next((i for i, ln in enumerate(lines) if pat.search(ln)), None)
        if hit is not None:
            start = max(0, hit - 5)
    chosen = lines[start : start + window]
    return "\n".join(f"{start + i + 1:5d}| {ln}" for i, ln in enumerate(chosen))
