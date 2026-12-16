"""Have the LLM draft a reference coding for each ACI-Bench note.

For each note the LLM proposes:
  - the three MDM elements (problems, data, risk), from which we compute the
    E/M level with the same rules as the stress dataset (margin.data.mdm),
  - the ICD-10-CM codes the note supports, each with an exact supporting quote
    and whether the condition is chronic,
  - history-only conditions: in the patient's history but not addressed this
    visit (used later to inject "missing required element" errors).

The codes are then checked against the official ICD-10-CM list, and any that disagree
go back to the LLM once to confirm or replace (margin.data.aci.validate).

Every draft is saved with verified=false. A human then checks it with
`python -m margin.data.aci.review`. Drafting is resumable: notes that already
have a coding are skipped, and verified codings are never overwritten.

Usage:
    uv run python -m margin.data.aci.draft --limit 5
    uv run python -m margin.data.aci.draft --eval-subset     # the fixed 50-chart subset first
    uv run python -m margin.data.aci.draft --validate        # only check existing drafts, no redrafting
    uv run python -m margin.data.aci.draft --recheck D2N169:G43.909   # ask again about one checked code, as first drafted
    uv run python -m margin.data.aci.draft --model openai/gpt-oss-20b --reasoning-effort medium
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from margin.data.aci.source import ACI_DIR, SOURCE_NOTES
from margin.data.aci.subset import load_eval_subset
from margin.data.aci.validate import flagged, recheck_record, validate_record
from margin.coding_rules import ICD10_RULES, MDM_RULES
from margin.data.jsonl import read_jsonl, write_jsonl
from margin.data.mdm import EM_CODE_BY_LEVEL, EM_CODES, MDMLevel, mdm_level
from margin.data.schema import MDM_ELEMENT_LEVELS, normalize_code
from margin.grounding import quote_in_note
from margin.llm.provider import REASONING_EFFORTS, DailyLimitError, LLMError, Provider, complete_json, get_provider

REFERENCE_CODING = ACI_DIR / "reference_coding.jsonl"
PROMPT_VERSION = "draft-v1"
DAILY_TOKEN_LIMIT = 200_000  # Groq free plan, per model
RECHECK_TOKEN_RESERVE = 10_000  # more than any one checking request has used

SYSTEM_PROMPT = (
    """You are a certified professional outpatient coder (CPC) creating a reference coding for an evaluation dataset.

"""
    + MDM_RULES
    + "\n\n"
    + ICD10_RULES
    + "\n- Mark chronic=true for chronic conditions (e.g. hypertension, diabetes, depression, CKD, COPD)."
    + """

For every code give "quote": an EXACT, verbatim, contiguous excerpt copied from the note (ideally from the assessment and plan) that supports it. Keep quotes under 200 characters. Do not paraphrase.

Also list "history_only": conditions in the patient's OWN medical history that the note mentions but that were NOT assessed or managed at this visit, each with an exact quote. Leave it empty if there are none.

