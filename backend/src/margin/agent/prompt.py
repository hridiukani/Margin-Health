"""Prompt for the review agent.

Output tokens are the expensive part, so the requested JSON is compact: short
keys, explanations of at most ~15 words, short quotes, and no prose. The model
rates MDM elements; the E/M level is computed by margin.data.mdm, exactly as
for the reference labels.

Every prompt version stays in PROMPTS so older versions can be rerun and
compared. Never edit a released version's text: add a new version instead.
"""

from __future__ import annotations

import hashlib
from typing import Any

from margin.coding_rules import ICD10_RULES, MDM_RULES

_HEAD = """You are an outpatient coding auditor. Review the SUBMITTED CLAIM against the VISIT NOTE.

"""

_TAIL = """

Report each problem with the claim as a finding, using exactly one of these types:
- em_level_too_high: billed E/M level is above what the MDM supports.
- em_level_too_low: billed E/M level is below what the MDM supports.
- unsupported_diagnosis: a billed ICD-10-CM code whose condition is not documented anywhere in the note.
- uncoded_chronic_condition: a chronic condition assessed or managed in the note but not billed.
- missing_required_element: a billed code whose condition is mentioned (e.g. only in history) but has no assessment or plan.
A condition listed only in history and NOT billed is not a finding.

Finding fields:
- code: the ICD-10-CM code involved, or the billed E/M code for level findings.
- severity: high (changes payment or compliance risk), medium, or low.
- why: at most 15 words.
- quote: at most 15 words copied EXACTLY from the note as evidence. Use "" for unsupported_diagnosis and level findings.

Report no findings if the claim is correct. Return only this JSON, no other text:
{"mdm":{"problems":"...","data":"...","risk":"..."},"icd10":["codes the note supports"],"findings":[{"type":"...","code":"...","severity":"...","why":"...","quote":"..."}],"verdict":"pass|flag","confidence":0.0}"""


def _assemble(*rubrics: str) -> str:
    """Shared rules, then any version-specific rubrics, then the finding and output instructions."""
    return _HEAD + MDM_RULES + "\n\n" + "".join(r + "\n\n" for r in rubrics) + ICD10_RULES + _TAIL


PROMPTS: dict[str, str] = {
    "agent-v2": _assemble(),
}
DEFAULT_PROMPT_VERSION = "agent-v2"

# Back-compat aliases for the default version.
PROMPT_VERSION = DEFAULT_PROMPT_VERSION
SYSTEM_PROMPT = PROMPTS[DEFAULT_PROMPT_VERSION]


def get_prompt(version: str | None = None) -> str:
    version = version or DEFAULT_PROMPT_VERSION
    if version not in PROMPTS:
        raise ValueError(f"unknown prompt version {version!r}; choose from {sorted(PROMPTS)}")
    return PROMPTS[version]


def prompt_fingerprint(version: str | None = None) -> str:
    """Short hash of a version's system prompt, so results always name the exact text used."""
    return hashlib.sha256(get_prompt(version).encode("utf-8")).hexdigest()[:8]


def build_user_prompt(note: dict[str, Any]) -> str:
    """Only the note text and the submitted claim; never anything from the gold label."""
    claim = note["submitted_claim"]
    return (
        f"<note>\n{note['note_text'].strip()}\n</note>\n"
        f"Submitted claim: E/M {claim['em_level']}; ICD-10-CM {', '.join(claim['icd10_codes'])}"
    )
