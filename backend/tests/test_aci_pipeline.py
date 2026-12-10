"""End to end: extract -> draft (fake LLM) -> review -> claims -> shared-schema validation."""

import csv
import json

from margin.data.aci import claims, draft, source
from margin.data.aci.review import Reviewer
from margin.data.jsonl import read_jsonl
from margin.data.schema import validate_label, validate_note
from margin.llm.provider import BaseProvider, Usage

NOTE = """CHIEF COMPLAINT

Diabetes follow-up.

HISTORY OF PRESENT ILLNESS

Past medical history of hypertension and gout. Sugars have been running high.

ASSESSMENT AND PLAN

Type 2 diabetes with hyperglycemia.
Medical Treatment: Start empagliflozin 10 mg daily. Hemoglobin A1c ordered.

Hypertension.
Medical Treatment: Continue lisinopril 10 mg daily.
"""

DRAFT = {
    "mdm": {"problems": "moderate", "data": "low", "risk": "moderate", "rationale": "DM worsening, Rx management."},
    "em_level": "99214",
    "codes": [
        {"code": "E11.65", "description": "Type 2 diabetes mellitus with hyperglycemia", "chronic": True,
         "quote": "Type 2 diabetes with hyperglycemia."},
        {"code": "I10", "description": "Essential (primary) hypertension", "chronic": True,
         "quote": "Continue lisinopril 10 mg daily."},
    ],
    "history_only": [{"code": "M10.9", "description": "Gout, unspecified", "quote": "hypertension and gout"}],
}


class FakeLLM(BaseProvider):
    name = "fake"

    def __init__(self):
        super().__init__("fake-1")

    def _call(self, system, user, *, json_mode, max_tokens):
        return json.dumps(DRAFT), Usage(input_tokens=1000, output_tokens=400)


def test_full_aci_pipeline(tmp_path):
    raw = tmp_path / "raw"
    raw.mkdir()
    for i, stem in enumerate(source.SPLITS.values()):
        rows = [{"dataset": "virtscribe", "encounter_id": f"D2N{4 * i + j + 1:03d}", "dialogue": "", "note": NOTE} for j in range(4)]
        for name, data in ((f"{stem}.csv", rows), (f"{stem}_metadata.csv", [{"encounter_id": r["encounter_id"], "patient_age": "60", "patient_gender": "male"} for r in rows])):
            with (raw / name).open("w", encoding="utf-8", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(data[0]))
                w.writeheader()
                w.writerows(data)

    notes = source.load_notes(raw)
    assert len(notes) == 20

    coding_path = tmp_path / "reference_coding.jsonl"
    stats = draft.draft_all(FakeLLM(), notes, coding_path, log=lambda *_: None)
    assert stats["drafted"] == 20
    assert all(not r["verified"] for r in read_jsonl(coding_path))

    script = iter(["v"] * 20)
    Reviewer(notes, read_jsonl(coding_path), coding_path, ask=lambda _: next(script), say=lambda _: None).run()
    references = read_jsonl(coding_path)
    assert all(r["verified"] for r in references)

    pairs, _ = claims.build_claims(notes, references, seed=42)
    assert len(pairs) == 20
    assert sum(1 for _, l in pairs if not l["issues"]) == 8  # 40% clean
    for note, label in pairs:
        validate_note(note)
        validate_label(label, note)
        assert note["note_text"] == NOTE
