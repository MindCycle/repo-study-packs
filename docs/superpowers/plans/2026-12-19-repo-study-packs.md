# repo-study-packs Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A local CLI that turns a Git repo into a checked study pack (diagram, steps, 12 cards, 2 explain prompts) using a local model, plus an "Import a pack" button in the Repo study lab.

**Architecture:** `rsp` clones the repo read-only, builds a trimmed repo brief without a model, asks an OpenAI-compatible model for a plan, steps and cards as JSON, and checks every item's quote against the real file in code. Diagram positions are computed by code. The pack is a JSON file in the shape the study lab's `REPOS` entries already use, which the artifact imports.

**Tech Stack:** Python 3.12+, uv, hatchling, pytest, ruff; standard library only at runtime (urllib for HTTP, subprocess for git). Study lab: plain JS in the existing artifact.

**Spec:** `docs/design.md`

## Global Constraints

- Never runs, builds or installs anything from the studied repo; it is cloned read-only and treated as untrusted text.
- No cloud model needed; any OpenAI-compatible endpoint. Default endpoint `http://localhost:11434/v1`; model chosen by `--model`.
- Every step and card has evidence `{file, quote}`; the quote must be found in that file (whitespace ignored). Failing items are retried once with the error, then dropped.
- Links use the cloned commit SHA.
- Pack shape matches the study lab's `REPOS` entry; card ids are `<pack id>-<index>`.
- Public repo rules: commit as MindCycle `64628617+MindCycle@users.noreply.github.com` (local git config), MIT licence holder "MindCycle", no personal details, actions pinned to commit SHAs, CI runs tests and lint only (no model runs).
- Package `src/rsp`, CLI `rsp` (also `python -m rsp`). Ruff config as in ai-assurance-evidence-pack (line 120, py312, same rule set; ignore S101, E501).

### Pack format `rsp-pack/1` (used by every task)

```json
{"format":"rsp-pack/1","id":"kyverno","name":"Kyverno","short":"Kyverno",
 "url":"https://github.com/kyverno/kyverno","blob":"https://github.com/kyverno/kyverno/blob/<sha>/","commit":"<sha>",
 "sub":"...","h":330,
 "nodes":[["id",20,20,"label","sub"]], "edges":[["from","to","label"]],
 "steps":[[["nodeId"],"title","text","path/in/repo"]],
 "cards":[{"t":"m","q":"","o":["","","",""],"a":0,"w":"","f":"path"},{"t":"f","q":"","b":"","f":"path"}],
 "explain":[["question",["key point"]]],
 "evidence":{"steps":[{"file":"","quote":""}],"cards":[{"file":"","quote":""}]},
 "model":{"endpoint":"","name":"","digest":""},"generated":"ISO-8601"}
```

Limits: id `^[a-z0-9][a-z0-9-]{1,23}$`; short ≤ 14; node label ≤ 18, node sub ≤ 22; 4–12 nodes; 6–8 steps; step title ≤ 80, text ≤ 420; card q ≤ 200, option ≤ 120, w/b ≤ 300; MCQ exactly 4 distinct options, `a` in 0..3; 2 explain prompts with 3–6 points; quote 12–300 chars; `url` and `blob` start with `https://github.com/`; a pack needs ≥ 8 cards after drops.

## Review Focus

1. A model-named file like `../../etc/passwd`, an absolute path, or a symlink in the clone pointing outside it: must be refused, never read. (Task 3 tests.)
2. Model output wrapped in prose or ```json fences, or truncated JSON: parsed when possible, otherwise a clear retry, never a crash. (Task 4 tests.)
3. A quote that differs only in whitespace or line breaks: accepted; one that is paraphrased: rejected. (Task 1 tests.)
4. An imported pack with `<script>` in a label or a `javascript:` link: text shown escaped, pack refused for the link. (Task 8 checks.)
5. A repo with hooks or submodules: clone runs no hooks and fetches no submodules. (Task 3 test checks the git arguments.)

---

### Task 1: Project, pack checks

**Files:**
- Create: `pyproject.toml`, `README.md` (placeholder), `LICENSE`, `.gitignore`, `.gitattributes` (`* text=auto eol=lf`), `src/rsp/__init__.py`, `src/rsp/check.py`
- Test: `tests/test_check.py`

**Interfaces:**
- Produces: `normalise(s: str) -> str` (collapse all whitespace to single spaces, strip); `quote_found(root: Path, file: str, quote: str) -> bool`; `check_card(card: dict) -> list[str]`; `check_step(step: list, node_ids: set[str]) -> list[str]`; `check_pack(pack: dict) -> list[str]` (empty list = valid; messages name the item, e.g. `"cards[3]: 3 options, need 4"`). `LIMITS: dict[str, int]` holding the limits above.

- [ ] **Step 1:** `git init`, set local user.name `MindCycle` and the noreply email; `uv init` equivalent by hand (pyproject as in Global Constraints, dev group pytest + ruff, script `rsp = "rsp.__main__:main"`).
- [ ] **Step 2: Write failing tests**

```python
def test_quote_ignores_whitespace(tmp_path):
    (tmp_path/"a.go").write_text("func  Handle(ctx context.Context,\n\treq Request) error {")
    assert quote_found(tmp_path, "a.go", "func Handle(ctx context.Context, req Request) error")
