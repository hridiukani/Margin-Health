# Margin: project rules for Claude

Margin is a small AI chart review tool (inspired by Charta Health). It reads clinical notes and flags documentation and coding issues. These rules apply for the whole project.

## 1. Git

- If there is no repo, run `git init`.
- Make lots of small, granular commits. Commit after every individual unit of work: each new file, function, test, fix, config change, or prompt tweak.
- One task from the user should normally produce several commits, not one big one.
- Use conventional commit messages: `feat:`, `fix:`, `test:`, `docs:`, `refactor:`, `chore:`.
- Each commit holds exactly one unit of work. Never put unrelated changes in the same commit.
- Each commit should leave the repo in a working state. Don't commit code that breaks the tests or the build.
- Never commit `.env` files, API keys, or any secret.
- Never commit generated result files over 1MB. Eval outputs go in `results/`, which is gitignored.
- Run the tests before committing code changes.

## 2. Data

- **Never use real patient data.** No real PHI, ever, including "de-identified" real records.
- Allowed data: synthetic notes we generate ourselves, and public sample notes that are clearly licensed for reuse.
- Generated notes live in `data/stress/`. Public sample notes live in their own folder (for example `data/aci/` for ACI-Bench). Record where each public dataset came from and its license.
- Synthetic names, MRNs, and dates must be obviously fake.

## 3. Stack

- Backend: Python 3.11+, FastAPI, managed with **uv** (`uv add`, `uv run`). No pip or requirements.txt.
- Tests: pytest, under `backend/tests/`. Run with `uv run pytest` from `backend/`.
- Frontend: Next.js + TypeScript in `web/`.

## 4. LLM provider

- Every LLM call goes through a single provider module: `backend/src/margin/llm/provider.py`.
- The provider is picked by the `LLM_PROVIDER` env var: `groq`, `openai`, or `anthropic`.
- No other module imports a vendor SDK (`groq`, `openai`, `anthropic`) directly.
- Tests must not make real API calls. Use a fake or mocked provider.

## 5. LEARNINGS.md

- Add a short dated entry to `LEARNINGS.md` whenever we make a design decision or hit a surprising result (for example an eval score that moved unexpectedly or a model behaving oddly).
- Keep entries brief: what happened, why it matters, what we decided.

## Layout

```
backend/            FastAPI app, Python package, tests
  src/margin/       application code
    llm/            provider module (the only place vendor SDKs are used)
  tests/            pytest tests
web/                Next.js + TypeScript frontend
data/stress/        stress dataset: template-generated notes with injected errors
data/aci/           ACI-Bench dataset: public expert-written notes, reference coding, claims
evals/              eval definitions and scripts
results/            eval outputs (gitignored)
```
