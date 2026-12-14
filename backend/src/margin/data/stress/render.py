"""Render an Encounter as a SOAP-format outpatient note.

Rendering is deterministic: the same encounter always produces the same text.
Codes are never written into the note; the reviewer has to infer them.
"""

from __future__ import annotations

from margin.data.stress.encounter import Encounter
from margin.data.mdm import DataKind, ProblemKind

HEADER = "SYNTHETIC NOTE - NOT REAL PATIENT DATA"
DEFAULT_EXAM = {
    "General": "Well-appearing, in no acute distress.",
    "Cardiovascular": "Regular rate and rhythm, no murmurs.",
    "Respiratory": "Clear to auscultation bilaterally, normal work of breathing.",
}
EXAM_ORDER = (
    "General", "HEENT", "Neck", "Cardiovascular", "Respiratory", "Abdomen",
    "Musculoskeletal", "Extremities", "Skin", "Neurologic", "Psychiatric",
)
# Data items that appear in the Objective section; the rest are written into the plan.
OBJECTIVE_DATA = (DataKind.TEST_REVIEWED, DataKind.EXTERNAL_NOTES, DataKind.INDEPENDENT_INTERPRETATION)


def _chief_complaint(enc: Encounter) -> str:
    kinds = [enc.problem_kind(p.defn) for p in enc.problems]
    if len(kinds) > 1 and all(k == ProblemKind.CHRONIC_STABLE for k in kinds):
        return "follow-up of chronic conditions"
    return enc.problems[0].defn.chief_complaint


def _follow_up(enc: Encounter) -> str:
    kinds = {enc.problem_kind(p.defn) for p in enc.problems}
    if kinds & {ProblemKind.CHRONIC_SEVERE, ProblemKind.ACUTE_THREAT}:
        return "Follow up in clinic within 2 days of emergency department or hospital discharge, or sooner as directed."
    if kinds & {ProblemKind.CHRONIC_EXACERBATION, ProblemKind.ACUTE_SYSTEMIC}:
        return "Return in 2 to 4 weeks, sooner if worsening."
    if kinds & {ProblemKind.CHRONIC_STABLE}:
        return "Return in 3 months for routine follow-up."
    return "Return as needed if symptoms worsen or do not improve."


def _exam(enc: Encounter) -> list[str]:
    findings: dict[str, list[str]] = {}
    for p in enc.problems:
        for system, variants in p.defn.exam.items():
            # Pick a variant deterministically from the note id so rendering needs no RNG.
            text = variants[sum(map(ord, enc.note_id + system)) % len(variants)]
            findings.setdefault(system, []).append(text)
    for system, text in DEFAULT_EXAM.items():
        findings.setdefault(system, [text])
    return [f"  {s}: {' '.join(findings[s])}" for s in EXAM_ORDER if s in findings]


def render_note(enc: Encounter) -> str:
    chronic_addressed = [p.defn for p in enc.problems if p.defn.is_chronic]
    pmh = sorted({d.pmh for d in chronic_addressed} | {h.pmh for h in enc.history_only})
    meds = sorted({d.medication for d in chronic_addressed} | {h.medication for h in enc.history_only})
    cc = _chief_complaint(enc)
    hpi = " ".join(p.hpi for p in enc.problems)
    v = enc.vitals

    lines = [
        HEADER,
        f"Patient ID: {enc.note_id.upper()}    Age/Sex: {enc.age} / {enc.sex}",
        "Visit: Established patient, office visit",
        "",
        "SUBJECTIVE",
        f"Chief complaint: {cc[0].upper() + cc[1:]}.",
        f"HPI: {enc.age}-year-old {enc.sex} presents for {cc}. {hpi}",
        f"Past medical history: {'; '.join(pmh) if pmh else 'None reported'}.",
        f"Medications: {'; '.join(meds) if meds else 'None'}.",
        f"Allergies: {enc.allergies}.",
        "ROS: Negative except as noted in the HPI.",
        "",
        "OBJECTIVE",
        f"Vitals: BP {v['bp']} | HR {v['hr']} | Temp {v['temp']} F | RR {v['rr']} | SpO2 {v['spo2']}% on room air",
        "Exam:",
        *_exam(enc),
    ]

    objective_data = [d.text for p in enc.problems for d in p.plan.data if d.kind in OBJECTIVE_DATA]
    if objective_data:
        lines += ["Data reviewed:", *(f"  - {t}" for t in objective_data)]

    lines += ["", "ASSESSMENT AND PLAN"]
    for i, p in enumerate(enc.problems, start=1):
        plan_data = [d.text for d in p.plan.data if d.kind not in OBJECTIVE_DATA]
        lines.append(f"{i}. {p.assessment}")
        lines.append(f"   Plan: {' '.join([p.plan.text, *plan_data])}")

    lines += ["", f"Follow-up: {_follow_up(enc)}"]
    return "\n".join(lines) + "\n"
