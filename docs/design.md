# repo-study-packs — short design

Date: 2026-12-19. Status: draft, awaiting approval.

## Why
The owner learns how software works by studying repos with diagrams, quizzes and spaced repetition.
The Repo study lab artifact does this, but each pack was written by Claude reading the code. This
tool makes the same kind of pack on the owner's own machines with a local model, so any repo can be
studied without a cloud model, and it doubles as a public portfolio project.

## Goals
- `rsp make <git url> [--ref]` turns a repo into a study pack: one main flow as a diagram with
  6–8 steps, 12 cards (multiple choice and flashcards), 2 explain-back prompts.
- Every step and card points at a file and quotes the line it is based on. Code checks the quote is
  really in that file; items that fail are retried once with the error, then dropped.
- `rsp review pack.json`: keep, fix or drop each item in the terminal before using it.
- The Repo study lab gets an "Import a pack" button; imported packs become tabs with the same
  quizzes, spaced repetition and saving as the built-in ones.
- Measured: a Kyverno pack made locally is compared with the hand-written Kyverno tab
  (check pass rate, files in common, review keep rate) and the numbers go in the README.

## Non-goals
- Never runs, builds or installs anything from the studied repo. It is cloned read-only and treated as
  untrusted text.
- No cloud model needed. Any OpenAI-compatible endpoint works (Ollama, LM Studio, LiteLLM).
- One flow per pack in v1; no hub integration yet (the pack file keeps that open).

## How it works
1. **Fetch:** shallow clone at a ref; record the commit SHA. Links in the pack use that SHA.
2. **Map (no model):** file tree, languages, README and architecture/AGENTS docs, likely entry points
   (cmd/, main files, route tables). Trimmed into a repo brief that fits a 32k context.
3. **Plan (model):** pick the main flow and 6–8 steps, each naming files and symbols. JSON out.
4. **Read (no model, then model):** for each step, code pulls the named functions or ~150-line windows;
   the model writes the step text and quotes its evidence.
5. **Cards (model):** 12 cards and 2 explain prompts from the step notes and excerpts, each with a quote.
6. **Check (no model):** file exists, quote found (whitespace ignored), 4 distinct options, lengths,
   node ids consistent, no duplicate questions. Diagram positions are laid out by code, not the model.
7. **Write:** `pack.json` in the same shape the study lab uses, plus each item's evidence.

## Study lab changes
- "Import a pack" (file picker). The page checks the pack's shape, accepts links only to
  https://github.com/, escapes all text, and saves the pack in the owner's private storage so it
  appears on every device. Card ids stay stable as `<pack id>-<index>`.
- A pack can be removed again; its progress is kept unless removed too.

## Approaches considered
- **A. Local script + import into the study lab (chosen by the owner):** small, testable on its own,
  public portfolio piece; the hub can import the same files later.
- B. A Study section in the hub: fits the hub but moves study progress out of the artifact and is more work.

## Left to the builder
Python with uv, like ai-assurance-evidence-pack. Default endpoint `http://localhost:11434/v1`;
model chosen by flag. The Kyverno test uses whichever local model with 32k context runs best on the
8 GB GPU (qwen2.5:7b is already pulled; the LiteLLM code-agent route is the alternative).
Public repo rules: MindCycle identity, MIT licence holder "MindCycle", no personal details, pinned
action SHAs, CI on the tests and checks (not on model runs).