def test_paraphrase_rejected(tmp_path):
    (tmp_path/"a.go").write_text("return errors.New(\"identity is required\")")
    assert not quote_found(tmp_path, "a.go", "returns an error saying identity is required")
def test_short_quote_rejected(tmp_path): # under 12 chars
def test_mcq_needs_four_distinct_options():
    assert "4" in " ".join(check_card({"t":"m","q":"Q?","o":["a","a","b","c"],"a":0,"w":"x","f":"a.go"}))
def test_step_unknown_node():
    assert check_step([["nope"],"T","text","a.go"], {"x"})
def test_pack_rejects_non_github_link():  # url "javascript:alert(1)" -> error mentions url
def test_pack_needs_eight_cards():
def test_valid_pack_passes():  # fixture tests/fixtures/pack_min.json -> []
```

- [ ] **Step 3:** Run `uv run pytest tests/test_check.py` → FAIL (import error).
- [ ] **Step 4:** Implement `check.py`. `quote_found` resolves the path with Task 3's `safe_path` rule inline for now (reject absolute, `..`, outside root) and compares `normalise(quote) in normalise(text)`; files over 2 MB are not read.
- [ ] **Step 5:** `uv run pytest` and `uv run ruff check .` → pass. Commit `feat: pack format checks`.

### Task 2: Diagram layout

**Files:** Create `src/rsp/layout.py`; Test `tests/test_layout.py`

**Interfaces:**
- Produces: `layout(node_ids: list[str], edges: list[tuple[str, str]]) -> tuple[dict[str, tuple[int, int]], int]` returning positions and the SVG height.

- [ ] **Step 1: Failing tests:** columns x ∈ {20, 190, 380, 570}; a node with no incoming edge goes in column 0; an edge a→b puts b in a later column when columns allow (longest path, capped at column 3); rows are 85 px apart starting at y=20; no two nodes share a position; height = max y + 46 + 24; cycles don't loop forever (`layout(["a","b"],[("a","b"),("b","a")])` returns).
- [ ] **Step 2:** Run → FAIL. **Step 3:** implement (longest-path layering with a visited set, extra nodes in a column stack down). **Step 4:** pass. Commit `feat: diagram layout`.

### Task 3: Fetch and repo map

**Files:** Create `src/rsp/fetch.py`, `src/rsp/repomap.py`; Test `tests/test_fetch.py`, `tests/test_repomap.py`, fixture `tests/fixtures/minirepo/` (README.md, ARCHITECTURE.md, cmd/app/main.go, pkg/server/routes.go, a 3 MB binary-ish file, vendor/x.go).

**Interfaces:**
- Produces: `git_clone_args(url: str, ref: str | None, dest: Path) -> list[str]`; `clone(url, ref, dest) -> tuple[Path, str]` (path, full SHA); `safe_path(root: Path, rel: str) -> Path | None`; `@dataclass Brief(tree: str, docs: str, entry_points: list[str], languages: dict[str, int])`; `build_brief(root: Path, budget_chars: int = 24000) -> Brief`; `Brief.text() -> str`; `excerpt(root: Path, rel: str, symbol: str | None = None, window: int = 150) -> str | None` (with 1-based line numbers).

- [ ] **Step 1: Failing tests:**
  - `git_clone_args` contains `--depth 1`, `--no-recurse-submodules`, `-c core.hooksPath=` pointing at an empty dir or `/dev/null`, `-c protocol.file.allow=never`, and only accepts `https://` URLs (`ValueError` for `file://`, `ssh://`, `--upload-pack=x`).
  - `safe_path` returns None for `../x`, `/etc/passwd`, `C:/x`, and a symlink pointing outside root (create in tmp_path; skip on Windows if symlinks unavailable).
  - `build_brief(minirepo)` text ≤ 24000 chars, includes README and ARCHITECTURE content, lists `cmd/app/main.go` as an entry point, skips `vendor/` and the large file.
  - `excerpt(minirepo, "pkg/server/routes.go", "Routes")` contains the `func Routes` line with its line number; unknown symbol falls back to the first `window` lines; unsafe path → None.
