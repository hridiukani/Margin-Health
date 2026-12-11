"""Record formats for notes, submitted claims, and gold labels, plus validators.

Shared by every dataset (stress, aci) so the agent and evals work on all of them.

Two JSONL files, joined on `note_id`:

notes.jsonl   what the review agent sees: the note text and the submitted claim.
labels.jsonl  the gold answer: correct E/M level, supported ICD-10-CM codes,
              and the list of documentation issues (empty for clean notes).

Labels are kept in a separate file so they can't leak into the agent's input.
"""

from __future__ import annotations

import re
from typing import Any

from margin.data.mdm import EM_CODES

SCHEMA_VERSION = 2
DATASETS = ("stress", "aci")

ICD10_RE = re.compile(r"^[A-Z][0-9][0-9A-Z](\.[0-9A-Z]{1,4})?$")
MDM_ELEMENT_LEVELS = ("straightforward", "low", "moderate", "high")


def normalize_code(raw: Any) -> str | None:
    """Uppercase and insert the dot if missing (I509 -> I50.9). None if malformed."""
    if not isinstance(raw, str):
        return None
    code = re.sub(r"\s+", "", raw).upper()
    if "." not in code and len(code) > 3:
        code = f"{code[:3]}.{code[3:]}"
    return code if ICD10_RE.match(code) else None


class IssueType:
    EM_LEVEL_TOO_HIGH = "em_level_too_high"  # billed level above what documentation supports
    EM_LEVEL_TOO_LOW = "em_level_too_low"  # billed level below what documentation supports
    UNSUPPORTED_DIAGNOSIS = "unsupported_diagnosis"  # billed code never documented in the note
    UNCODED_CHRONIC_CONDITION = "uncoded_chronic_condition"  # chronic condition addressed but not billed
    MISSING_REQUIRED_ELEMENT = "missing_required_element"  # billed code lacks an assessment/plan

    ALL = (
        EM_LEVEL_TOO_HIGH,
        EM_LEVEL_TOO_LOW,
        UNSUPPORTED_DIAGNOSIS,
        UNCODED_CHRONIC_CONDITION,
        MISSING_REQUIRED_ELEMENT,
    )
    LEVEL_ISSUES = (EM_LEVEL_TOO_HIGH, EM_LEVEL_TOO_LOW)
    CODE_ISSUES = (UNSUPPORTED_DIAGNOSIS, UNCODED_CHRONIC_CONDITION, MISSING_REQUIRED_ELEMENT)


class ValidationError(ValueError):
    pass


def _require(cond: bool, msg: str) -> None:
    if not cond:
        raise ValidationError(msg)


def _check_codes(codes: Any, where: str) -> None:
    _require(isinstance(codes, list), f"{where} must be a list")
    for c in codes:
        _require(isinstance(c, str) and bool(ICD10_RE.match(c)), f"{where} has malformed ICD-10 code {c!r}")
    _require(len(set(codes)) == len(codes), f"{where} has duplicate codes")


def validate_note(note: dict[str, Any]) -> None:
    """Raise ValidationError if a notes.jsonl record is malformed."""
    for key in ("note_id", "schema_version", "source", "real_patient_data", "patient", "note_text", "submitted_claim"):
        _require(key in note, f"note missing {key!r}")
    _require(note["real_patient_data"] is False, "notes must never contain real patient data")
    _require(note["source"].get("dataset") in DATASETS, f"unknown source dataset {note['source'].get('dataset')!r}")
    _require(isinstance(note["note_text"], str) and note["note_text"].strip() != "", "note_text is empty")
    claim = note["submitted_claim"]
    _require(claim.get("em_level") in EM_CODES, f"submitted em_level {claim.get('em_level')!r} not in {EM_CODES}")
    _check_codes(claim.get("icd10_codes"), "submitted icd10_codes")
    _require(len(claim["icd10_codes"]) >= 1, "submitted claim has no diagnosis codes")


def validate_label(label: dict[str, Any], note: dict[str, Any] | None = None) -> None:
    """Raise ValidationError if a labels.jsonl record is malformed.

    If the matching note is given, also check that the issues are consistent
    with the difference between the submitted claim and the gold answer.
    """
    for key in ("note_id", "schema_version", "correct_em_level", "supported_icd10", "issues", "mdm"):
        _require(key in label, f"label missing {key!r}")
    _require(label["correct_em_level"] in EM_CODES, f"correct_em_level {label['correct_em_level']!r} not in {EM_CODES}")
    _check_codes(label["supported_icd10"], "supported_icd10")
    _require(len(label["supported_icd10"]) >= 1, "supported_icd10 is empty")

    mdm = label["mdm"]
    for element in ("problems", "data", "risk"):
        _require(mdm.get(element) in MDM_ELEMENT_LEVELS, f"mdm.{element} invalid: {mdm.get(element)!r}")

    issues = label["issues"]
    _require(isinstance(issues, list), "issues must be a list")
    for issue in issues:
        _require(issue.get("type") in IssueType.ALL, f"unknown issue type {issue.get('type')!r}")
        _require(isinstance(issue.get("description"), str) and issue["description"] != "", "issue needs a description")
        if issue["type"] in IssueType.LEVEL_ISSUES:
            _require(issue.get("billed") in EM_CODES and issue.get("expected") in EM_CODES, "level issue needs billed/expected")
            _require(issue["expected"] == label["correct_em_level"], "level issue expected != correct_em_level")
            if issue["type"] == IssueType.EM_LEVEL_TOO_HIGH:
                _require(issue["billed"] > issue["expected"], "too-high issue must bill above expected")
            else:
                _require(issue["billed"] < issue["expected"], "too-low issue must bill below expected")
        else:
            code = issue.get("code")
            _require(isinstance(code, str) and bool(ICD10_RE.match(code)), f"code issue has bad code {code!r}")
            if issue["type"] == IssueType.UNCODED_CHRONIC_CONDITION:
                _require(code in label["supported_icd10"], "uncoded chronic condition must be a supported code")
            else:
                _require(code not in label["supported_icd10"], f"{issue['type']} code must not be a supported code")

    if note is None:
        return

    _require(note["note_id"] == label["note_id"], "note_id mismatch")
    claim = note["submitted_claim"]
    level_mismatch = claim["em_level"] != label["correct_em_level"]
    has_level_issue = any(i["type"] in IssueType.LEVEL_ISSUES for i in issues)
    _require(level_mismatch == has_level_issue, "level issue must exist exactly when billed level differs from gold")
    if has_level_issue:
        billed = next(i["billed"] for i in issues if i["type"] in IssueType.LEVEL_ISSUES)
        _require(billed == claim["em_level"], "level issue 'billed' must match the submitted claim")

    billed_codes, gold_codes = set(claim["icd10_codes"]), set(label["supported_icd10"])
    extra = billed_codes - gold_codes  # billed but not supported
    missing = gold_codes - billed_codes  # supported but not billed
    flagged_extra = {i["code"] for i in issues if i["type"] in (IssueType.UNSUPPORTED_DIAGNOSIS, IssueType.MISSING_REQUIRED_ELEMENT)}
    flagged_missing = {i["code"] for i in issues if i["type"] == IssueType.UNCODED_CHRONIC_CONDITION}
    _require(extra == flagged_extra, f"billed-but-unsupported codes {extra} != flagged {flagged_extra}")
    _require(missing == flagged_missing, f"supported-but-unbilled codes {missing} != flagged {flagged_missing}")
