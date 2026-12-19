"""Turn a cloned repository into a checked study pack: plan, steps, cards. Every item is checked in code."""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from rsp import prompts
from rsp.check import FORMAT, LIMITS, check_card, check_pack, check_quotes, normalise, quote_found
from rsp.layout import layout
from rsp.llm import ChatLike, ask_json
from rsp.repomap import _index, build_brief, excerpt, resolve_path

STEP_BUDGET = 12000
CARDS_BUDGET = 20000
MAX_FILES_PER_STEP = 3


class PackTooThin(Exception):
    def __init__(self, message: str, report: dict):
        super().__init__(message)
        self.report = report


def _slug(s: Any) -> str:
    return re.sub(r"[^a-z0-9_-]+", "-", str(s).lower()).strip("-")[:24] or "node"


def _clip(s: Any, n: int) -> str:
    s = normalise(str(s or ""))
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def _readable(root: Path, files: Any) -> list[str]:
    out: list[str] = []
    for f in files if isinstance(files, list) else []:
        for real in resolve_path(root, f):
            if real not in out:
                out.append(real)
    return out[:MAX_FILES_PER_STEP]


def _plan_errors(plan: Any) -> list[str]:
    if not isinstance(plan, dict):
        return ["the reply must be a JSON object"]
    errs = []
    nodes = plan.get("nodes")
    if not isinstance(nodes, list) or len(nodes) < LIMITS["nodes_min"]:
        errs.append(f"give at least {LIMITS['nodes_min']} nodes")
    steps = plan.get("steps")
    if not isinstance(steps, list) or len(steps) < LIMITS["steps_min"]:
        errs.append(f"give {LIMITS['steps_min'] + 1} or {LIMITS['steps_max']} steps")
    return errs


def _plan_file_errors(plan: dict, root: Path) -> list[str]:
    """Ask again when too few steps name files that exist; name the steps that don't."""
    steps = plan["steps"][: LIMITS["steps_max"]]
    missing = [i for i, s in enumerate(steps) if not isinstance(s, dict) or not _readable(root, s.get("files"))]
    if len(steps) - len(missing) >= LIMITS["steps_min"]:
        return []
    return [
        f"step {i + 1} names no file that exists; give real paths from the file summary (directory + file name)"
        for i in missing
    ]


def _normalise_plan(plan: dict) -> tuple[list[list], list[list], list[dict]]:
    ids: dict[str, str] = {}
    nodes: list[list] = []
    for n in plan.get("nodes") or []:
        if not isinstance(n, dict) or len(nodes) >= LIMITS["nodes_max"]:
            continue
        nid = _slug(n.get("id") or n.get("label"))
        if nid in ids.values():
            continue
        ids[str(n.get("id"))] = nid
        nodes.append(
            [nid, 0, 0, _clip(n.get("label") or nid, LIMITS["label"]), _clip(n.get("sub"), LIMITS["node_sub"])]
        )
    edges = []
    for e in plan.get("edges") or []:
        if isinstance(e, list) and len(e) >= 2 and str(e[0]) in ids and str(e[1]) in ids:
            edges.append([ids[str(e[0])], ids[str(e[1])], _clip(e[2] if len(e) > 2 else "", 24)])
    steps = []
    for s in plan.get("steps") or []:
        if not isinstance(s, dict):
            continue
        lit = [ids[str(x)] for x in s.get("nodes") or [] if str(x) in ids]
        steps.append({**s, "nodes": lit or [nodes[0][0]] if nodes else []})
    return nodes, edges, steps


def _step_errors(reply: Any, root: Path, files: list[str]) -> list[str]:
    if not isinstance(reply, dict):
        return ["the reply must be a JSON object"]
    errs = []
    text = reply.get("text")
    if not isinstance(text, str) or not text.strip():
        errs.append("text is missing")
    elif len(normalise(text)) > LIMITS["step_text"]:
        errs.append(f"text is longer than {LIMITS['step_text']} characters")
    if reply.get("file") not in files:
        errs.append(f"file must be one of {files}")
    elif not quote_found(root, reply["file"], reply.get("quote", "")):
        errs.append("quote was not found exactly in that file; copy one line exactly, without line numbers")
    return errs


def _card_errors(card: Any, root: Path) -> list[str]:
    if not isinstance(card, dict):
        return ["card must be an object"]
    errs = check_card({k: v for k, v in card.items() if k != "quote"})
    if not errs and card.get("f") not in _index(str(root)):
        errs.append(
            f"{card.get('f')} is not one of the repo's studied files (tests, vendored and generated code are skipped)"
        )
    if not errs and not quote_found(root, card.get("f", ""), card.get("quote", "")):
        errs.append(f"quote was not found exactly in {card.get('f')}")
    return errs


