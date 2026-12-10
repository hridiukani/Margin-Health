# Learnings

Short notes on design decisions and surprising results, newest first.

## 2026-12-10: Granular commits

- Switched from one commit per feature to one commit per unit of work (file, function, test, fix, config, prompt tweak). History becomes easier to bisect and review, and each prompt change can be traced to the eval results it produced.

## 2026-12-10: Project setup

- Backend uses a `src/` layout (`backend/src/margin/`) so tests import the installed package, not files that happen to be on the path.
- All LLM calls go through `margin/llm/provider.py`, selected by `LLM_PROVIDER`. That lets us compare Groq, OpenAI, and Anthropic on the same evals without touching app code.
- Eval outputs go in `results/` and are gitignored, so big generated files never end up in the repo.
