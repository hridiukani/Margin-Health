# Margin

A small AI chart review tool. Margin reads clinical notes and flags documentation and coding issues for a human reviewer. Inspired by Charta Health.

> **Synthetic data only.** Margin is developed and tested only on synthetic notes and public sample notes. Do not put real patient data in it.

## Frontend

![Margin frontend: chart list, a synthetic note with the agent's evidence quote highlighted, and the agent's review of the billed claim](docs/frontend-review.png)

The frontend in `frontend/` is a React app (TanStack Start, Vite, Tailwind) designed in Lovable. It shows the same review and eval results as the demo below in a more polished layout.

**Run it** (needs Node 20+):

```bash
cd frontend && npm run demo
```

This installs packages if needed, then starts the app on http://localhost:5173 and opens it in your browser. The landing page is at `/`, and the demo is at `/demo` (review) and `/demo/evaluation`. To open a given chart, use a link like `/demo?chart=syn-0030`.

![Landing page: headline, buttons to open the demo or the GitHub repo, and a static picture of a flagged finding with its quote highlighted in the note](docs/landing.png)

The landing page's result numbers are placeholders (`XX%`), shown with a dashed underline. Fill them in at the top of `frontend/src/routes/index.tsx`; search for `FILL IN`.

**Data.** By default the page reads `frontend/demo/demo.json`, a static export of the saved stress dev-split results. It makes no API or model calls. To refresh the file after a new eval run, run this from `backend/` (it reads saved files only):

```bash
uv run python -m margin.demo.export   # DEMO_RUN picks the run; default is the most complete dev run
```

To read the same data from FastAPI instead, start the backend (`cd backend && uv run python -m margin.demo --no-browser`) and set **Data → FastAPI** at the bottom of the review panel. The dev server proxies `/api` to http://127.0.0.1:8000; set `MARGIN_API_URL` to point it elsewhere.

**What this shows**

- **The review next to its evidence.** Each dev chart shows its note beside the claim as billed. The agent's review gives its verdict, the E/M level it supports against the billed level, its three MDM ratings with what each rating means under the AMA table, and its findings with severity.
- **Quotes you can check.** Selecting a finding highlights its quote in the note. If a quote isn't in the note word for word, the finding shows a "Quote not found" badge and doesn't count toward the verdict.
- **The answer key.** **Reveal answer key** shows the injected error, the gold level and MDM, and whether the agent got the error and level right.
- **The cost of each review.** The footer gives the model, prompt version, tokens, latency and cost.
- **Measured progress.** The **Evaluation** tab compares the baseline prompt with the current best on the dev split, shows recall for each error type, and lists what each prompt version changed. The held-out test column stays pending until a prompt is final.

![Evaluation tab: baseline vs current best prompt on the dev split, recall by error type, and prompt version history](docs/frontend-evaluation.png)

## Demo

![Margin demo: a synthetic visit note on the left with the agent's evidence quote highlighted; the billed claim and the agent's review on the right](docs/demo.png)

