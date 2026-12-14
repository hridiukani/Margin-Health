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


# agent-v3: explicit AMA 2021 problem complexity table. Examples deliberately use
# conditions that are not in the stress catalog.
PROBLEMS_RUBRIC = """How to rate "problems" (2021 AMA table; count the problems addressed at this visit):
- straightforward: 1 self-limited or minor problem (runs a definite, transient course).
- low: 2 or more self-limited or minor problems; OR 1 stable chronic illness; OR 1 acute uncomplicated illness or injury; OR 1 stable acute illness.
- moderate: 1 or more chronic illnesses with exacerbation, progression, or treatment side effects; OR 2 or more stable chronic illnesses; OR 1 undiagnosed new problem with uncertain prognosis; OR 1 acute illness with systemic symptoms; OR 1 acute complicated injury.
- high: 1 or more chronic illnesses with severe exacerbation, progression, or treatment side effects; OR 1 acute or chronic illness or injury that threatens life or bodily function.
A chronic illness is expected to last at least a year. "Controlled", "at goal", or "stable" means a STABLE CHRONIC ILLNESS, never a minor problem. An acute uncomplicated illness is a recent short-term problem with low risk of morbidity for which treatment is considered; it is low, not straightforward.
Examples:
- "Gout, no flares this year. Continue allopurinol." = 1 stable chronic illness = low.
- "CKD stage 3, stable. Glaucoma, controlled on latanoprost." = 2 stable chronic illnesses = moderate.
- "Acute otitis externa, uncomplicated. Start ear drops." = 1 acute uncomplicated illness = low."""

PROMPTS: dict[str, str] = {
    "agent-v2": _assemble(),
    "agent-v3": _assemble(PROBLEMS_RUBRIC),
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