def _normalise_explain(explain: Any) -> Any:
    """Accept explain prompts written as objects ({question, key_points}) as well as [question, [points]]."""
    if not isinstance(explain, list):
        return explain
    out = []
    for x in explain:
        if isinstance(x, dict):
            q = next((x[k] for k in ("question", "prompt", "q") if isinstance(x.get(k), str)), None)
            pts = next(
                (x[k] for k in ("key_points", "points", "keyPoints", "answer_points") if isinstance(x.get(k), list)),
                None,
            )
            out.append([q, pts] if q and pts is not None else x)
        else:
            out.append(x)
    return out


def _explain_errors(explain: Any) -> list[str]:
    if not isinstance(explain, list) or len(explain) < LIMITS["explain"]:
        return ["give exactly 2 explain prompts as [question, [key points]]"]
    errs = []
    for i, x in enumerate(explain[: LIMITS["explain"]]):
        ok = isinstance(x, list) and len(x) == 2 and isinstance(x[0], str) and isinstance(x[1], list)
        if not ok or not LIMITS["points_min"] <= len(x[1]) <= LIMITS["points_max"]:
            errs.append(f"explain prompt {i + 1} needs a question and 3 to 6 key points")
    return errs


def _clean_card(card: dict) -> dict:
    if card["t"] == "m":
        return {"t": "m", "q": card["q"], "o": list(card["o"]), "a": card["a"], "w": card["w"], "f": card["f"]}
    return {"t": "f", "q": card["q"], "b": card["b"], "f": card["f"]}


def _ask(chat: ChatLike, msgs: list[dict], **kw: Any) -> Any:
    """ask_json, but a reply that is still not JSON after its retry gives None instead of an exception."""
    try:
        return ask_json(chat, msgs, **kw)
    except ValueError:
        return None


