# Learnings

Short notes on design decisions and surprising results, newest first.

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
