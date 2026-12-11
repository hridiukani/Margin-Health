"""Have the LLM draft a reference coding for each ACI-Bench note.

For each note the LLM proposes:
  - the three MDM elements (problems, data, risk), from which we compute the
    E/M level with the same rules as the stress dataset (margin.data.mdm),
  - the ICD-10-CM codes the note supports, each with an exact supporting quote
    and whether the condition is chronic,
  - history-only conditions: in the patient's history but not addressed this
    visit (used later to inject "missing required element" errors).

Every draft is saved with verified=false. A human then checks it with
`python -m margin.data.aci.review`. Drafting is resumable: notes that already
have a coding are skipped, and verified codings are never overwritten.

Usage:
    uv run python -m margin.data.aci.draft --limit 5
    uv run python -m margin.data.aci.draft --eval-subset     # the fixed 50-chart subset first
    uv run python -m margin.data.aci.draft --model openai/gpt-oss-20b --reasoning-effort medium
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any

from margin.data.aci.source import ACI_DIR, SOURCE_NOTES
from margin.data.aci.subset import load_eval_subset
from margin.data.jsonl import read_jsonl, write_jsonl
from margin.data.mdm import EM_CODE_BY_LEVEL, EM_CODES, MDMLevel, mdm_level
from margin.data.schema import ICD10_RE, MDM_ELEMENT_LEVELS
from margin.llm.provider import REASONING_EFFORTS, DailyLimitError, LLMError, Provider, complete_json, get_provider

REFERENCE_CODING = ACI_DIR / "reference_coding.jsonl"
PROMPT_VERSION = "draft-v1"

SYSTEM_PROMPT = """You are a certified professional outpatient coder (CPC) creating a reference coding for an evaluation dataset.

Code the visit note as an ESTABLISHED PATIENT OFFICE VISIT (CPT 99212-99215), leveled by medical decision making (MDM) under the 2021 AMA E/M guidelines. Rate each MDM element as one of: straightforward, low, moderate, high.
- problems: number and complexity of problems addressed at this visit.
- data: amount and complexity of data reviewed and analyzed (tests ordered or reviewed, external notes, independent interpretation, discussion with an external physician).
- risk: risk of complications from patient management (e.g. OTC drugs = low, prescription drug management = moderate, decision regarding hospitalization or major surgery = high).
The visit level is the highest level met by at least two of the three elements.

ICD-10-CM coding rules:
- Code only conditions the note supports as assessed, monitored, evaluated, or treated at this visit.
- Use the most specific code the documentation supports. Do not invent details.
- Do not code "rule out", "possible", or "suspected" diagnoses; code the documented symptoms instead.
- Do not code signs or symptoms that are integral to a confirmed diagnosis.
- Do not code family history conditions as the patient's own conditions.
- Mark chronic=true for chronic conditions (e.g. hypertension, diabetes, depression, CKD, COPD).

For every code give "quote": an EXACT, verbatim, contiguous excerpt copied from the note (ideally from the assessment and plan) that supports it. Keep quotes under 200 characters. Do not paraphrase.

Also list "history_only": conditions in the patient's OWN medical history that the note mentions but that were NOT assessed or managed at this visit, each with an exact quote. Leave it empty if there are none.

