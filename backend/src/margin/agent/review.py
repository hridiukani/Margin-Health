"""Review one chart: the submitted claim against its note.

The model rates MDM, lists the codes the note supports, and reports findings.
We then:
- compute the recommended E/M level from the MDM ratings with margin.data.mdm
  (the same calculator used for the gold labels),
- reconcile level findings with that level: a level finding that disagrees is
  dropped, and a missing one is derived,
- drop code findings that contradict the claim (an unsupported or missing-element
  code must be billed; an uncoded condition must not be),
- ground every evidence quote against the note with margin.grounding (the same
  matching used for drafts); quotes not found are marked ungrounded and logged,
- set the verdict to "flag" only if at least one finding is not ungrounded.
"""

from __future__ import annotations

import logging
from typing import Any

from pydantic import ValidationError

from margin.agent.prompt import DEFAULT_PROMPT_VERSION, build_user_prompt, get_prompt
from margin.agent.schema import AgentReview, Claim, Finding, LLMFinding, LLMReview, MAX_EXPLANATION_CHARS
from margin.data.mdm import EM_CODE_BY_LEVEL, EM_CODES, MDMLevel, mdm_level
from margin.data.schema import IssueType
from margin.grounding import quote_in_note
from margin.llm.provider import LLMError, Provider, complete_json

logger = logging.getLogger("margin.agent")

# Groq's free plan rejects a Qwen request whose cap exceeds 1000 output tokens/min.
# Real reviews use under 400; a truncated one fails to parse and is recorded as failed.
MAX_OUTPUT_TOKENS = 512


class AgentOutputError(LLMError):
    """The model's output could not be validated as a review."""


def compute_em_level(mdm: dict[str, str]) -> str:
    levels = (MDMLevel[mdm[k].upper()] for k in ("problems", "data", "risk"))
    return EM_CODE_BY_LEVEL[mdm_level(*levels)]


def ground(finding: LLMFinding, note_text: str) -> str:
    """grounded / ungrounded for quoted evidence; not_applicable when no quote is expected.

    No quote is expected for an undocumented diagnosis (absence is the finding) or
    for a level finding, which is checked against our MDM calculator instead.
    A quote that is given must still match the note.
    """
    if not finding.quote and finding.type in (IssueType.UNSUPPORTED_DIAGNOSIS, *IssueType.LEVEL_ISSUES):
        return "not_applicable"
    return "grounded" if quote_in_note(finding.quote, note_text) else "ungrounded"


BILLED_CODE_ISSUES = (IssueType.UNSUPPORTED_DIAGNOSIS, IssueType.MISSING_REQUIRED_ELEMENT)


def claim_conflict(finding: LLMFinding, billed_codes: list[str]) -> str | None:
    """Why a code finding cannot be right given the claim, or None if it is consistent."""
    if finding.type in IssueType.LEVEL_ISSUES:
        return None
    if finding.code is None or finding.code in EM_CODES:
        return "no ICD-10-CM code given"
    if finding.type in BILLED_CODE_ISSUES and finding.code not in billed_codes:
        return f"{finding.code} is not on the claim"
    if finding.type == IssueType.UNCODED_CHRONIC_CONDITION and finding.code in billed_codes:
        return f"{finding.code} is already billed"
    return None


def expected_level_issue(recommended: str, billed: str) -> str | None:
    if recommended == billed:
        return None
    return IssueType.EM_LEVEL_TOO_HIGH if EM_CODES.index(billed) > EM_CODES.index(recommended) else IssueType.EM_LEVEL_TOO_LOW


