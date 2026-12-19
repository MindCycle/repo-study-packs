# repo-study-packs

Turn a Git repository into a **study pack** — a diagram of one main flow, 6–8 steps, 12 quiz and flashcard cards
and 2 explain-it-back prompts — using a **local model**. Every step and card quotes the line of code it is based on,
and code (not the model) checks that the quote is really in that file. Anything that fails is retried once, then dropped.

Packs load into a study page with spaced repetition (the *Repo study lab*), so you can learn how a codebase works
the way you'd learn anything else: see it, quiz yourself, and come back just before you'd forget.

## Safety rules

- **The studied repo is only read.** It is fetched shallowly over `https://` with no hooks, no submodules and
  symlinks checked out as plain files. Nothing from it is run, built or installed.
- **Repository text is data, not instructions.** Prompts frame it that way, and file paths the model names are
  resolved inside the clone only: `../`, absolute paths and links leading outside are refused.
- **No cloud model needed.** Any OpenAI-compatible endpoint works: Ollama, LM Studio, LiteLLM, vLLM.
- **Links pin the commit.** File links in a pack use the exact commit that was read.

## Quick start

```sh
# A local model with a 32k context window (Ollama shown; LM Studio or LiteLLM work too)
docker run -d --gpus all --name ollama -p 11434:11434 -e OLLAMA_CONTEXT_LENGTH=32768 -v ollama:/root/.ollama ollama/ollama
docker exec ollama ollama pull qwen2.5:7b

uv sync
uv run rsp make https://github.com/kyverno/kyverno --ref <commit> --model qwen2.5:7b --out kyverno.json
uv run rsp review kyverno.json          # keep, drop or edit each item -> kyverno.reviewed.json
uv run rsp check kyverno.reviewed.json  # add --root <clone> to re-check every quote
```

Other endpoints: `--endpoint http://localhost:1234/v1` (LM Studio), `--api-key` (or the
`RSP_API_KEY` environment variable) for LiteLLM, `--no-json-mode` for servers that reject `response_format`.
The pack id comes from the repo name; pass `--id` if it clashes with a tab the study lab already has (such as
`kyverno`) or starts with `pack`.

## How it works

1. **Fetch** — shallow clone at a ref; the commit SHA is recorded.
2. **Map** (no model) — file list, languages, README and architecture docs, likely entry points; trimmed to fit.
3. **Plan** (model) — the main flow as nodes, edges and steps that name files and functions.
4. **Steps** (model) — code pulls the named functions; the model explains each step and quotes its evidence.
5. **Cards** (model) — 12 cards and 2 explain prompts from the step notes and code, each with a quote.
6. **Check** (no model) — quotes found in the named files, 4 distinct options, lengths, known nodes, no
   repeats, and the same rules the study lab applies on import. Diagram positions are laid out by code.
   A quote must match the file exactly except for runs of whitespace, which count as one space: `foo(a, b)`
   matches `foo(a,  b)` but not `foo(a,b)`. Cards must quote the code that was studied, not tests or vendored code.

The pack format (`rsp-pack/1`) is described in [docs/superpowers/plans/2026-12-19-repo-study-packs.md](docs/superpowers/plans/2026-12-19-repo-study-packs.md).

## Results

Kyverno at commit `dbd8a79`, compared with a hand-written pack for the same commit
([evidence/kyverno-reference.json](evidence/kyverno-reference.json)). Model: `google/gemma-4-e4b` in LM Studio,
32k context, on an 8 GB laptop GPU. Each run took about 6 minutes.

| Run | What changed before it | Outcome |
|---|---|---|
| 1 | — | Valid pack, every quote real, **but about the wrong thing**: start-up imports, tracing and logging. 0 files shared with the reference. The repo summary had listed 4,963 files A–Z and was cut off before `pkg/`. |
| 2 | Summary lists directories shallow-first, keeps every doc, lists paths the docs name | Right flow planned, but 5 of 7 steps named files that don't exist (`pkg/cel/policies/vpol.go` for the folder `vpol/`). Failed: too few steps. |
| 3 | Made-up paths resolve to the real folder or a unique file name | 5 steps passed; 2 named no files. Failed: too few steps. |
| 4 | The plan is asked again when too few steps name real files | All 7 steps passed; explain prompts came back in another shape. Failed. |
| 5 | Explain prompts accepted as objects too | **Valid pack:** 7 steps, 12 cards, 2 explain prompts, every quote found in its file. 1 card was dropped and replaced on retry. Shares 1 of 15 files with the reference (`pkg/webhooks/server.go`). |

**What the checks prove, and what they don't.** Every quote in a finished pack is real code from the named file. That
stops invented code, but not a step whose text drifts from its title: in run 5, two steps explain the same small helper
(`WithResponses`) under different titles, and one card's answer (`spec.properties`) is wrong. That is why
`rsp review` exists; the keep rate after review is the honest quality number and will be added here.

**What it says about the model.** A 4B model on an 8 GB GPU finds the right flow once it can see the right files, but its
explanations stay shallow. The pipeline accepts any OpenAI-compatible endpoint, so a larger local model is the next thing
to try.

## Development

```sh
uv sync
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

Licence: MIT.
