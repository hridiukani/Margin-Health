"""Prompt for the review agent.

Output tokens are the expensive part, so the requested JSON is compact: short
keys, explanations of at most ~15 words, short quotes, and no prose. The model
rates MDM elements; the E/M level is computed by margin.data.mdm, exactly as
for the reference labels.

Every prompt version stays in PROMPTS so older versions can be rerun and
compared. Never edit a released version's text: add a new version instead.
prompt_lock.json records the sha256 of every version an eval run has used; a new
run adds its version, and a test fails if a locked version's text changes.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from margin.coding_rules import ICD10_RULES, MDM_RULES
from margin.data.icd10 import describe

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


# MDM rubrics (agent-v3a and later). Examples deliberately use conditions that are
# not in the stress catalog.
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

DATA_RUBRIC = """How to rate "data" (count only what the note documents):
Count each UNIQUE test ordered, each unique test result reviewed, and each external note reviewed. A test ordered and its result reviewed count once together.
- straightforward: 0 or 1 unique items. If the note documents no tests ordered or reviewed and no external records, data is straightforward. Give no credit for data that is not written in the note.
- low: 2 unique items.
- moderate: 3 or more unique items; OR independent interpretation of a test performed by another physician; OR discussion of management with an external physician.
- high: at least 2 of the three moderate categories.
Example: "Uric acid level reviewed. Ordered renal ultrasound." = 2 unique items = low."""

RISK_RUBRIC = """How to rate "risk" (risk of the patient management decided at this visit):
- straightforward: minimal risk, e.g. rest, fluids, compresses, reassurance.
- low: e.g. over-the-counter drugs, minor procedures without risk factors, physical therapy.
- moderate: PRESCRIPTION DRUG MANAGEMENT, which includes starting, stopping, adjusting, or CONTINUING an existing prescription medication; also a decision on minor surgery with risk factors or elective major surgery without them, or care significantly limited by social determinants of health.
- high: drug therapy requiring intensive monitoring for toxicity, a decision regarding hospitalization, emergency or major surgery with risk factors, or de-escalation of care.
Examples: "Continue allopurinol 300 mg daily." = prescription drug management = moderate. "OTC antacids as needed." = low."""

HISTORY_RULE = """Conditions that appear only in history or the medication list:
A condition that appears only in the past medical history, or is only implied by a drug on the medication list, is NOT an uncoded_chronic_condition. Do not report it and do not add it to icd10. Report uncoded_chronic_condition only when the assessment or plan evaluates, monitors, or treats the condition at this visit and its code is not billed.
Examples:
- Past medical history lists gout and the medications list allopurinol, but the assessment and plan do not mention gout = no finding.
- The assessment says "Gout, no flares. Continue allopurinol." and gout is not billed = uncoded_chronic_condition."""

CLAIM_DESCRIPTIONS_NOTE = "Each billed ICD-10-CM code in the submitted claim is listed with its official description."

PROMPTS: dict[str, str] = {
    "agent-v2": _assemble(),
    # Problem complexity rubric only (first used as "agent-v3", fingerprint 0f3c05ee).
    "agent-v3a": _assemble(PROBLEMS_RUBRIC),
    # Adds the data and risk rubrics (first used as "agent-v3", fingerprint 9269076e).
    "agent-v3b": _assemble(PROBLEMS_RUBRIC, DATA_RUBRIC, RISK_RUBRIC),
    # agent-v3b plus the rule for conditions found only in history or the medication list.
    "agent-v3c": _assemble(PROBLEMS_RUBRIC, DATA_RUBRIC, RISK_RUBRIC, HISTORY_RULE),
    # agent-v3c plus the billed codes' descriptions, looked up in code (see build_user_prompt).
    "agent-v3d": _assemble(PROBLEMS_RUBRIC, DATA_RUBRIC, RISK_RUBRIC, HISTORY_RULE, CLAIM_DESCRIPTIONS_NOTE),
}
# Versions whose user prompt lists each billed code with its description.
DESCRIBED_CLAIM_VERSIONS = frozenset({"agent-v3d"})
DEFAULT_PROMPT_VERSION = "agent-v2"

# Back-compat aliases for the default version.
PROMPT_VERSION = DEFAULT_PROMPT_VERSION
SYSTEM_PROMPT = PROMPTS[DEFAULT_PROMPT_VERSION]


def get_prompt(version: str | None = None) -> str:
    version = version or DEFAULT_PROMPT_VERSION
    if version not in PROMPTS:
        raise ValueError(f"unknown prompt version {version!r}; choose from {sorted(PROMPTS)}")
    return PROMPTS[version]


def text_fingerprint(text: str) -> str:
    """Short hash of a system prompt's exact text."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]


def prompt_fingerprint(version: str | None = None) -> str:
    """Short hash of a version's system prompt, so results always name the exact text used."""
    return text_fingerprint(get_prompt(version))


def build_user_prompt(note: dict[str, Any], version: str | None = None) -> str:
    """Only the note text and the submitted claim; never anything from the gold label.

    For DESCRIBED_CLAIM_VERSIONS each billed code carries its official description,
    looked up from a saved table, so a chart still takes one model request.
    """
    claim = note["submitted_claim"]
    text = f"<note>\n{note['note_text'].strip()}\n</note>\n"
    if (version or DEFAULT_PROMPT_VERSION) not in DESCRIBED_CLAIM_VERSIONS:
        return text + f"Submitted claim: E/M {claim['em_level']}; ICD-10-CM {', '.join(claim['icd10_codes'])}"
    codes = "\n".join(f"- {c}: {describe(c) or '(description not available)'}" for c in claim["icd10_codes"])
    return text + f"Submitted claim: E/M {claim['em_level']}\nICD-10-CM codes billed:\n{codes}"


# --- versions used by eval runs ----------------------------------------------

PROMPT_LOCK = Path(__file__).with_name("prompt_lock.json")


def text_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_lock(path: Path | None = None) -> dict[str, str]:
    path = path or PROMPT_LOCK
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def record_use(version: str, text: str, path: Path | None = None) -> None:
    """Lock a version's text when a run first uses it; refuse if a locked version's text changed."""
    path = path or PROMPT_LOCK
    lock = load_lock(path)
    digest = text_sha256(text)
    if version in lock:
        if lock[version] != digest:
            raise ValueError(f"prompt {version!r} was used by an eval run with different text "
                             f"(locked {lock[version][:8]}, now {digest[:8]}); add a new version instead")
        return
    lock[version] = digest
    path.write_text(json.dumps(dict(sorted(lock.items())), indent=2) + "\n", encoding="utf-8", newline="\n")

