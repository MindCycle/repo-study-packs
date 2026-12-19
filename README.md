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

Other endpoints: `--endpoint http://localhost:1234/v1` (LM Studio), `--api-key` for LiteLLM,
`--no-json-mode` for servers that reject `response_format`.

## How it works

1. **Fetch** — shallow clone at a ref; the commit SHA is recorded.
2. **Map** (no model) — file list, languages, README and architecture docs, likely entry points; trimmed to fit.
3. **Plan** (model) — the main flow as nodes, edges and steps that name files and functions.
4. **Steps** (model) — code pulls the named functions; the model explains each step and quotes its evidence.
5. **Cards** (model) — 12 cards and 2 explain prompts from the step notes and code, each with a quote.
6. **Check** (no model) — quotes found in the named files (whitespace ignored), 4 distinct options, lengths,
   known nodes, no repeats. Diagram positions are laid out by code.

The pack format (`rsp-pack/1`) is described in [docs/superpowers/plans/2026-12-19-repo-study-packs.md](docs/superpowers/plans/2026-12-19-repo-study-packs.md).

## Results

To be filled in from the Kyverno comparison run.

## Development

```sh
uv sync
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

Licence: MIT.
