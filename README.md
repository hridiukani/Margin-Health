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

## Stress dataset

The **stress dataset** in `data/stress/` holds 60 generated outpatient SOAP notes (seed 42). About 40% are clean, and 60% have one injected billing or documentation issue.

- `notes.jsonl`: note text and the submitted claim (E/M level + ICD-10-CM codes). This is what the reviewer sees.
- `labels.jsonl`: the gold answer: correct E/M level, supported codes, MDM breakdown, and the issue list.

Issue types: `em_level_too_high`, `em_level_too_low`, `unsupported_diagnosis`, `uncoded_chronic_condition`, `missing_required_element`.

To regenerate:

```bash
cd backend
uv run python -m margin.data.stress.generate --n 60 --seed 42
uv run pytest
```

## Repo layout

| Path | Contents |
| --- | --- |
| `backend/` | FastAPI app and tests |
| `web/` | Next.js frontend |
| `data/stress/` | Stress dataset: generated notes with injected errors |
| `data/aci/` | ACI-Bench dataset: public notes, reference coding, claims |
| `evals/` | Evals for chart review quality |
| `results/` | Eval outputs (not committed) |

See [CLAUDE.md](CLAUDE.md) for project rules and [LEARNINGS.md](LEARNINGS.md) for design notes.
