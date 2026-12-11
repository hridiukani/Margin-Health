"""Prompt for the review agent.

Output tokens are the expensive part, so the requested JSON is compact: short
keys, explanations of at most ~15 words, short quotes, and no prose. The model
rates MDM elements; the E/M level is computed by margin.data.mdm, exactly as
for the reference labels.
"""

from __future__ import annotations

from typing import Any

from margin.coding_rules import ICD10_RULES, MDM_RULES

PROMPT_VERSION = "agent-v2"

SYSTEM_PROMPT = (
    """You are an outpatient coding auditor. Review the SUBMITTED CLAIM against the VISIT NOTE.

"""
    + MDM_RULES
    + "\n\n"
    + ICD10_RULES
    + """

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
)


def build_user_prompt(note: dict[str, Any]) -> str:
    """Only the note text and the submitted claim; never anything from the gold label."""
    claim = note["submitted_claim"]
    return (
        f"<note>\n{note['note_text'].strip()}\n</note>\n"
        f"Submitted claim: E/M {claim['em_level']}; ICD-10-CM {', '.join(claim['icd10_codes'])}"
    )
