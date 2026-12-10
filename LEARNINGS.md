# Learnings

Short notes on design decisions and surprising results, newest first.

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
