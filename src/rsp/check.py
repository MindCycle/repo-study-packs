"""Checks for the rsp-pack/1 format. Every function returns plain error strings; an empty list means valid."""

from __future__ import annotations

import re
from pathlib import Path, PurePosixPath

FORMAT = "rsp-pack/1"
GITHUB = "https://github.com/"
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,23}$")
MAX_READ_BYTES = 2_000_000

LIMITS: dict[str, int] = {
    "short": 14,
    "label": 18,
    "node_sub": 22,
    "nodes_min": 4,
    "nodes_max": 12,
    "steps_min": 6,
    "steps_max": 8,
    "step_title": 80,
    "step_text": 420,
    "q": 200,
    "option": 120,
    "answer": 300,
    "cards_min": 8,
    "cards_max": 12,
    "explain": 2,
    "points_min": 3,
    "points_max": 6,
    "quote_min": 12,
    "quote_max": 300,
    "sub": 300,
}


def normalise(s: str) -> str:
    return " ".join(s.split())


def is_relative_path(rel: str) -> bool:
    if not isinstance(rel, str) or not rel or "\\" in rel or ":" in rel:
        return False
    if any(ord(c) < 32 or ord(c) == 127 for c in rel):
        return False
    p = PurePosixPath(rel)
    return not p.is_absolute() and ".." not in p.parts


def safe_path(root: Path, rel: str) -> Path | None:
    """Resolve rel inside root. None for absolute paths, '..', drive letters, or symlinks leading outside."""
    if not is_relative_path(rel):
        return None
    try:
        base = Path(root).resolve()
        target = (base / rel).resolve()
    except (OSError, ValueError):
        return None
    if target != base and base not in target.parents:
        return None
    return target


def quote_found(root: Path, file: str, quote: str) -> bool:
    if not isinstance(quote, str):
        return False
    q = normalise(quote)
    if not LIMITS["quote_min"] <= len(q) <= LIMITS["quote_max"]:
        return False
    path = safe_path(root, file)
    if path is None or not path.is_file() or path.stat().st_size > MAX_READ_BYTES:
        return False
    text = path.read_text(encoding="utf-8", errors="replace")
    return q in normalise(text)


def _text(value, name: str, limit: int, where: str) -> list[str]:
    if not isinstance(value, str) or not value.strip():
        return [f"{where}: {name} is missing"]
    if len(value) > limit:
        return [f"{where}: {name} is {len(value)} characters, limit {limit}"]
    return []


def check_card(card: dict, where: str = "card") -> list[str]:
    if not isinstance(card, dict):
        return [f"{where}: not an object"]
    errs = _text(card.get("q"), "q", LIMITS["q"], where)
    if not is_relative_path(card.get("f", "")):
        errs.append(f"{where}: f must be a relative path inside the repo")
    t = card.get("t")
    if t == "m":
        o = card.get("o")
        if not isinstance(o, list) or len(o) != 4 or len({normalise(str(x)).lower() for x in o}) != 4:
            errs.append(f"{where}: needs exactly 4 distinct options")
        else:
            for i, x in enumerate(o):
                errs += _text(x, f"option {i}", LIMITS["option"], where)
        a = card.get("a")
        if not isinstance(a, int) or isinstance(a, bool) or not 0 <= a <= 3:
            errs.append(f"{where}: a must be 0 to 3")
        errs += _text(card.get("w"), "w", LIMITS["answer"], where)
    elif t == "f":
        errs += _text(card.get("b"), "b", LIMITS["answer"], where)
    else:
        errs.append(f"{where}: t must be 'm' or 'f'")
    return errs


def check_step(step: list, node_ids: set[str], where: str = "step") -> list[str]:
    if not isinstance(step, list) or len(step) != 4:
        return [f"{where}: must be [nodes, title, text, file]"]
    ids, title, text, file = step
    errs: list[str] = []
    if not isinstance(ids, list) or not ids:
        errs.append(f"{where}: needs at least one node")
    else:
        errs += [f"{where}: unknown node {i!r}" for i in ids if i not in node_ids]
    errs += _text(title, "title", LIMITS["step_title"], where)
    errs += _text(text, "text", LIMITS["step_text"], where)
    if not is_relative_path(file):
        errs.append(f"{where}: file must be a relative path inside the repo")
    return errs


def _count(items, name: str, lo: int, hi: int) -> list[str]:
    if not isinstance(items, list):
        return [f"{name}: must be a list"]
    if not lo <= len(items) <= hi:
        return [f"{name}: {len(items)} given, need {lo} to {hi}"]
    return []


