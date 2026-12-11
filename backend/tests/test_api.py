"""API tests with a mocked LLM injected through FastAPI dependency overrides."""

import json

import pytest
from fastapi.testclient import TestClient

from margin import api
from margin.llm.provider import BaseProvider, DailyLimitError, LLMError, Usage

NOTE_TEXT = "ASSESSMENT AND PLAN\n1. Essential hypertension, controlled. Continue lisinopril 10 mg daily.\nHistory of gout.\n"
RESPONSE = {
    "mdm": {"problems": "low", "data": "straightforward", "risk": "moderate"},
    "icd10": ["I10"],
    "findings": [{"type": "missing_required_element", "code": "M10.9", "severity": "high",
                  "why": "Gout not assessed.", "quote": "History of gout."}],
    "verdict": "flag",
    "confidence": 0.8,
}


class MockLLM(BaseProvider):
    name = "mock"

    def __init__(self, error=None):
        super().__init__("mock-model", role="agent")
        self.error = error
        self.users = []

    def _call(self, system, user, *, json_mode, max_tokens):
        if self.error:
            raise self.error
        self.users.append(user)
        return json.dumps(RESPONSE), Usage(900, 90)


@pytest.fixture
def client_with():
    def make(llm):
        api.app.dependency_overrides[api.agent_llm] = lambda: llm
        return TestClient(api.app)

    yield make
    api.app.dependency_overrides.clear()


def test_health(client_with):
    assert client_with(MockLLM()).get("/health").json() == {"status": "ok"}


def test_post_review_returns_validated_review(client_with):
    body = {"note_id": "x1", "note_text": NOTE_TEXT, "submitted_claim": {"em_level": "99213", "icd10_codes": ["I10", "M10.9"]}}
    r = client_with(MockLLM()).post("/review", json=body)
    assert r.status_code == 200
    data = r.json()
    assert data["verdict"] == "flag" and data["recommended_em_level"] == "99213"
    assert data["findings"][0]["grounding"] == "grounded"
    assert data["usage"]["total_tokens"] == 990


@pytest.mark.parametrize(
    "body",
    [
        {"note_text": "", "submitted_claim": {"em_level": "99213", "icd10_codes": []}},
        {"note_text": "x", "submitted_claim": {"em_level": "99999", "icd10_codes": []}},
        {"note_text": "x"},
    ],
)
def test_post_review_rejects_bad_requests(client_with, body):
    assert client_with(MockLLM()).post("/review", json=body).status_code == 422


def test_review_dataset_chart_sends_only_note_and_claim(client_with):
    from margin.data.datasets import load_dataset

    note, label = load_dataset("stress")[0]
    llm = MockLLM()
    r = client_with(llm).get(f"/datasets/stress/charts/{note['note_id']}/review")
    assert r.status_code == 200
    assert r.json()["note_id"] == note["note_id"] and r.json()["dataset"] == "stress"
    assert note["note_text"].strip() in llm.users[0]
    assert json.dumps(label["issues"]) not in llm.users[0]


@pytest.mark.parametrize("path", ["/datasets/nope/charts/x/review", "/datasets/stress/charts/syn-9999/review"])
def test_unknown_dataset_or_chart_is_404(client_with, path):
    assert client_with(MockLLM()).get(path).status_code == 404


@pytest.mark.parametrize("error, status", [(DailyLimitError("daily"), 429), (LLMError("boom"), 502)])
def test_llm_failures_map_to_http_errors(client_with, error, status):
    body = {"note_text": NOTE_TEXT, "submitted_claim": {"em_level": "99213", "icd10_codes": ["I10"]}}
    assert client_with(MockLLM(error)).post("/review", json=body).status_code == status


def test_missing_api_key_is_503(monkeypatch):
    monkeypatch.setattr(api, "_cached_provider", lambda model: (_ for _ in ()).throw(LLMError("GROQ_API_KEY is not set")))
    r = TestClient(api.app).post("/review", json={"note_text": "x", "submitted_claim": {"em_level": "99213", "icd10_codes": []}})
    assert r.status_code == 503
