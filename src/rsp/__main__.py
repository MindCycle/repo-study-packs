"""rsp: make, review, check and compare study packs."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
from pathlib import Path
from urllib.parse import urlparse

from rsp.check import check_pack, check_quotes, id_problem, id_warning
from rsp.compare import compare
from rsp.fetch import clone
from rsp.generate import PackTooThin, make_pack
from rsp.llm import Chat

DEFAULT_ENDPOINT = "http://localhost:11434/v1"


def _load(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _write(path: Path, pack: dict) -> None:
    path.write_text(json.dumps(pack, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9-]+", "-", s.lower()).strip("-")[:24] or "repo"


def cache_dir(cache: str, pid: str, url: str, ref: str | None) -> Path:
    tag = hashlib.sha256(url.encode()).hexdigest()[:8]
    return Path(cache).expanduser() / f"{pid}-{_slug(ref or 'head')[:12]}-{tag}"


def cmd_make(a: argparse.Namespace) -> int:
    try:
        return _make(a)
    except subprocess.CalledProcessError as e:
        print(f"git failed: {' '.join(e.cmd[-3:])}: {(e.stderr or '').strip()[:300]}", file=sys.stderr)
    except urllib.error.HTTPError as e:
        hint = " (try --no-json-mode)" if e.code == 400 and not a.no_json_mode else ""
        print(f"The model endpoint answered HTTP {e.code}{hint}.", file=sys.stderr)
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        print(f"Couldn't reach the model endpoint {a.endpoint}: {getattr(e, 'reason', e)}", file=sys.stderr)
    except (KeyError, IndexError):
        print("The model endpoint's reply wasn't in the OpenAI chat format.", file=sys.stderr)
    return 3


def _make(a: argparse.Namespace) -> int:
    repo_name = urlparse(a.url).path.rstrip("/").removesuffix(".git").rsplit("/", 1)[-1]
    pid = a.id or _slug(repo_name)
    if problem := id_problem(pid):
        print(f"{problem}; pass --id with one that fits", file=sys.stderr)
        return 2
    if warning := id_warning(pid):
        print(f"Warning: {warning}", file=sys.stderr)
    dest = cache_dir(a.cache, pid, a.url, a.ref)
    print(f"Cloning {a.url} into {dest} (read-only, nothing is run)...")
    root, sha = clone(a.url, a.ref, dest)
    chat = Chat(a.endpoint, a.model, api_key=a.api_key, json_mode=not a.no_json_mode)
    meta = {"id": pid, "name": a.name or repo_name, "url": a.url, "commit": sha}
    started = time.monotonic()
    try:
        pack, report = make_pack(root, meta, chat)
    except PackTooThin as e:
        print(f"Not enough passed the checks: {e}", file=sys.stderr)
        for f in e.report.get("failures", [])[:20]:
            print(f"  - {f}", file=sys.stderr)
        return 2
    report["seconds"] = round(time.monotonic() - started)
    out = Path(a.out or f"{pid}.json")
    _write(out, pack)
    print(f"Wrote {out}: {report['steps_kept']} steps, {report['cards_kept']} cards "
          f"({report['steps_dropped']} steps and {report['cards_dropped']} cards dropped) in {report['seconds']}s")  # fmt: skip
    for f in report["failures"]:
        print(f"  - {f}")
    return 0


def _show(kind: str, i: int, item, ev: dict) -> None:
    print(f"\n=== {kind} {i + 1} ===")
    if kind == "Step":
        print(f"{item[1]}\n{item[2]}\nfile: {item[3]}")
    elif item["t"] == "m":
        print(item["q"])
        for n, o in enumerate(item["o"]):
            print(f"  {'*' if n == item['a'] else ' '} {o}")
        print(f"why: {item['w']}\nfile: {item['f']}")
    else:
        print(f"{item['q']}\nanswer: {item['b']}\nfile: {item['f']}")
    print(f"code: {ev.get('quote', '')}")


def cmd_review(a: argparse.Namespace) -> int:
    path = Path(a.pack)
    pack = _load(a.pack)
    counts = {"kept": 0, "dropped": 0, "edited": 0}
    fields = {"Step": {"title": 1, "text": 2}, "Card": {"q": "q", "w": "w", "b": "b"}}
    quit_ = False
    for kind, key in (("Step", "steps"), ("Card", "cards")):
        items, evs = pack[key], pack["evidence"][key]
        keep_items, keep_evs = [], []
        for i, (item, ev) in enumerate(zip(items, evs, strict=True)):
            if quit_:
                keep_items.append(item)
                keep_evs.append(ev)
                continue
            _show(kind, i, item, ev)
            while True:
                try:
                    ans = input("[k]eep / [d]rop / [e]dit / [q]uit: ").strip().lower()[:1]
                    if ans == "e":
                        field = input(f"field ({', '.join(fields[kind])}): ").strip()
                        if field in fields[kind] and (kind == "Step" or field in item):
                            item[fields[kind][field]] = input("new text: ").strip()
                            counts["edited"] += 1
                        continue
                except EOFError:  # end of input (Ctrl-D / Ctrl-Z) means quit, keeping the rest
                    ans = "q"
                if ans in ("k", "d", "q"):
                    break
            if ans == "d":
                counts["dropped"] += 1
                continue
            if ans == "q":
                quit_ = True
            else:
                counts["kept"] += 1
            keep_items.append(item)
            keep_evs.append(ev)
        pack[key], pack["evidence"][key] = keep_items, keep_evs
    pack["review"] = counts
    out = path.with_name(path.stem + ".reviewed.json")
    _write(out, pack)
    errs = check_pack(pack)
    print(f"\nWrote {out}: kept {counts['kept']}, dropped {counts['dropped']}, edited {counts['edited']}")
    if errs:
        print("The reviewed pack no longer passes the checks, so the study lab will refuse it:", file=sys.stderr)
        for e in errs[:10]:
            print(f"  - {e}", file=sys.stderr)
        return 1
    return 0


def cmd_check(a: argparse.Namespace) -> int:
    pack = _load(a.pack)
    errs = check_pack(pack)
    if a.root and not errs:
        errs = check_quotes(pack, Path(a.root))
    for e in errs:
        print(e)
    print("OK" if not errs else f"{len(errs)} problems")
    return 1 if errs else 0


def cmd_compare(a: argparse.Namespace) -> int:
    r = compare(_load(a.pack), _load(a.reference))
    for k, v in r.items():
        print(f"{k:18} {', '.join(v) if isinstance(v, list) else v}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="rsp", description="Turn a Git repository into a checked study pack.")
    sub = p.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("make", help="clone a repo and generate a pack with a local model")
    m.add_argument("url")
    m.add_argument("--ref")
    m.add_argument("--id")
    m.add_argument("--name")
    m.add_argument("--endpoint", default=DEFAULT_ENDPOINT)
    m.add_argument("--model", default="qwen2.5:7b")
    m.add_argument("--api-key", default=os.environ.get("RSP_API_KEY", "none"), help="or set RSP_API_KEY")
    m.add_argument("--no-json-mode", action="store_true")
    m.add_argument("--out")
    m.add_argument("--cache", default="~/.cache/rsp/repos")
    m.set_defaults(fn=cmd_make)
    r = sub.add_parser("review", help="keep, drop or edit each item")
    r.add_argument("pack")
    r.set_defaults(fn=cmd_review)
    c = sub.add_parser("check", help="check a pack (and its quotes, with --root)")
    c.add_argument("pack")
    c.add_argument("--root")
    c.set_defaults(fn=cmd_check)
    k = sub.add_parser("compare", help="compare a pack with a reference pack")
    k.add_argument("pack")
    k.add_argument("reference")
    k.set_defaults(fn=cmd_compare)
    a = p.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