def check_pack(pack: dict) -> list[str]:
    if not isinstance(pack, dict):
        return ["pack: not an object"]
    errs: list[str] = []
    if pack.get("format") != FORMAT:
        errs.append(f"format: must be {FORMAT}")
    if not isinstance(pack.get("id"), str) or not ID_RE.match(pack["id"]):
        errs.append("id: lowercase letters, digits and dashes, 2 to 24 characters")
    errs += _text(pack.get("name"), "name", 60, "pack")
    errs += _text(pack.get("short"), "short", LIMITS["short"], "pack")
    errs += _text(pack.get("sub"), "sub", LIMITS["sub"], "pack")
    for key in ("url", "blob"):
        v = pack.get(key)
        if not isinstance(v, str) or not v.startswith(GITHUB) or any(c in v for c in "\"'<> "):
            errs.append(f"{key}: must start with {GITHUB}")
    if isinstance(pack.get("blob"), str) and not pack["blob"].endswith("/"):
        errs.append("blob: must end with /")

    nodes = pack.get("nodes")
    errs += _count(nodes, "nodes", LIMITS["nodes_min"], LIMITS["nodes_max"])
    node_ids: set[str] = set()
    for i, n in enumerate(nodes if isinstance(nodes, list) else []):
        where = f"nodes[{i}]"
        if not isinstance(n, list) or len(n) != 5:
            errs.append(f"{where}: must be [id, x, y, label, sub]")
            continue
        if not isinstance(n[0], str) or not n[0] or n[0] in node_ids:
            errs.append(f"{where}: id missing or repeated")
        node_ids.add(n[0])
        if not all(isinstance(v, int) and not isinstance(v, bool) for v in n[1:3]):
            errs.append(f"{where}: x and y must be integers")
        errs += _text(n[3], "label", LIMITS["label"], where)
        if not isinstance(n[4], str) or len(n[4]) > LIMITS["node_sub"]:
            errs.append(f"{where}: sub must be text up to {LIMITS['node_sub']} characters")

    for i, e in enumerate(pack.get("edges") or []):
        if not isinstance(e, list) or len(e) != 3 or e[0] not in node_ids or e[1] not in node_ids:
            errs.append(f"edges[{i}]: must be [from, to, label] with known nodes")

    steps = pack.get("steps")
    errs += _count(steps, "steps", LIMITS["steps_min"], LIMITS["steps_max"])
    for i, s in enumerate(steps if isinstance(steps, list) else []):
        errs += check_step(s, node_ids, f"steps[{i}]")

    cards = pack.get("cards")
    errs += _count(cards, "cards", LIMITS["cards_min"], LIMITS["cards_max"])
    seen: set[str] = set()
    for i, c in enumerate(cards if isinstance(cards, list) else []):
        errs += check_card(c, f"cards[{i}]")
        q = normalise(str(c.get("q", ""))).lower() if isinstance(c, dict) else ""
        if q in seen:
            errs.append(f"cards[{i}]: repeats an earlier question")
        seen.add(q)

    explain = pack.get("explain")
    errs += _count(explain, "explain", LIMITS["explain"], LIMITS["explain"])
    for i, x in enumerate(explain if isinstance(explain, list) else []):
        if not isinstance(x, list) or len(x) != 2 or not isinstance(x[0], str) or not isinstance(x[1], list):
            errs.append(f"explain[{i}]: must be [question, [points]]")
            continue
        if not LIMITS["points_min"] <= len(x[1]) <= LIMITS["points_max"]:
            errs.append(f"explain[{i}]: needs {LIMITS['points_min']} to {LIMITS['points_max']} points")

    ev = pack.get("evidence")
    if not isinstance(ev, dict):
        errs.append("evidence: missing")
    else:
        for key, items in (("steps", steps), ("cards", cards)):
            got = ev.get(key)
            if not isinstance(got, list) or not isinstance(items, list) or len(got) != len(items):
                errs.append(f"evidence.{key}: needs one {{file, quote}} per item")
    return errs


def check_quotes(pack: dict, root: Path) -> list[str]:
    """Check every evidence quote against the cloned repo."""
    errs: list[str] = []
    ev = pack.get("evidence") or {}
    for key in ("steps", "cards"):
        for i, e in enumerate(ev.get(key) or []):
            if not isinstance(e, dict) or not quote_found(root, e.get("file", ""), e.get("quote", "")):
                errs.append(f"evidence.{key}[{i}]: quote not found in {e.get('file') if isinstance(e, dict) else '?'}")
    return errs
