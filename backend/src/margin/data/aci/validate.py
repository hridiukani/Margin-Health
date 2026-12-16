"""Check a drafted coding against the official ICD-10-CM list, asking the model once.

Every billed and history-only code is checked in code. A code that isn't in the
official list, or that was drafted with a description that isn't its own, goes back to
the model in a single request per chart, with the code's official description and the
official codes close to it. The model confirms the code, replaces it, or says none fits.

A code is only settled if the model saw its official description. Settled codes store
that description; the model's own wording moves to draft["validation"]. Anything else
(none fits, a code it wasn't shown, no usable answer) stays exactly as drafted, so the
review tool still warns about it. Nothing here marks a coding verified.
"""

from __future__ import annotations

import copy
from typing import Any

from margin.data.icd10cm import RELEASE, close_codes, code_warning, official_codes
from margin.data.schema import normalize_code
from margin.llm.provider import LLMError, Provider, parse_json

VALIDATION_VERSION = "validate-v2"
SECTIONS = ("codes", "history_only")

# validate-v2: history codes no longer need treatment at this visit, and codes may not be
# more specific than the note. The shared ICD10_RULES say the opposite on both, so the
# rules are written out here.
SYSTEM_PROMPT = f"""You are a certified professional outpatient coder (CPC) checking ICD-10-CM codes in a draft coding.

ICD-10-CM coding rules:
- Items marked "billed for this visit": the condition must be assessed, monitored, evaluated, or treated at this visit.
- Items marked "history only": the condition only has to be in the patient's history. Code it even if it was not assessed or treated at this visit. Never reject a history item for that reason.
- Code only to the specificity the note states. If the note does not state a detail such as aura, type, laterality, acuity, depth, or recurrence, choose the unspecified code and say in the reason which detail is not stated. Never infer a detail, and do not swap the note's diagnosis for a different, more specific one.
- Do not code "rule out", "possible", or "suspected" diagnoses; code the documented symptoms instead.
- Do not code signs or symptoms that are integral to a confirmed diagnosis.
- Do not code family history conditions as the patient's own conditions.

Each item below is a drafted code whose diagnosis wording does not match the official ICD-10-CM {RELEASE} list. For each item:
1. Read the note to see what it actually states. The note decides, not the drafted wording.
2. If the drafted code is official and its official description says no more than the note does, return the same code.
3. Otherwise return the code from that item's list whose official description fits the note. Check the body part, side, and type of visit.
4. If no listed code fits, return null. Do not pick a code that is only roughly right, and do not return a code that isn't listed.

Return JSON only, in exactly this shape, with one entry per item:
{{"items": [{{"item": 1, "code": "X00.0 or null", "reason": "under 20 words"}}]}}"""


def flagged(record: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """(section, item) for every code that the official list disagrees with."""
    return [(s, c) for s in SECTIONS for c in record[s] if code_warning(c["code"], c["description"])]


def offered_codes(item: dict[str, Any]) -> dict[str, str]:
    """The codes the model may choose from: close to the drafted code and wording, plus
    a few matching the note's own words, which often name the unspecified code."""
    return {
        **close_codes(item["code"], item["description"]),
        **close_codes(item["code"], item["quote"], neighbours=0, by_wording=5),
    }


def build_user_prompt(note_text: str, items: list[tuple[str, dict[str, Any]]]) -> str:
    parts = [f"Visit note:\n<note>\n{note_text}\n</note>"]
    for i, (section, c) in enumerate(items, 1):
        official = official_codes().get(c["code"])
        kind = "billed for this visit" if section == "codes" else "history only, not addressed at this visit"
        close = "\n".join(f"  {code}: {d}" for code, d in offered_codes(c).items())
        parts.append(
            f"Item {i} ({kind})\n"
            f"Drafted code: {c['code']}\n"
            f"Drafted wording: {c['description']}\n"
            f"Supporting quote: {c['quote']}\n"
            f"Official description of {c['code']}: {official or 'none, this is not a billable code'}\n"
            f"Official codes close to it:\n{close}"
        )
    return "\n\n".join(parts)


def _answers(text: str, count: int) -> dict[int, dict[str, Any]]:
    raw = parse_json(text).get("items")
    answers: dict[int, dict[str, Any]] = {}
    for entry in raw if isinstance(raw, list) else []:
        number = str(entry.get("item")) if isinstance(entry, dict) else ""
        if number.isdigit() and 1 <= int(number) <= count:
            answers.setdefault(int(number), entry)
    return answers


def _decide(item: dict[str, Any], answer: dict[str, Any] | None) -> dict[str, Any]:
    """What happens to one flagged code: confirmed, replaced, or unresolved."""
    drafted = {"from": item["code"], "drafted_description": item["description"]}
    if answer is None:
        return {**drafted, "action": "unresolved", "to": None, "reason": "no usable answer"}
    reason = str(answer.get("reason") or "").strip()
    code = normalize_code(answer.get("code"))
    if code == item["code"] and code in official_codes():
        return {**drafted, "action": "confirmed", "to": code, "reason": reason}
    if code in offered_codes(item):
        return {**drafted, "action": "replaced", "to": code, "reason": reason}
    out = {**drafted, "action": "unresolved", "to": None, "reason": reason}
    if code is not None:
        out["not_offered"] = code  # kept for the reviewer, never applied
    return out


def _drop_duplicates(record: dict[str, Any]) -> list[str]:
    """Two drafted codes can settle on the same one. Keep the first, billed before history."""
    seen: set[str] = set()
    dropped = []
    for section in SECTIONS:
        kept = []
        for c in record[section]:
            if c["code"] in seen:
                dropped.append(c["code"])
            else:
                seen.add(c["code"])
                kept.append(c)
        record[section] = kept
    return dropped


def validate_record(llm: Provider, record: dict[str, Any], note_text: str) -> dict[str, Any]:
    """Return a checked copy of an unverified draft, making at most one request.

    Raises LLMError if the request itself fails, so the chart can be tried again later.
    An answer that can't be read counts as the model's one answer.
    """
    if record["verified"]:
        raise ValueError(f"{record['note_id']} is verified and must not be changed")
    record = copy.deepcopy(record)
    items = flagged(record)
    changes: list[dict[str, Any]] = []
    usage = None
    if items:
        result = llm.complete(SYSTEM_PROMPT, build_user_prompt(note_text, items), json_mode=True,
                              tag=f"{record['note_id']}:validate")
        usage = result.usage_record()
        try:
            answers = _answers(result.text, len(items))
        except LLMError:
            answers = {}
        for i, (section, item) in enumerate(items, 1):
            change = {"section": section, **_decide(item, answers.get(i))}
            changes.append(change)
            if change["to"]:
                item["code"] = change["to"]
                item["description"] = official_codes()[change["to"]]
    for section in SECTIONS:  # wording that differs only in case or spacing
        for c in record[section]:
            if not code_warning(c["code"], c["description"]):
                c["description"] = official_codes()[c["code"]]
    dropped = _drop_duplicates(record)

    draft = record["draft"]
    renamed = {c["from"]: c["to"] for c in changes if c["action"] == "replaced"}
    draft["warnings"] = [
        next((w.replace(f"quote for {old} ", f"quote for {new} ") for old, new in renamed.items() if f"quote for {old} " in w), w)
        for w in draft["warnings"]
    ]
    for section in SECTIONS:
        draft[section] = [c["code"] for c in record[section]]
    draft["validation"] = {
        "version": VALIDATION_VERSION,
        "code_list": RELEASE,
        "changes": changes,
        "dropped_duplicates": dropped,
        "usage": usage,
    }
    return record