Return JSON only, in exactly this shape:
{
  "mdm": {"problems": "...", "data": "...", "risk": "...", "rationale": "one or two sentences"},
  "em_level": "99212|99213|99214|99215",
  "codes": [{"code": "X00.0", "description": "...", "chronic": true, "quote": "..."}],
  "history_only": [{"code": "X00.0", "description": "...", "quote": "..."}]
}"""
)


def build_user_prompt(note_text: str) -> str:
    return f"Visit note:\n<note>\n{note_text}\n</note>"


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
    """Draft one reference coding record (verified=false) and check its codes.

    If the checking request fails, the draft is kept unchecked; --validate picks it up.
    """
    raw, result = complete_json(llm, SYSTEM_PROMPT, build_user_prompt(note["note_text"]), tag=note["note_id"])
    coding = parse_draft(raw, note["note_text"])
    usage = result.usage_record()
    snapshot = {
        "em_level": coding["em_level"],
        "codes": [c["code"] for c in coding["codes"]],
        "history_only": [h["code"] for h in coding["history_only"]],
    }
    record = {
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
    try:
        return validate_record(llm, record, note["note_text"])
    except LLMError:
        return record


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


def validate_all(
    llm: Provider,
    notes: list[dict[str, Any]],
    out_path: Path = REFERENCE_CODING,
    *,
    limit: int | None = None,
    ids: set[str] | None = None,
    log=print,
) -> dict[str, Any]:
    """Check existing drafts whose codes disagree with the official list, saving after each.

    Each draft is asked about once: verified drafts, drafts with nothing flagged, and
    drafts already checked are left alone. Resumable after a daily limit.
    """
    records = read_jsonl(out_path)
    text = {n["note_id"]: n["note_text"] for n in notes}
    todo = [
        i for i, r in enumerate(records)
        if r["note_id"] in text and (not ids or r["note_id"] in ids)
        and not r["verified"] and not r["draft"].get("validation") and flagged(r)
    ][:limit]
    stats: dict[str, Any] = {"to_check": len(todo), "checked": 0, "failed": 0, "tokens": 0}
    for i in todo:
        note_id = records[i]["note_id"]
        try:
            records[i] = validate_record(llm, records[i], text[note_id])
        except DailyLimitError as e:
            stats["stopped"] = "daily_limit"
            log(f"Daily limit reached at {note_id}: {e}")
            break
        except LLMError as e:
            stats["failed"] += 1
            log(f"FAILED {note_id}: {e}")
            continue
        write_jsonl(out_path, records)
        validation = records[i]["draft"]["validation"]
        stats["checked"] += 1
        stats["tokens"] += validation["usage"]["total_tokens"]
        log(f"checked {note_id}: " + ", ".join(
            f"{c['from']} {c['action']}" + (f" by {c['to']}" if c["action"] == "replaced" else "")
            for c in validation["changes"]) + f"; {len(flagged(records[i]))} warning(s) left")
    return stats


def tokens_last_24h(call_log: Path, model: str) -> int:
    """Tokens this project used on `model` in the last 24 hours, from the call log."""
    if not call_log.exists():
        return 0
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    return sum(
        r["total_tokens"] for r in map(json.loads, call_log.read_text(encoding="utf-8").splitlines())
        if r["model"] == model and datetime.fromisoformat(r["time"]) >= since
    )


def recheck_all(
    llm: Provider,
    notes: list[dict[str, Any]],
    targets: dict[str, list[str]],
    out_path: Path = REFERENCE_CODING,
    *,
    token_budget: int | None = None,
    log=print,
) -> dict[str, Any]:
    """Ask again about chosen codes, {note_id: codes as first drafted}, saving after each chart.

    Stops before a chart that might take the run past `token_budget`.
    """
    records = read_jsonl(out_path)
    text = {n["note_id"]: n["note_text"] for n in notes}
    index = {r["note_id"]: i for i, r in enumerate(records)}
    stats: dict[str, Any] = {"to_check": len(targets), "checked": 0, "failed": 0, "tokens": 0}
    for note_id, codes in targets.items():
        if token_budget is not None and stats["tokens"] + RECHECK_TOKEN_RESERVE > token_budget:
            stats["stopped"] = "token_budget"
            log(f"Stopped before {note_id}: too close to the daily token limit.")
            break
        try:
            rec = recheck_record(llm, records[index[note_id]], text[note_id], codes)
        except DailyLimitError as e:
            stats["stopped"] = "daily_limit"
            log(f"Daily limit reached at {note_id}: {e}")
            break
        except LLMError as e:
            stats["failed"] += 1
            log(f"FAILED {note_id}: {e}")
            continue
        records[index[note_id]] = rec
        write_jsonl(out_path, records)
        last = rec["draft"]["validation"]["rechecks"][-1]
        stats["checked"] += 1
        stats["tokens"] += last["usage"]["total_tokens"]
        now = {c["from"]: c["to"] for c in rec["draft"]["validation"]["changes"]}
        log(f"rechecked {note_id}: " + ", ".join(f"{e['from']}: {e['to']} -> {now[e['from']]}" for e in last["earlier"]))
    return stats


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Draft reference codings for ACI-Bench notes with the LLM.")
    parser.add_argument("--limit", type=int, help="draft at most this many notes")
    parser.add_argument("--ids", nargs="*", help="only these note IDs (e.g. D2N001 D2N002)")
    parser.add_argument("--redraft", action="store_true", help="redraft unverified codings that already exist")
    parser.add_argument("--validate", action="store_true", help="check existing drafts against the official code list instead of drafting")
    parser.add_argument("--recheck", nargs="+", metavar="NOTE:CODE", help="ask again about checked codes, named as first drafted")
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
    print(f"{'Checking' if args.validate or args.recheck else 'Drafting'} with {llm.name} / {llm.model}{effort}")
    ids = set(args.ids) if args.ids else None
    if args.eval_subset:
        subset_ids = set(load_eval_subset())
        ids = ids & subset_ids if ids else subset_ids
        notes = [n for n in notes if n["note_id"] in subset_ids]
    if args.recheck:
        targets: dict[str, list[str]] = {}
        for target in args.recheck:
            note_id, code = target.split(":")
            targets.setdefault(note_id, []).append(code)
        used = tokens_last_24h(llm.call_log, llm.model)
        print(f"{used} tokens used in the last 24 hours, {DAILY_TOKEN_LIMIT - used} left of {DAILY_TOKEN_LIMIT}.")
        stats = recheck_all(llm, notes, targets, token_budget=DAILY_TOKEN_LIMIT - used)
        print(f"Rechecked {stats['checked']} of {stats['to_check']} drafts ({stats['failed']} failed), {stats['tokens']} tokens.")
        if stats.get("stopped"):
            sys.exit(2)
        return
    if args.validate:
        stats = validate_all(llm, notes, limit=args.limit, ids=ids)
        print(f"Checked {stats['checked']} of {stats['to_check']} drafts ({stats['failed']} failed), {stats['tokens']} tokens.")
        if stats.get("stopped") == "daily_limit":
            sys.exit(2)
        return
    stats = draft_all(llm, notes, limit=args.limit, ids=ids, redraft=args.redraft)
    print(f"Drafted {stats['drafted']} this run ({stats['failed']} failed, {stats['skipped']} already done). "
          f"{stats['total_with_coding']}/{len(notes)} notes have a coding, {stats['remaining']} remaining.")
    if stats.get("stopped") == "daily_limit":
        print("Stopped: the provider's daily limit is used up. Everything finished is saved; "
              "rerun the same command tomorrow to resume.")
        sys.exit(2)


if __name__ == "__main__":
    main()