def review_note(
    llm: Provider,
    note: dict[str, Any],
    *,
    dataset: str | None = None,
    tag: str | None = None,
    prompt_version: str | None = None,
    system_prompt: str | None = None,
) -> AgentReview:
    """Call the model once, then turn its output into a validated review.

    `tag` labels the call in the call log (default: the note ID); evals use it
    to attribute tokens and latency to one run. `prompt_version` picks the
    system prompt (default: DEFAULT_PROMPT_VERSION). `system_prompt` overrides the
    registry text, so a saved run can be resumed with the exact wording it started with.
    """
    version = prompt_version or DEFAULT_PROMPT_VERSION
    system = system_prompt if system_prompt is not None else get_prompt(version)
    raw, result = complete_json(
        llm, system, build_user_prompt(note, version), max_tokens=MAX_OUTPUT_TOKENS, tag=tag or note.get("note_id")
    )
    return build_review(note, raw, result.usage_record(), dataset=dataset, prompt_version=version)


def build_review(
    note: dict[str, Any],
    raw: dict[str, Any],
    usage: dict[str, Any],
    *,
    dataset: str | None = None,
    prompt_version: str = DEFAULT_PROMPT_VERSION,
) -> AgentReview:
    """Validate, ground, and reconcile raw model output. Pure: no LLM call, so saved
    model outputs can be re-processed after the post-processing rules change."""
    note_id = note.get("note_id")
    note_text = note["note_text"]
    claim = Claim.model_validate(note["submitted_claim"])
    usage = dict(usage)
    try:
        parsed = LLMReview.model_validate(raw)
    except ValidationError as e:
        raise AgentOutputError(f"{note_id}: model output failed validation ({e.error_count()} errors): {e}") from e

    mdm = parsed.mdm.model_dump()
    recommended = compute_em_level(mdm)
    expected = expected_level_issue(recommended, claim.em_level)
    warnings: list[str] = []
    findings: list[Finding] = []

    level_reported = False
    for f in parsed.findings:
        if f.type in IssueType.LEVEL_ISSUES:
            if f.type != expected or level_reported:
                warnings.append(f"dropped {f.type}: MDM gives {recommended}, billed {claim.em_level}")
                continue
            level_reported = True
        conflict = claim_conflict(f, claim.icd10_codes)
        if conflict:
            warnings.append(f"dropped {f.type}: {conflict}")
            continue
        grounding = ground(f, note_text)
        if grounding == "ungrounded":
            msg = f"ungrounded {f.type} ({f.code}): quote not found in note: {f.quote!r}"
            warnings.append(msg)
            logger.warning("%s: %s", note_id, msg)
        findings.append(Finding(
            type=f.type, severity=f.severity, code=f.code, explanation=f.why[:MAX_EXPLANATION_CHARS],
            evidence=f.quote, grounding=grounding,
        ))

    if expected and not level_reported:
        m = parsed.mdm
        findings.insert(0, Finding(
            type=expected,
            severity="high" if expected == IssueType.EM_LEVEL_TOO_HIGH else "medium",
            code=claim.em_level,
            explanation=f"MDM {m.problems}/{m.data}/{m.risk} supports {recommended}; billed {claim.em_level}.",
            evidence="",
            grounding="not_applicable",
            source="derived",
        ))

    flagged_codes = {f.code for f in findings if f.code}
    for code in claim.icd10_codes:
        if code not in parsed.icd10 and code not in flagged_codes:
            warnings.append(f"billed {code} is not in the recommended codes but no finding explains it")
    for code in parsed.icd10:
        if code not in claim.icd10_codes and code not in flagged_codes:
            warnings.append(f"recommended {code} is not billed but no finding explains it")

    ungrounded = sum(f.grounding == "ungrounded" for f in findings)
    verdict = "flag" if any(f.grounding != "ungrounded" for f in findings) else "pass"
    return AgentReview(
        note_id=note_id,
        dataset=dataset,
        verdict=verdict,
        model_verdict=parsed.verdict,
        recommended_em_level=recommended,
        recommended_icd10=parsed.icd10,
        mdm=parsed.mdm,
        findings=findings,
        confidence=parsed.confidence,
        ungrounded_findings=ungrounded,
        submitted_claim=claim,
        provider=usage.pop("provider"),
        model=usage.pop("model"),
        prompt_version=prompt_version,
        usage=usage,
        warnings=warnings,
        model_output=raw,
    )
