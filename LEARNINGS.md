# Learnings

Short notes on design decisions and surprising results, newest first.

## 2026-12-14: Eval harness

- **Matching rules.** A finding counts only if it isn't ungrounded. It matches a gold issue when the types agree and, for code issues, the codes agree. Level issues match on type alone. A finding with the right code but the wrong type counts as both a false positive and a miss, and the error analysis labels it "type confusion" so the pattern stands out.
- **Usage comes from the call log, not the review.** Every eval call is tagged `eval:<run_uid>:<note_id>`, and tokens and latency are summed per chart from `results/llm_calls.jsonl`. Retries are counted too, so the cost reflects what was actually billed.
- **Resumable by run key** (dataset, subset, model, prompt version). The limit isn't part of the key, so `--limit 5` followed by `--limit 20` only reviews the 15 new charts. A prompt version bump starts a new run automatically.
- **Eval reports are gitignored** (`evals/results/`), per the rule that eval outputs stay out of git. Baselines are recorded here instead.
- **Baseline, stress set, first 5 charts only (qwen/qwen3.8-27b, agent-v2, 2026-12-14).** These checked the harness, so they're far too few to trust.

  | Metric | Value |
  | --- | --- |
  | Flag precision / recall / F1 | 33% / 50% / 40% |
  | False flag rate | 2 of 3 clean charts |
  | E/M accuracy | 4/5 |
  | ICD-10 precision / recall | 62.5% / 83.3% |
  | Grounding | 1/1 quoted findings |
  | Tokens per chart | about 1,190 (1,009 in, 184 out) |
  | Latency p50 / p95 | 1.2 s / 2.7 s |
  | Cost | about $0.0015 per chart ($1.54 per 1,000) |

  The errors already show patterns:
  - **Unspecified code read as unsupported.** On syn-0004 the agent flagged J45.901 as unsupported because the note says "mild-moderate", treating a specificity nitpick as an unsupported diagnosis.
  - **Under-leveling.** On syn-0005 the agent rated problems straightforward (gold: moderate), so it leveled the chart 99212 and then called the correctly billed 99214 too high.
  - **Code from a negative finding.** Also on syn-0005, it suggested Z91.19 from "No known drug allergies".
  - **Missed missing element.** syn-0001's missing-element issue (GERD, K21.9) was missed.

  The next step is a larger stress run before any prompt changes. The ACI subset waits for drafting, verification, and the user's go-ahead.

## 2026-12-10: Review agent

