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

## Datasets

Margin has two datasets in the same format, so the agent and evals run on either (`--dataset aci` or `--dataset stress`):

| Dataset | Purpose | Notes |
| --- | --- | --- |
| `aci` | **Headline benchmark** for realism | 207 expert-written ACI-Bench visit notes, human-verified reference coding |
| `stress` | Coverage of error types | 60 template-generated notes, labels known by construction |

Each dataset folder has `notes.jsonl` (what the reviewer sees: note text and submitted claim) and `labels.jsonl` (the gold answer). Load either one with `margin.data.datasets.load_dataset("aci" | "stress")`.

## ACI-Bench dataset

Built from [ACI-Bench](https://github.com/wyim/aci-bench) (CC BY 4.0, no real patient data). See [data/aci/README.md](data/aci/README.md) for the source and citation. Run these from `backend/`, with an API key in `.env`:

```bash
uv run python -m margin.data.aci.source        # 1. download (pinned commit) and extract 207 notes
uv run python -m margin.data.aci.draft         # 2. LLM drafts E/M level + ICD-10 codes with quotes (verified: false)
uv run python -m margin.data.aci.review        # 3. step through drafts: verify or fix each one
uv run python -m margin.data.aci.claims        # 4. build claims (about 40% clean) from verified codings
```

`draft` can be resumed (`--limit N` drafts in batches) and never overwrites a verified coding. `claims` uses only verified codings unless you pass `--include-unverified`.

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