Return JSON only, in exactly this shape:
{
  "mdm": {"problems": "...", "data": "...", "risk": "...", "rationale": "one or two sentences"},
  "em_level": "99212|99213|99214|99215",
  "codes": [{"code": "X00.0", "description": "...", "chronic": true, "quote": "..."}],
  "history_only": [{"code": "X00.0", "description": "...", "quote": "..."}]
}"""


def build_user_prompt(note_text: str) -> str:
    return f"Visit note:\n<note>\n{note_text}\n</note>"


def normalize_code(raw: Any) -> str | None:
    """Uppercase and insert the dot if missing (I509 -> I50.9). None if malformed."""
    if not isinstance(raw, str):
        return None
    code = re.sub(r"\s+", "", raw).upper()
    if "." not in code and len(code) > 3:
        code = f"{code[:3]}.{code[3:]}"
    return code if ICD10_RE.match(code) else None


# Models often swap ASCII punctuation for typographic look-alikes when copying text
# (gpt-oss writes "x\u2011ray" for "x-ray"). Fold them before comparing quotes.
_PUNCT_FOLD = str.maketrans({
    **{c: "-" for c in "\u2010\u2011\u2012\u2013\u2014\u2015\u2212"},
    **{c: "'" for c in "\u2018\u2019\u201a\u2032"},
    **{c: '"' for c in "\u201c\u201d\u201e\u2033"},
    "\u00a0": " ", "\u202f": " ", "\u2009": " ", "\u2026": "...",
})


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text.translate(_PUNCT_FOLD)).strip().lower()


def quote_in_note(quote: Any, note_text: str) -> bool:
    """True if the quote appears in the note verbatim, ignoring whitespace, case, and typographic punctuation."""
    return isinstance(quote, str) and bool(quote.strip()) and _squash(quote) in _squash(note_text)


def _items(raw: Any, note_text: str, warnings: list[str], *, with_chronic: bool) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for entry in raw if isinstance(raw, list) else []:
        if not isinstance(entry, dict):
            continue
        code = normalize_code(entry.get("code"))
        if code is None:
            warnings.append(f"dropped malformed code {entry.get('code')!r}")
            continue
        if code in seen:
            continue
        seen.add(code)
        item = {
            "code": code,
            "description": str(entry.get("description", "")).strip(),
            "quote": str(entry.get("quote", "")).strip(),
        }
        if with_chronic:
            item["chronic"] = bool(entry.get("chronic", False))
        item["quote_found"] = quote_in_note(item["quote"], note_text)
        if not item["quote_found"]:
            warnings.append(f"quote for {code} not found verbatim in note")
        items.append(item)
    return items


def _level(value: Any) -> MDMLevel:
    v = str(value).strip().lower()
    if v not in MDM_ELEMENT_LEVELS:
        raise LLMError(f"invalid MDM element level {value!r}")
    return MDMLevel[v.upper()]


def parse_draft(raw: dict[str, Any], note_text: str) -> dict[str, Any]:
    """Validate and normalize the LLM's JSON into a coding (without provenance)."""
    warnings: list[str] = []
    mdm_raw = raw.get("mdm") or {}
    problems, data, risk = (_level(mdm_raw.get(k)) for k in ("problems", "data", "risk"))
    em_level = EM_CODE_BY_LEVEL[mdm_level(problems, data, risk)]
    stated = raw.get("em_level")
    if stated != em_level:
        warnings.append(f"LLM stated {stated!r} but its MDM elements give {em_level}")

    codes = _items(raw.get("codes"), note_text, warnings, with_chronic=True)
    if not codes:
        raise LLMError("draft has no valid ICD-10-CM codes")
    coded = {c["code"] for c in codes}
    history = [h for h in _items(raw.get("history_only"), note_text, warnings, with_chronic=False) if h["code"] not in coded]

    return {
        "em_level": em_level,
        "mdm": {
            "problems": problems.name.lower(),
            "data": data.name.lower(),
            "risk": risk.name.lower(),
            "rationale": str(mdm_raw.get("rationale", "")).strip(),
        },
        "codes": codes,
        "history_only": history,
        "warnings": warnings,
        "stated_em_level": stated if stated in EM_CODES else None,
    }


def draft_note(llm: Provider, note: dict[str, Any]) -> dict[str, Any]:
    """Draft one reference coding record (verified=false)."""
    raw, result = complete_json(llm, SYSTEM_PROMPT, build_user_prompt(note["note_text"]), tag=note["note_id"])
    coding = parse_draft(raw, note["note_text"])
    usage = result.usage_record()
    snapshot = {
        "em_level": coding["em_level"],
        "codes": [c["code"] for c in coding["codes"]],
        "history_only": [h["code"] for h in coding["history_only"]],
    }
    return {
        "note_id": note["note_id"],
        "verified": False,
        "em_level": coding["em_level"],
        "mdm": coding["mdm"],
        "codes": coding["codes"],
        "history_only": coding["history_only"],
        "draft": {
            "provider": usage.pop("provider"),
            "model": usage.pop("model"),  # the model that actually produced this draft
            "reasoning_effort": usage.pop("reasoning_effort"),
            "prompt_version": PROMPT_VERSION,
            "usage": usage,
            "stated_em_level": coding["stated_em_level"],
            "warnings": coding["warnings"],
            **snapshot,
        },
        "review": None,
    }