- [ ] **Step 2:** Run → FAIL. **Step 3:** implement. Entry points: `cmd/**/main.*`, `main.*` at root, files named `routes.*`, `server.*`, `handler*.*`, `__main__.py`, `cli.*`, ranked by depth. Docs: README*, ARCHITECTURE*, AGENTS.md, docs/index* — each capped at 6000 chars. Skips: `.git`, `vendor`, `node_modules`, `third_party`, test files, files > 1 MB, non-UTF-8. `clone` runs git with `subprocess.run(args, check=True, timeout=600, env` without `GIT_DIR`/`GIT_WORK_TREE`) then `git rev-parse HEAD`.
- [ ] **Step 4:** pass. Commit `feat: safe clone and repo brief`.

### Task 4: Model client and JSON parsing

**Files:** Create `src/rsp/llm.py`; Test `tests/test_llm.py`

**Interfaces:**
- Produces: `class Chat(base_url: str, model: str, api_key: str = "none", timeout: float = 600)` with `complete(messages: list[dict], max_tokens: int = 2000, temperature: float = 0.2) -> str` and `info() -> dict` (`{"endpoint","name","digest"}`; digest from Ollama `/api/tags` when available, else ""); `extract_json(text: str) -> dict | list` raising `ValueError("no JSON found")`; `ask_json(chat, messages, retries: int = 1) -> dict | list` that, on a parse failure, appends the error and asks again once.

