"""HTTP API for Margin.

    uv run uvicorn margin.api:app --reload

POST /review                                 review a note + claim sent in the body
GET  /datasets/{dataset}/charts/{id}/review  review a chart from the aci or stress dataset
GET  /health
GET  /                                      demo UI (see margin.demo.api)

Providers are cached per model so every request shares one rate limiter.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query
from pydantic import BaseModel, Field

from margin.agent.review import AgentOutputError, review_note
from margin.agent.schema import AgentReview, Claim
from margin.data.datasets import load_dataset
from margin.data.schema import DATASETS
from margin.llm.provider import DailyLimitError, LLMError, Provider, get_provider

app = FastAPI(title="Margin", description="AI chart review: checks submitted claims against visit notes.")


class ReviewRequest(BaseModel):
    note_text: str = Field(min_length=1)
    submitted_claim: Claim
    note_id: str | None = None


@lru_cache(maxsize=8)
def _cached_provider(model: str | None) -> Provider:
    return get_provider(role="agent", model=model)


def agent_llm(model: Annotated[str | None, Query(description="override AGENT_MODEL")] = None) -> Provider:
    try:
        return _cached_provider(model)
    except LLMError as e:
        raise HTTPException(status_code=503, detail=f"LLM not configured: {e}") from e


def _run(llm: Provider, note: dict, dataset: str | None) -> AgentReview:
    try:
        return review_note(llm, note, dataset=dataset)
    except DailyLimitError as e:
        raise HTTPException(status_code=429, detail=f"daily LLM limit reached: {e}") from e
    except (AgentOutputError, LLMError) as e:
        raise HTTPException(status_code=502, detail=str(e)) from e


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/review", response_model=AgentReview)
def review(body: ReviewRequest, llm: Annotated[Provider, Depends(agent_llm)]) -> AgentReview:
    note = {"note_id": body.note_id, "note_text": body.note_text, "submitted_claim": body.submitted_claim.model_dump()}
    return _run(llm, note, dataset=None)


@lru_cache(maxsize=len(DATASETS))
def _dataset_notes(dataset: str) -> dict[str, dict]:
    return {note["note_id"]: note for note, _ in load_dataset(dataset)}


@app.get("/datasets/{dataset}/charts/{note_id}/review", response_model=AgentReview)
def review_dataset_chart(dataset: str, note_id: str, llm: Annotated[Provider, Depends(agent_llm)]) -> AgentReview:
    if dataset not in DATASETS:
        raise HTTPException(status_code=404, detail=f"unknown dataset {dataset!r}; choose from {list(DATASETS)}")
    try:
        notes = _dataset_notes(dataset)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    if note_id not in notes:
        raise HTTPException(status_code=404, detail=f"{note_id} is not in the {dataset} dataset")
    return _run(llm, notes[note_id], dataset=dataset)  # labels are never sent to the agent


# Demo UI (page at /, endpoints under /api/demo). Imported last: it uses _cached_provider.
from margin.demo.api import mount as _mount_demo  # noqa: E402

_mount_demo(app)