def draft_all(
    llm: Provider,
    notes: list[dict[str, Any]],
    out_path: Path = REFERENCE_CODING,
    *,
    limit: int | None = None,
    ids: set[str] | None = None,
    redraft: bool = False,
    log=print,
) -> dict[str, int]:
    """Draft codings for notes that need one, saving after each note.

    Stops cleanly on a provider daily limit (stats["stopped"] = "daily_limit");
    everything finished so far is already saved, so rerunning resumes.
    """
    existing = {r["note_id"]: r for r in read_jsonl(out_path)} if out_path.exists() else {}
    order = [n["note_id"] for n in notes]
    stats: dict[str, Any] = {"drafted": 0, "skipped": 0, "failed": 0}

    todo = []
    for note in notes:
        if ids and note["note_id"] not in ids:
            continue
        current = existing.get(note["note_id"])
        if current and (current["verified"] or not redraft):
            stats["skipped"] += 1
            continue
        todo.append(note)
    if limit is not None:
        todo = todo[:limit]

    for note in todo:
        try:
            existing[note["note_id"]] = draft_note(llm, note)
            stats["drafted"] += 1
            log(f"drafted {note['note_id']}: {existing[note['note_id']]['em_level']} "
                f"{[c['code'] for c in existing[note['note_id']]['codes']]}")
        except DailyLimitError as e:
            stats["stopped"] = "daily_limit"
            log(f"Daily limit reached at {note['note_id']}: {e}")
            break
        except Exception as e:  # keep going; one bad response should not stop a 200-note run
            stats["failed"] += 1
            log(f"FAILED {note['note_id']}: {e}")
            continue
        write_jsonl(out_path, [existing[i] for i in order if i in existing])
    stats["total_with_coding"] = sum(1 for i in order if i in existing)
    stats["remaining"] = len(order) - stats["total_with_coding"]
    return stats


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Draft reference codings for ACI-Bench notes with the LLM.")
    parser.add_argument("--limit", type=int, help="draft at most this many notes")
    parser.add_argument("--ids", nargs="*", help="only these note IDs (e.g. D2N001 D2N002)")
    parser.add_argument("--redraft", action="store_true", help="redraft unverified codings that already exist")
    parser.add_argument("--eval-subset", action="store_true", help="only the fixed 50-chart eval subset")
    parser.add_argument("--model", help="override DRAFT_MODEL / LLM_MODEL for this run")
    parser.add_argument("--reasoning-effort", choices=REASONING_EFFORTS, help="gpt-oss reasoning effort (default: low)")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # model output can contain Unicode; Windows consoles default to cp1252

    try:
        llm = get_provider(role="draft", model=args.model, reasoning_effort=args.reasoning_effort)
    except LLMError as e:
        sys.exit(f"error: {e}")
    notes = read_jsonl(SOURCE_NOTES)
    effort = f", reasoning effort {llm.effective_reasoning_effort}" if llm.effective_reasoning_effort else ""
    print(f"Drafting with {llm.name} / {llm.model}{effort}")
    ids = set(args.ids) if args.ids else None
    if args.eval_subset:
        subset_ids = set(load_eval_subset())
        ids = ids & subset_ids if ids else subset_ids
        notes = [n for n in notes if n["note_id"] in subset_ids]
    stats = draft_all(llm, notes, limit=args.limit, ids=ids, redraft=args.redraft)
    print(f"Drafted {stats['drafted']} this run ({stats['failed']} failed, {stats['skipped']} already done). "
          f"{stats['total_with_coding']}/{len(notes)} notes have a coding, {stats['remaining']} remaining.")
    if stats.get("stopped") == "daily_limit":
        print("Stopped: the provider's daily limit is used up. Everything finished is saved; "
              "rerun the same command tomorrow to resume.")
        sys.exit(2)


if __name__ == "__main__":
    main()