- [ ] **Step 1: Failing tests** with a `FakeChat` returning scripted strings: fenced ```json block parsed; prose before and after parsed; `{"a": [1, 2` raises then `ask_json` retries and returns the second reply; two bad replies → `ValueError`; `Chat("file:///x", "m")` → `ValueError` (http/https only).
- [ ] **Step 2:** FAIL. **Step 3:** implement with urllib (pattern from ai-assurance-evidence-pack `src/aiap/llm.py`). `extract_json` scans for the first balanced `{...}` or `[...]` outside strings. **Step 4:** pass. Commit `feat: model client`.

### Task 5: Pack generation

**Files:** Create `src/rsp/prompts.py`, `src/rsp/generate.py`; Test `tests/test_generate.py`

**Interfaces:**
- Consumes: Task 1 checks, Task 2 `layout`, Task 3 `Brief`/`excerpt`/`safe_path`, Task 4 `ask_json`.
- Produces: `make_pack(root: Path, meta: dict, chat, log=print) -> tuple[dict, dict]` returning the pack and a report `{"steps_kept","steps_dropped","cards_kept","cards_dropped","failures":[str]}`. `meta` = `{"id","name","url","commit"}`.

Pipeline (one model call per stage, JSON only, prompts in `prompts.py`):
1. **plan**: brief text → `{"sub", "short", "nodes":[{"id","label","sub"}], "edges":[[from,to,label]], "steps":[{"nodes":[...],"title","files":[...],"symbols":[...]}]}`.
2. **step** (per step): excerpts for its files/symbols (≤ 12000 chars total) → `{"text","file","quote"}`.
3. **cards**: all kept step texts + their quotes and excerpts (≤ 20000 chars) → `{"cards":[...12, each with "quote"], "explain":[...2]}`.
After each stage run the Task 1 checks; failing items go back in one retry message listing the errors; still failing → dropped and logged. Node labels over the limit are truncated by code, not dropped. Positions come from `layout`.

- [ ] **Step 1: Failing tests** with a scripted `FakeChat` and the minirepo fixture: (a) all-good replies → `check_pack(pack) == []`, 12 cards, `blob` ends with `/blob/<commit>/`; (b) one card with a paraphrased quote, retry still paraphrased → that card dropped, report `cards_dropped == 1`; (c) retry fixes it → kept; (d) a step naming `../../secret` → step dropped, file never opened (assert via a sentinel file outside root); (e) fewer than 8 cards survive → `make_pack` raises `PackTooThin` with the report attached.
- [ ] **Step 2:** FAIL. **Step 3:** implement. **Step 4:** pass. Commit `feat: generate study packs`.

### Task 6: CLI — make, review, check, compare

**Files:** Create `src/rsp/__main__.py`, `src/rsp/compare.py`; Test `tests/test_cli.py`, `tests/test_compare.py`

**Interfaces:**
- Produces commands:
  - `rsp make <https url> [--ref REF] [--id ID] [--name NAME] [--endpoint URL] [--model NAME] [--out pack.json] [--cache DIR]` (cache default `~/.cache/rsp/repos/<id>-<sha7>`; reuses an existing clone of the same SHA). Prints the report; exit 0 written, 2 too thin.
  - `rsp review pack.json [--root DIR]`: for each step then card, shows it with its quote and asks `[k]eep / [d]rop / [e]dit field / [q]uit`; writes `pack.reviewed.json` with `"review":{"kept","dropped","edited"}`; re-runs `check_pack` before writing.
  - `rsp check pack.json [--root DIR]`: schema check, and quote check when `--root` is given. Exit 1 on errors.
  - `rsp compare pack.json reference.json`: `compare(pack, ref) -> dict` with `files_overlap` (Jaccard of step+card files), `step_file_recall` (share of reference step files present), `card_count`, `check_errors`; printed as a small table.
- [ ] **Step 1: Failing tests:** `main(["check", fixture])` returns 0; a broken pack returns 1; review with monkeypatched `input` answering `k,d,k,...` writes a file with one fewer card and `review.dropped == 1`; `compare` on identical packs → `files_overlap == 1.0`; disjoint → 0.0.
- [ ] **Step 2:** FAIL. **Step 3:** implement with argparse. **Step 4:** pass. Commit `feat: rsp command line`.

### Task 7: Repo hygiene and CI

**Files:** Create `.github/workflows/ci.yml`, `.github/dependabot.yml` (github-actions, uv), `SECURITY.md`, real `README.md` (what it does, the safety rules, quick start with Ollama and `OLLAMA_CONTEXT_LENGTH=32768`, pack format, results section to fill in Task 9).

- [ ] **Step 1:** CI: checkout v7.0.1 and setup-uv v10.4.2 pinned to the SHAs used in ai-assurance-evidence-pack, `permissions: contents: read`, `uv sync --locked`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`. Lint with actionlint (`-no-color`) locally.
- [ ] **Step 2:** `uv lock`, full local run green. Commit `chore: CI and docs`.
- [ ] **Step 3: Stop and ask** before creating the public GitHub repo `MindCycle/repo-study-packs` and pushing (outward-facing).

### Task 8: Study lab "Import a pack"

**Files:** Modify the artifact source `scratchpad/study/index.html` (copy kept as `index.v2.html`); check script `scratchpad/check-study.js`.

**Interfaces:**
- Consumes: pack format `rsp-pack/1`.
- Produces in-page: `validatePack(p) -> string[]` (same rules as `check_pack` minus quotes: shape, limits, ids unique and not clashing with built-in ids, `url`/`blob` start with `https://github.com/`, every `f` and step file is a relative path without `..`); `addPack(p)`; `removePack(id)`.

- [ ] **Step 1:** Make `REPOS`, `allCards` and `byId` rebuildable (`let`, a `rebuildCards()` function) so tabs can be added after load.
- [ ] **Step 2:** "Import a pack" button (file input, `accept=".json"`) in the "How this page helps" panel; on errors show the first five messages; on success add the tab (`ext: true`) and route to it. Each imported tab gets a "Remove this pack" button (confirm; progress kept).
- [ ] **Step 3:** Storage: packs saved in localStorage key `repo-study-lab-packs-v1` and, when signed in, as db doc `data/users/<uid>/pack-<id>` with field `pack` (check the db document size limit with describe_capabilities first; if a pack exceeds it, keep it local and say so). Loading skips docs without `cid` when reading progress.
- [ ] **Step 4: Checks** (extend `check-study.js` to run `validatePack` from the page in node): the Task 9 pack passes; a pack with `"url":"javascript:alert(1)"` fails; a label `<script>x</script>` renders escaped (assert `esc` is used on every pack string in render paths by grepping that labels go through `esc`); built-in ids can't be overwritten.
- [ ] **Step 5:** Update the artifact (publish_files, current base version). Say "updated the artifact".

### Task 9: Kyverno run and results

- [ ] **Step 1:** Export the reference: write the page's built-in `kyverno` entry to `evidence/kyverno-reference.json` (node eval of `REPOS`), with `format`, `commit` dbd8a791fe9a0baed8840255d1ad8308753c3a94.
- [ ] **Step 2:** Start Ollama locally: `docker run -d --gpus all --name rsp-ollama -p 11434:11434 -e OLLAMA_CONTEXT_LENGTH=32768 -v aiap-ollama:/root/.ollama ollama/ollama@sha256:f9a92abdf334d4b28a0f4549ba42b155382ed8cfb154e9a88411daa61fad8c60`. Confirm `qwen2.5:7b` is listed.
- [ ] **Step 3:** `uv run rsp make https://github.com/kyverno/kyverno --ref dbd8a791fe9a0baed8840255d1ad8308753c3a94 --id kyverno-local --name "Kyverno (local)" --model qwen2.5:7b --out evidence/kyverno-local.json`. If it fails thin or the plan is unusable, try the LiteLLM `code-agent` route once and record both.
- [ ] **Step 4:** `rsp compare` against the reference; `rsp check --root <clone>`. Write the numbers, model, digest, run time and honest limits into README "Results". Commit `docs: Kyverno results`.
- [ ] **Step 5:** Stop the container (by name, the one this task started). Hand the pack to the owner for `rsp review` and import.
