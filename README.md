# Margin

A small AI chart review tool. Margin reads clinical notes and flags documentation and coding issues for a human reviewer. Inspired by Charta Health.

> **Synthetic data only.** Margin is developed and tested only on synthetic notes and public sample notes. Do not put real patient data in it.

## Status

Early setup. Nothing runs yet.

## Stack

- **Backend:** Python 3.11+, FastAPI, uv, pytest (`backend/`)
- **Frontend:** Next.js + TypeScript (`web/`)
- **LLM:** Groq, OpenAI, or Anthropic, picked with the `LLM_PROVIDER` env var

## Getting started

```bash
cp .env.example .env   # then add an API key
```

Backend and frontend run instructions will be added once they exist.

## Repo layout

| Path | Contents |
| --- | --- |
| `backend/` | FastAPI app and tests |
| `web/` | Next.js frontend |
| `data/synthetic/` | Generated synthetic notes |
| `data/samples/` | Public sample notes |
| `evals/` | Evals for chart review quality |
| `results/` | Eval outputs (not committed) |

See [CLAUDE.md](CLAUDE.md) for project rules and [LEARNINGS.md](LEARNINGS.md) for design notes.