- **One leveling rule everywhere.** The agent rates MDM elements and `margin.data.mdm` computes the level, just as for the gold labels. The MDM and ICD-10 rule text lives in `margin/coding_rules.py` and is shared by the drafting and agent prompts (the draft prompt text didn't change; I verified it byte for byte). Level findings are reconciled with the calculator: one that contradicts it is dropped, and a missing one is derived.
- **Deterministic guards on the model's output.**
  - A finding with an evidence quote that isn't in the note is `ungrounded` and can't flag a chart.
  - An undocumented diagnosis and a calculator-confirmed level finding need no quote (`not_applicable`).
  - Code findings must fit the claim: an unsupported or missing-element code must be billed, and an uncoded condition must not be.
- **Kept raw output.** Each review stores `model_output`, and `build_review()` is pure, so rule changes can be re-checked on saved runs without spending tokens. That's how the fixes below were checked.
- **Qwen (`qwen/qwen3.8-27b`) on Groq returns plain JSON with no reasoning tokens in JSON mode,** so no special parameters were needed. The prompt asks for compact output (short keys, 15-word explanations and quotes). The real run used about 1,240 tokens per chart: about 980 in and 230–285 out.
- **First real run (3 stress charts, agent-v1):** all three E/M levels were correct. One of two injected issues was caught with the right type. There were 3 false-positive findings:
  1. A code-knowledge error: Qwen read S50.861A (insect bite) as a contusion.
  2. A history-only, unbilled condition reported as `uncoded_chronic_condition`, even though the model's own explanation said it wasn't managed.
  3. `missing_required_element` for a code that wasn't billed.

  The correct level finding was also marked ungrounded because the model left its quote empty. Fixes:
  - #3 and the empty level quote are now handled by deterministic rules (verified offline on the saved outputs).
  - #2 is addressed by a prompt change (agent-v2), not yet measured.
  - #1 needs either a stronger model or code descriptions in the prompt. **Code-knowledge errors look like the main precision risk for small models,** and the evals should measure them separately.

## 2026-12-10: Running on Groq's free plan

- **Separate models per role.** `DRAFT_MODEL` (reference drafting) and `AGENT_MODEL` (review agent and evals) both fall back to `LLM_MODEL`, and `--model` overrides either. Keeping them separate means the agent being evaluated doesn't have to be the model that drafted the gold labels. That reduces self-agreement bias, and on Groq, where limits are per model, it also doubles the daily budget.
- **We throttle client-side and our own retries are the only ones.** A sliding 60-second window estimates each call (prompt characters ÷ 3.5, plus a running average of recent output size) and waits to stay under 90% of TPM/RPM, then corrects the reservation to actual usage. The SDKs' built-in retries are off (`max_retries=0`), so they can't silently retry around our throttle. A 429 waits for `retry-after` (or Groq's "try again in" hint). A daily limit, detected from "per day (TPD/RPD)" in the message or a reset over 2 minutes away, raises `DailyLimitError`, and the draft run stops cleanly so it can be resumed.
- **Measured cost:** one ACI chart with gpt-oss-120b at low effort used 1,828–1,935 tokens (1,332 in, 496–603 out, of which 191–367 were reasoning tokens). That's about 100 charts/day on the free plan. Token usage is logged per call so the evals can report tokens and cost per chart.
- **Surprises:**
  - Groq no longer serves `llama-3.3-70b-versatile`, which was our original default.
  - The current openai and anthropic SDKs use `httpx2`, not `httpx`, so tests build SDK errors with `httpx2`.
  - gpt-oss copies "x-ray" as "x‑ray", with a non-breaking hyphen (U+2011). That made correct quotes look fabricated, so the quote check now folds typographic dashes, quotes, and spaces.
  - Windows consoles default to cp1252 and crashed while printing that same character, so the CLIs now write UTF-8.
- **Eval subset:** 50 charts drawn once with a fixed seed and frozen in `data/aci/eval_subset.json`, so the subset never shifts. It spans all five splits and all three ACI subsets. Its clean/issue mix only approximates 40/60, because issues are assigned across all 207 charts.

## 2026-12-10: Two datasets: ACI-Bench (headline) and stress (coverage)

- **Decision: ACI-Bench is the headline benchmark for realism. The stress set is for coverage of error types.** Expert-written notes are long, messy, and varied in ways our templates aren't, so headline numbers come from `--dataset aci`. The template-generated stress set (`data/stress/`) has known-by-construction labels and balanced error types, so it's where we check that each error type is caught. Both datasets share one schema (`margin.data.schema`), and `margin.data.datasets.load_dataset(name)` loads either. The evals will take `--dataset aci|stress`.
- **ACI-Bench passes the no-real-patient-data rule.** It's CC BY 4.0. The paper says the encounters were role-played or written by annotators for demonstrations, with imaginary EHR details. We pin the source commit and keep the encounter IDs (`D2N001`–`D2N207`) as note IDs.
- **The gold label for ACI-Bench is an LLM draft plus human review.** The LLM rates the MDM elements, and our MDM calculator derives the level, so the leveling rules match the stress set. The LLM's own stated level is kept only for comparison. Every supporting quote is checked against the note automatically (whitespace- and case-insensitive). The original draft is saved next to the reviewed coding, so we can measure how often the LLM agrees with human review.
- **Errors go into the claim only, never the note.** Some issue types need certain notes: an uncoded chronic condition needs a chronic code and at least 2 codes, and a missing element needs a history-only condition. So the scarcest issue types pick notes first, and any slot no note can fill is reported as a shortfall. Unsupported-diagnosis codes are picked only when none of their keywords (condition or drug names) appear anywhere in the note.
- **Known simplification:** every ACI note is treated as an established-patient office visit (99212-99215) leveled by MDM. Some ACI encounters read like new-patient or specialty consults, and the review step is where to catch notes that don't fit.
- **Surprise:** the current Anthropic SDK (2.x) no longer accepts `temperature` on `messages.create`, so the provider sends only parameters every backend supports. Reproducibility comes from saving drafts, not from sampling settings. Groq is called through the OpenAI SDK at its OpenAI-compatible endpoint, so two SDKs cover three providers.

## 2026-12-10: Synthetic data generator

- **Templates, not an LLM.** Notes are assembled from a hand-written catalog, so every gold label is correct by construction and the dataset is reproducible from a seed. The tradeoff is repetitive phrasing a model could pattern-match. A later LLM paraphrase pass could add variety, as long as it's checked to preserve the labels.
- **E/M leveling uses MDM only** (2021 AMA office visit rules, simplified). Time-based leveling is out of scope. All visits are established patients (99212-99215). By the strict table, one acute uncomplicated problem plus one stable chronic problem is still "low" problem complexity.
- **Distractor history.** Clean notes also list PMH conditions and meds that are not addressed. That way "condition in PMH" doesn't give away the missing-element issue. Our rule: a medication-list mention alone doesn't support billing a code. The note needs an assessment or plan (MEAT).
- **Labels live in a separate file** (`labels.jsonl`) so the gold answer can't leak into the agent's input.
- **Surprise:** I16.0 (hypertensive urgency) must be coded together with the underlying hypertension code. The one-code-per-problem catalog can't model that, so it was replaced with acute pyelonephritis. Paired-code ("code also") rules are a good future eval case.
- **Level skew:** the seed-42 set has gold levels of 8 × 99212, 21 × 99213, 27 × 99214, 4 × 99215. Upcoding can't start from 99215, and uncoded-chronic notes always add a comorbidity, so the mix leans toward 99214. Evals should report accuracy per level, not just overall.

## 2026-12-10: Granular commits

- Switched from one commit per feature to one commit per unit of work (file, function, test, fix, config, prompt tweak). History becomes easier to bisect and review, and each prompt change can be traced to the eval results it produced.

## 2026-12-10: Project setup

- Backend uses a `src/` layout (`backend/src/margin/`) so tests import the installed package, not files that happen to be on the path.
- All LLM calls go through `margin/llm/provider.py`, selected by `LLM_PROVIDER`. That lets us compare Groq, OpenAI, and Anthropic on the same evals without touching app code.
- Eval outputs go in `results/` and are gitignored, so big generated files never end up in the repo.