**Run it** (needs [uv](https://docs.astral.sh/uv/)):

```bash
cd backend && uv run python -m margin.demo
```

This starts the app on http://127.0.0.1:8000 and opens it in your browser. Options: `--port N` and `--no-browser`. Browsing the saved reviews needs no API key and makes no model calls. **Run review live** sends the chart to the model, so it needs a key in `.env` (see Getting started).

Reviews come from a saved eval run. Set `DEMO_RUN` to a file stem in `results/evals/runs/` to choose one. If it's unset, the demo uses the stress run with the most up-to-date dev-split reviews. Links like `/#chart=syn-0030&finding=0&answer` open a given chart, finding and answer key, and `/#evals` opens the eval tab.

**What this shows**

- **Review against the note.** Each chart shows a synthetic visit note next to the claim as billed (E/M level and ICD-10 codes). The agent's review gives its verdict, the E/M level it supports next to the billed level, its three MDM ratings (problems, data, risk), and its findings.
- **Evidence you can check.** Click a finding to highlight its quote in the note. A quote that isn't in the note word for word gets a visible warning and doesn't count toward the verdict.
- **Honest scoring.** **Reveal answer key** shows the injected error and the gold level, and marks each finding as matching the key or a false positive.
- **Cost of a review.** A footer gives the model, prompt version, tokens, latency and cost of each review.
- **Measured progress.** The **Eval results** tab compares the baseline prompt with the current best on the dev split. The held-out test column stays pending until a prompt is final.

All charts come from the stress dataset's dev split: they're synthetic, and their errors were injected on purpose. Margin is a demo, not for clinical or billing use.

![Eval results tab: baseline and current best prompt on the dev split](docs/demo-evals.png)

## Status

The review agent, eval harness and demo UI work. Prompt iteration on the stress dev split is ongoing. The ACI-Bench reference coding is in review.

## Stack

- **Backend:** Python 3.11+, FastAPI, uv, pytest (`backend/`)
- **Frontend:** React + TypeScript, TanStack Start and Vite (`frontend/`, designed in Lovable); a simpler static demo page is served by FastAPI
- **LLM:** Groq, OpenAI, or Anthropic, picked with the `LLM_PROVIDER` env var

## Getting started

```bash
cp .env.example .env   # then add an API key
```

The backend runs from `backend/` (see Demo and Review agent). The frontend runs from `frontend/` (see Frontend). The simpler demo page is served by FastAPI and needs no Node.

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
uv run python -m margin.data.aci.draft         # 2. LLM drafts E/M level + ICD-10 codes with quotes, checked against the official code list (verified: false)
uv run python -m margin.data.aci.review        # 3. step through drafts: verify or fix each one
uv run python -m margin.data.aci.claims        # 4. build claims (about 40% clean) from verified codings
```

`draft` can be resumed (`--limit N` drafts in batches) and never overwrites a verified coding. `claims` uses only verified codings unless you pass `--include-unverified`.

**Eval subset.** `data/aci/eval_subset.json` is a fixed, seeded set of 50 charts for fast iteration. Pass `--eval-subset` to `draft` or `review` to work on only those charts. Evals load it with `load_dataset("aci", subset="eval")`.

## Review agent

The agent reviews a submitted claim against its note and returns validated JSON (`margin/agent/schema.py`) with:
- **verdict:** `pass` or `flag`
- **recommended level and codes:** the E/M level comes from the model's MDM ratings, run through the same calculator the labels use. The ICD-10-CM codes are the ones the model recommends.
- **findings:** each has one of the five issue types, a severity, a short explanation, an evidence quote, and its grounding status
- **confidence:** from 0 to 1

Run these from `backend/`:

```bash
uv run python -m margin.agent --dataset stress --id syn-0001             # one chart
uv run python -m margin.agent --dataset aci --id D2N002 --model openai/gpt-oss-20b
uv run python -m margin.agent --dataset stress --id syn-0001 syn-0002 --show-label --out ../results/agent.jsonl
uv run uvicorn margin.api:app --reload                                   # API on :8000
```

API endpoints:
- `POST /review` with `{note_text, submitted_claim: {em_level, icd10_codes}}`
- `GET /datasets/{aci|stress}/charts/{id}/review`

Both accept `?model=` to override the model.

**How the output is checked:**
- **Grounding:** every evidence quote is checked against the note with the same matching used for drafts. A quote that isn't found marks the finding `ungrounded`, gets logged, and doesn't count toward a `flag` verdict. An undocumented diagnosis and a level finding the calculator confirms need no quote (`not_applicable`).
- **Level findings:** one that contradicts the calculator is dropped, and a missing one is derived from the MDM ratings.
- **Code findings:** one that contradicts the claim is dropped, for example `missing_required_element` for a code that isn't billed.

Each review keeps the raw model output (`model_output`), so changes to these rules can be re-applied offline with `build_review()` without new API calls.

## Evals

The eval harness (`margin/evals/`) runs the review agent over a dataset and scores it against the gold labels. The agent only sees the note and the submitted claim, never the label. Run from `backend/`:

```bash
uv run python -m margin.evals --dataset stress --limit 5          # quick check
uv run python -m margin.evals --dataset aci --eval-subset         # the fixed 50 ACI charts
uv run python -m margin.evals --dataset stress --model openai/gpt-oss-20b
uv run python -m margin.evals --dataset stress --report-only      # re-score saved results, no API calls
uv run python -m margin.evals --dataset stress --split dev        # dev half (or test); reuses the full stress run
uv run python -m margin.evals --dataset stress --split dev --prompt agent-v3b   # a specific prompt version
uv run python -m margin.evals --dataset stress --run <run key>    # resume a saved run with its saved prompt text
uv run python -m margin.evals.compare --split dev --base agent-v2 --new agent-v3b   # per-chart comparison
```

**Metrics:**
- chart-level flag precision, recall, F1, and the false flag rate on clean charts
- recall and precision for each of the five error types
- E/M level accuracy
- ICD-10-CM code precision and recall (full code and 3-character category)
- grounding rate: the share of quoted findings whose quote is found in the note
- tokens, p50/p95 latency, and estimated cost per chart

The report also has an error analysis: every false positive, missed error, level error, and ungrounded finding, listed by chart ID.

**How it runs:**
- **Saved and resumable.** Each chart's result is saved as it finishes, in `results/evals/runs/<dataset>-<subset>-<model>-<prompt version>-<prompt hash>.jsonl`. Rerunning the same command skips finished charts, so a run stopped by Groq's daily limit (exit code 2) picks up where it left off the next day. `--fresh` starts over. A result counts only if the chart's note and claim haven't changed since it was made; otherwise it's stale and is reviewed again.
- **Prompt versions are frozen once used.** Prompts live side by side in `backend/src/margin/agent/prompt.py` (agent-v2, agent-v3a, agent-v3b; the next is agent-v3c). Each run saves its exact prompt text in its metadata and resumes with that text. `prompt_lock.json` records the hash of every version a run has used. A new run adds its version, and a test fails if a locked version's text changes. To change wording, add a new version.
- **Usage comes from the call log.** Tokens and latency are read from `results/llm_calls.jsonl`, using the tag each eval call carries. Prices per 1M tokens are in `backend/src/margin/evals/pricing.toml`.
- **ACI uses verified charts only.** The report shows how many charts were verified out of the total.
- **Reports.** Each run writes a timestamped JSON and markdown report to `evals/results/` (not committed). These include the model, prompt version, dataset, and subset, and a summary table is printed to the terminal.

## LLM settings

All LLM calls go through `margin/llm/provider.py`. Settings live in `.env` (see `.env.example`):

| Setting | What it does |
| --- | --- |
| `LLM_PROVIDER` | `groq`, `openai`, or `anthropic` |
| `DRAFT_MODEL` / `AGENT_MODEL` | Model for ACI drafting / the review agent and evals. Each falls back to `LLM_MODEL`, then the provider default (Groq: `openai/gpt-oss-120b`). `--model` overrides both. |
| `DRAFT_REASONING_EFFORT` / `AGENT_REASONING_EFFORT` | `low`, `medium`, or `high`, for gpt-oss models only. Drafting defaults to `low`. Falls back to `LLM_REASONING_EFFORT`. `--reasoning-effort` overrides. |
| `LLM_TPM_LIMIT` / `LLM_RPM_LIMIT` | Client-side throttle, applied at 90% of the limit. Groq defaults to its free plan (8,000 tokens and 30 requests per minute). |
| `LLM_CALL_LOG` | Per-call token log, default `results/llm_calls.jsonl` |

Each draft records the model, reasoning effort, and token usage that produced it. On a 429 rate limit, calls wait for the server's `retry-after` and retry with backoff. When the daily quota runs out, `draft` stops cleanly, prints how many charts are done, and exits with code 2. Rerun the same command the next day to pick up where it stopped.

**Groq free plan budget:** a chart costs about 1,900 tokens with gpt-oss-120b at low effort (1,300 in, 500 to 600 out). That's about 100 charts per day under the 200K tokens/day limit, so the 50-chart subset fits in one day and all 207 charts take about three. Groq limits are per model, so drafting and the agent using different models get separate budgets.

## Stress dataset

The **stress dataset** in `data/stress/` holds 60 generated outpatient SOAP notes (seed 42). About 40% are clean, and 60% have one injected billing or documentation issue.

- `notes.jsonl`: note text and the submitted claim (E/M level + ICD-10-CM codes). This is what the reviewer sees.
- `labels.jsonl`: the gold answer: correct E/M level, supported codes, MDM breakdown, and the issue list.
- `split.json`: a frozen 30/30 dev and held-out test split, stratified by error type (clean charts are their own stratum), seed 20261214. Tune prompts on dev only; use test for reporting. To regenerate it: `uv run python -m margin.data.stress.split`.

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
| `frontend/` | React frontend (Lovable design), reads `frontend/demo/demo.json` or the demo API |
| `data/stress/` | Stress dataset: generated notes with injected errors |
| `data/aci/` | ACI-Bench dataset: public notes, reference coding, claims |
| `evals/` | Eval reports (`evals/results/`, not committed); the harness code is in `backend/src/margin/evals/` |
| `results/` | Eval outputs (not committed) |

See [CLAUDE.md](CLAUDE.md) for project rules and [LEARNINGS.md](LEARNINGS.md) for design notes.
