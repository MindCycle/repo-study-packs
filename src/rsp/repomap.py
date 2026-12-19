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
    named: list[str] = field(default_factory=list)

    def text(self) -> str:
        langs = ", ".join(f"{ext} {n}" for ext, n in sorted(self.languages.items(), key=lambda x: -x[1])[:8])
        parts = [
            f"Languages (files): {langs}",
            "Likely entry points:\n" + "\n".join(self.entry_points[:25]),
            "Paths named in the docs:\n" + "\n".join(self.named[:40]),
            "Docs:\n" + self.docs,
            "Files: (directory, file count, some file names)\n" + self.tree,
        ]
        return "\n\n".join(parts)[: self.budget]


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


PATH_RE = re.compile(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+/?")
NAMES_PER_DIR = 6


def _named_paths(root: Path, texts: list[str], files: set[str], dirs: set[str]) -> list[str]:
    out: list[str] = []
    for text in texts:
        for m in PATH_RE.finditer(text):
            path = m.group(0).strip("./").rstrip("/")
            if path.startswith(("http", "github.com", "www.")) or path in out:
                continue
            if path in files or path in dirs:
                out.append(path + ("/" if path in dirs else ""))
    return out


def _tree(files: list[str], prefer: set[str]) -> str:
    by_dir: dict[str, list[str]] = {}
    for f in files:
        d, _, name = f.rpartition("/")
        by_dir.setdefault(d, []).append(name)
    lines = []
    for d in sorted(by_dir, key=lambda d: (d.count("/") + (1 if d else 0), d)):
        names = sorted(by_dir[d], key=lambda n: (f"{d}/{n}".lstrip("/") not in prefer, n))
        shown = ", ".join(names[:NAMES_PER_DIR]) + (", ..." if len(names) > NAMES_PER_DIR else "")
        lines.append(f"{d or '.'}/ ({len(names)} files): {shown}")
    return "\n".join(lines)


def build_brief(root: Path, budget_chars: int = 24000) -> Brief:
    files = _files(root)
    file_set = set(files)
    dirs = {f.rsplit("/", i)[0] for f in files for i in range(1, f.count("/") + 1)}
    langs = Counter(Path(f).suffix for f in files if Path(f).suffix in CODE_EXT)
    docs_files = [f for f in files if "/" not in f and f.upper().startswith(DOC_NAMES)]
    docs_files.sort(key=lambda f: next((i for i, n in enumerate(DOC_NAMES) if f.upper().startswith(n)), 99))
    docs_files += [f for f in files if f.startswith("docs/") and Path(f).stem.lower() in ("index", "readme")]
    texts = [t for f in docs_files if (t := _read(root, f)) is not None]
    per_doc = min(DOC_CAP, budget_chars // 4)
    room = budget_chars // 2
    docs = []
    for f, text in zip(docs_files, texts, strict=False):
        if room < 200:
            break
        chunk = f"--- {f}\n{text[:per_doc]}"[:room]
        docs.append(chunk)
        room -= len(chunk)
    main_re = re.compile(r"^cmd/[^/]+/main\.[A-Za-z]+$")
    entries = [
        f
        for f in files
        if Path(f).suffix in CODE_EXT
        and (main_re.match(f) or (not f.startswith("cmd/") and ENTRY_NAMES.match(Path(f).name)))
    ]
    entries.sort(key=lambda f: (f.count("/"), f))
    named = _named_paths(root, texts, file_set, dirs)
    prefer = set(entries) | {n for n in named if not n.endswith("/")}
    return Brief(
        tree=_tree(files, prefer),
        docs="\n\n".join(docs),
        entry_points=entries,
        languages=dict(langs),
        budget=budget_chars,
        named=named,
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