def make_pack(root: Path, meta: dict, chat: ChatLike, log: Callable[..., None] = print) -> tuple[dict, dict]:
    root = Path(root)
    name = meta["name"]
    report: dict[str, Any] = {"steps_kept": 0, "steps_dropped": 0, "cards_kept": 0, "cards_dropped": 0, "failures": []}
    system = {"role": "system", "content": prompts.SYSTEM}

    log("Reading the repository...")
    brief = build_brief(root).text()
    log("Planning the flow...")
    msgs = [system, {"role": "user", "content": prompts.plan_prompt(name, brief)}]
    plan = _ask(chat, msgs)
    if errs := _plan_errors(plan) or _plan_file_errors(plan, root):
        report["failures"] += [f"plan: {e}" for e in errs]
        msgs += [
            {"role": "assistant", "content": str(plan)[:4000]},
            {"role": "user", "content": prompts.plan_again(errs)},
        ]
        plan = _ask(chat, msgs)
        if errs := _plan_errors(plan):
            raise PackTooThin("the model could not plan the flow: " + "; ".join(errs), report)
    nodes, edges, planned = _normalise_plan(plan)

    steps: list[list] = []
    step_ev: list[dict] = []
    excerpts_seen: list[str] = []
    for i, s in enumerate(planned[: LIMITS["steps_max"]]):
        title = _clip(s.get("title") or f"Step {i + 1}", LIMITS["step_title"])
        files = _readable(root, s.get("files"))
        if not files:
            report["steps_dropped"] += 1
            report["failures"].append(f"step {i + 1} ({title}): no readable files among {s.get('files')}")
            continue
        symbols = [x for x in s.get("symbols") or [] if isinstance(x, str)][:4] or [None]
        chunks: list[str] = []
        for f in files:
            for sym in symbols:
                ex = excerpt(root, f, sym, window=80)
                if ex and ex not in chunks:
                    chunks.append(f"--- {f}\n{ex}")
        text = "\n\n".join(chunks)[:STEP_BUDGET]
        log(f"Step {i + 1}: {title}")
        smsgs = [system, {"role": "user", "content": prompts.step_prompt(name, title, files, text)}]
        reply = _ask(chat, smsgs)
        if reply is None:
            report["steps_dropped"] += 1
            report["failures"].append(f"step {i + 1} ({title}): the reply was not JSON")
            continue
        if errs := _step_errors(reply, root, files):
            smsgs += [
                {"role": "assistant", "content": str(reply)[:4000]},
                {"role": "user", "content": prompts.step_again(errs)},
            ]
            reply = _ask(chat, smsgs)
            if reply is None or (errs := _step_errors(reply, root, files)):
                errs = errs if reply is not None else ["the reply was not JSON"]
                report["steps_dropped"] += 1
                report["failures"].append(f"step {i + 1} ({title}): " + "; ".join(errs))
                continue
        steps.append([s["nodes"], title, normalise(reply["text"]), reply["file"]])
        step_ev.append({"file": reply["file"], "quote": normalise(reply["quote"])})
        excerpts_seen.append(text)
    report["steps_kept"] = len(steps)
    if len(steps) < LIMITS["steps_min"]:
        raise PackTooThin(f"only {len(steps)} steps passed the checks, need {LIMITS['steps_min']}", report)

    log("Writing cards...")
    notes = "\n".join(
        f"{n + 1}. {s[1]}: {s[2]} (file {s[3]}; code: {e['quote']})"
        for n, (s, e) in enumerate(zip(steps, step_ev, strict=True))
    )
    cmsgs = [
        system,
        {"role": "user", "content": prompts.cards_prompt(name, notes, "\n\n".join(excerpts_seen)[:CARDS_BUDGET])},
    ]
    reply = _ask(chat, cmsgs, max_tokens=6000)
    if reply is None:
        raise PackTooThin("the cards reply was not JSON", report)
    raw = reply.get("cards") if isinstance(reply, dict) else None
    raw = raw if isinstance(raw, list) else []
    explain = _normalise_explain(reply.get("explain") if isinstance(reply, dict) else None)
    checked = [(c, _card_errors(c, root)) for c in raw]
    good = [c for c, e in checked if not e]
    bad = [(c, e) for c, e in checked if e]
    explain_errs = _explain_errors(explain)
    if bad or explain_errs:
        cmsgs += [
            {"role": "assistant", "content": str(reply)[:6000]},
            {"role": "user", "content": prompts.cards_again(bad, explain_errs)},
        ]
        fixed = _ask(chat, cmsgs, max_tokens=4000)
        fixed_cards = fixed.get("cards") if isinstance(fixed, dict) else None
        for c in fixed_cards if isinstance(fixed_cards, list) else []:
            if not _card_errors(c, root):
                good.append(c)
        if explain_errs and isinstance(fixed, dict) and not _explain_errors(_normalise_explain(fixed.get("explain"))):
            explain, explain_errs = _normalise_explain(fixed.get("explain")), []
        report["failures"] += [
            f"card '{_clip(c.get('q') if isinstance(c, dict) else c, 60)}': {'; '.join(e)}" for c, e in bad
        ]

    cards: list[dict] = []
    card_ev: list[dict] = []
    seen: set[str] = set()
    for c in good:
        key = normalise(c["q"]).lower()
        if key in seen or len(cards) >= LIMITS["cards_max"]:
            continue
        seen.add(key)
        cards.append(_clean_card(c))
        card_ev.append({"file": c["f"], "quote": normalise(c["quote"])})
    report["cards_kept"] = len(cards)
    report["cards_dropped"] = max(0, len(raw) - len(cards))
    if explain_errs:
        report["failures"].append(f"explain as received: {str(explain)[:300]}")
        raise PackTooThin("the explain prompts failed the checks: " + "; ".join(explain_errs), report)
    if len(cards) < LIMITS["cards_min"]:
        raise PackTooThin(f"only {len(cards)} cards passed the checks, need {LIMITS['cards_min']}", report)

    pos, height = layout([n[0] for n in nodes], [(e[0], e[1]) for e in edges])
    for n in nodes:
        n[1], n[2] = pos[n[0]]
    url = meta["url"].removesuffix(".git").rstrip("/")
    info = chat.info() if hasattr(chat, "info") else {"endpoint": "", "name": "", "digest": ""}
    pack = {
        "format": FORMAT,
        "id": meta["id"],
        "name": name,
        "short": _clip(plan.get("short") or name, LIMITS["short"]),
        "url": url,
        "blob": f"{url}/blob/{meta['commit']}/",
        "commit": meta["commit"],
        "sub": _clip(plan.get("sub") or name, LIMITS["sub"]),
        "h": height,
        "nodes": nodes,
        "edges": edges,
        "steps": steps,
        "cards": cards,
        "explain": [[_clip(x[0], 200), [_clip(p, 200) for p in x[1]]] for x in explain[: LIMITS["explain"]]],
        "evidence": {"steps": step_ev, "cards": card_ev},
        "model": info,
        "generated": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    if errs := check_pack(pack) + check_quotes(pack, root):
        raise PackTooThin("the finished pack failed its own checks: " + "; ".join(errs[:5]), report)
    return pack, report
