"""HTTP endpoints and static page for the demo UI.

GET  /                                         the demo page
GET  /api/demo/info                            demo run (model, prompt version) and disclaimer
GET  /api/demo/charts                          stress dev charts for the picker
GET  /api/demo/charts/{id}                     note and claim as billed
GET  /api/demo/charts/{id}/review              saved review from the demo run (DEMO_RUN)
POST /api/demo/charts/{id}/review/live         run the agent now, with the demo run's model and prompt text
POST /api/demo/charts/{id}/answer-key          gold level and injected error, scored against a review
GET  /api/demo/evals                           eval results from the latest saved reports
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from margin.agent.review import AgentOutputError, review_note
from margin.demo import data
from margin.llm.provider import DailyLimitError, LLMError, Provider

STATIC_DIR = Path(__file__).with_name("static")
DISCLAIMER = ("Synthetic charts only. Margin is a demo, not for clinical or billing use.")
RATE_LIMIT_MESSAGE = ("Rate limit reached: the model provider's request limit is used up for now. "
                      "The saved review is still shown; try the live review again after the limit resets.")

router = APIRouter(prefix="/api/demo", tags=["demo"])


def _pair(note_id: str) -> tuple[dict, dict]:
    try:
        return data.get_pair(note_id)
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


def _run_info() -> dict[str, Any] | None:
    try:
        return data.demo_run_info(data.resolve_demo_run())
    except (FileNotFoundError, ValueError) as e:
        raise HTTPException(status_code=500, detail=f"demo run unavailable: {e}") from e


def demo_llm() -> Provider:
    """Provider for live reviews, on the demo run's model (shared, rate-limited client)."""
    from margin.api import _cached_provider  # late import: margin.api includes this router

    info = _run_info()
    try:
        return _cached_provider(info["model"] if info else None)
    except LLMError as e:
        raise HTTPException(status_code=503, detail=f"Live review isn't configured: {e}") from e


@router.get("/info")
def info() -> dict[str, Any]:
    run = _run_info()
    if run:
        run = {k: v for k, v in run.items() if k != "system_prompt"}
    return {"dataset": data.DATASET, "split": data.SPLIT, "run": run, "disclaimer": DISCLAIMER}


@router.get("/charts")
def charts() -> list[dict[str, Any]]:
    return data.list_charts()


@router.get("/charts/{note_id}")
def chart(note_id: str) -> dict[str, Any]:
    _pair(note_id)
    return data.get_chart(note_id)


@router.get("/charts/{note_id}/review")
def saved_review(note_id: str) -> dict[str, Any]:
    _pair(note_id)
    run = _run_info()
    return data.saved_review(note_id, run["run_key"] if run else None)


@router.post("/charts/{note_id}/review/live")
def live_review(note_id: str, llm: Annotated[Provider, Depends(demo_llm)]) -> dict[str, Any]:
    note, _ = _pair(note_id)  # the label stays here; only the note goes to the agent
    run = _run_info()
    try:
        review = review_note(llm, note, dataset=data.DATASET, tag=f"demo:{note_id}",
                             prompt_version=run["prompt_version"] if run else None,
                             system_prompt=run["system_prompt"] if run else None)
    except DailyLimitError as e:
        raise HTTPException(status_code=429, detail=RATE_LIMIT_MESSAGE) from e
    except AgentOutputError as e:
        raise HTTPException(status_code=502, detail=f"The model's answer couldn't be used: {e}") from e
    except LLMError as e:
        if "429" in str(e):  # rate limited even after retries
            raise HTTPException(status_code=429, detail=RATE_LIMIT_MESSAGE) from e
        raise HTTPException(status_code=502, detail=f"The model call failed: {e}") from e
    raw = review.model_dump(mode="json")
    return {"available": True, "review": data.prepare_review(raw, note, source="live"), "raw": raw}


@router.post("/charts/{note_id}/answer-key")
def answer_key(note_id: str, review: Annotated[dict[str, Any] | None, Body(embed=True)] = None) -> dict[str, Any]:
    """Scored against the review sent (e.g. a live one), else the demo run's saved review."""
    _pair(note_id)
    if review is None:
        run = _run_info()
        review = data.raw_saved_review(note_id, run["run_key"] if run else None)
    try:
        return data.answer_key(note_id, review)
    except (KeyError, TypeError, ValueError) as e:
        raise HTTPException(status_code=422, detail=f"review could not be scored: {e}") from e


@router.get("/evals")
def evals() -> dict[str, Any]:
    return data.eval_summary()


def mount(app: FastAPI) -> None:
    """Add the demo endpoints, the page at /, and its assets at /static."""
    app.include_router(router)
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.get("/", include_in_schema=False)
    def page() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")
