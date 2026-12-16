"""Data for the demo UI: stress dev charts, saved reviews, the answer key, and eval results.

Everything here reads saved files; nothing calls a model. The agent's review and
the answer key are served separately, so the page never has the gold label until
"Reveal answer key" is pressed.
"""

from __future__ import annotations

import json
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from margin.agent.prompt import text_fingerprint
from margin.data.datasets import REPO_ROOT, load_dataset
from margin.data.jsonl import read_jsonl
from margin.data.mdm import EM_CODES
from margin.data.schema import IssueType
from margin.evals import metrics
from margin.evals.pricing import estimate_cost
from margin.evals.runner import RUNS_DIR, RunStore, code_descriptions, is_current
from margin.grounding import quote_span

DATASET, SPLIT = "stress", "dev"
REPORTS_DIR = REPO_ROOT / "evals" / "results"
BASELINE_PROMPT = "agent-v2"

# What each prompt version changed, for the eval page's version history (see agent/prompt.py).
PROMPT_CHANGES = {
    "agent-v2": ("Baseline review prompt",
                 "AMA 2021 MDM rules and ICD-10 rules; findings quote the note word for word."),
    "agent-v3a": ("Add the problem complexity rubric",
                  "AMA 2021 problem definitions with short examples: one stable chronic illness is low, "
                  "two or more is moderate, an acute uncomplicated illness is low."),
    "agent-v3b": ("Add the data and risk rubrics",
                  "Prescription drug management, including continuing a prescription, is moderate risk. "
                  "Data counts unique tests, with no credit when the note documents none."),
    "agent-v3c": ("Add the history rule",
                  "Conditions found only in the history or the medication list are not uncoded diagnoses."),
    "agent-v3d": ("Describe the billed codes",
                  "Each billed ICD-10 code is listed with its official description, looked up in code."),
}

# What each MDM rating means under the 2021 AMA office-visit table. The agent returns
# only the ratings, so the page explains the level rather than the agent's reasoning.
MDM_MEANING = {
    "problems": {
        "straightforward": "1 self-limited or minor problem",
        "low": "1 stable chronic illness, 1 acute uncomplicated illness, or 2+ minor problems",
        "moderate": "2+ stable chronic illnesses, a worsening chronic illness, or an acute illness with systemic symptoms",
        "high": "a severe exacerbation, or a threat to life or bodily function",
    },
    "data": {
        "straightforward": "minimal or none: 0-1 unique tests ordered or reviewed",
        "low": "limited: 2 unique tests ordered or reviewed",
        "moderate": "3+ unique tests, an independent interpretation, or a discussion with an outside physician",
        "high": "2 of the 3 moderate categories",
    },
    "risk": {
        "straightforward": "minimal risk, e.g. rest, fluids, reassurance",
        "low": "low risk, e.g. over-the-counter drugs",
        "moderate": "moderate risk, e.g. prescription drug management",
        "high": "high risk, e.g. a decision about hospitalization",
    },
}

ISSUE_LABELS = {
    IssueType.EM_LEVEL_TOO_HIGH: "E/M level billed too high",
    IssueType.EM_LEVEL_TOO_LOW: "E/M level billed too low",
    IssueType.UNSUPPORTED_DIAGNOSIS: "Diagnosis not supported by the note",
    IssueType.UNCODED_CHRONIC_CONDITION: "Chronic condition managed but not billed",
    IssueType.MISSING_REQUIRED_ELEMENT: "Billed condition has no assessment or plan",
}


# --- charts ------------------------------------------------------------------


@lru_cache(maxsize=1)
def _pairs() -> dict[str, tuple[dict[str, Any], dict[str, Any]]]:
    return {note["note_id"]: (note, label) for note, label in load_dataset(DATASET, subset=SPLIT)}


@lru_cache(maxsize=1)
def _descriptions() -> dict[str, str]:
    return code_descriptions()


def clear_caches() -> None:
    for f in (_pairs, _descriptions):
        f.cache_clear()


def get_pair(note_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    try:
        return _pairs()[note_id]
    except KeyError:
        raise KeyError(f"{note_id} is not a {DATASET} {SPLIT} chart") from None


def chief_complaint(note_text: str) -> str:
    m = re.search(r"Chief complaint:\s*(.+)", note_text)
    return m.group(1).strip().rstrip(".") if m else ""


def list_charts() -> list[dict[str, Any]]:
    """Dev charts for the picker. has_issue drives the clean / with-errors filter."""
    return [
        {
            "note_id": note_id,
            "chief_complaint": chief_complaint(note["note_text"]),
            "age": note["patient"]["age"],
            "sex": note["patient"]["sex"],
            "has_issue": bool(label["issues"]),
        }
        for note_id, (note, label) in _pairs().items()
    ]


def describe_codes(codes: list[str]) -> list[dict[str, Any]]:
    return [{"code": c, "description": _descriptions().get(c)} for c in codes]


def get_chart(note_id: str) -> dict[str, Any]:
    """The note and the claim as billed. Nothing from the gold label."""
    note, _ = get_pair(note_id)
    claim = note["submitted_claim"]
    return {
        "note_id": note_id,
        "patient": note["patient"],
        "note_text": note["note_text"],
        "claim": {"em_level": claim["em_level"], "icd10": describe_codes(claim["icd10_codes"])},
    }


# --- saved reviews -----------------------------------------------------------


def _saved_runs() -> list[str]:
    return sorted(p.name.removesuffix(".meta.json") for p in RUNS_DIR.glob(f"{DATASET}-*.meta.json"))


def resolve_demo_run(env: dict[str, str] | None = None) -> str | None:
    """DEMO_RUN if set, else the saved stress run with the most up-to-date dev reviews (newest on ties)."""
    env = os.environ if env is None else env
    chosen = (env.get("DEMO_RUN") or "").strip()
    if chosen:
        return chosen
    best, best_key = None, None
    for key in _saved_runs():
        store = RunStore.open_existing(key)
        records = store.load()
        current = sum(is_current(records.get(i), note) for i, (note, _) in _pairs().items())
        created = json.loads(store.meta_path.read_text(encoding="utf-8")).get("created_at", "")
        if best is None or (current, created) > best:
            best, best_key = (current, created), key
    return best_key


def demo_run_info(run_key: str | None) -> dict[str, Any] | None:
    if not run_key:
        return None
    store = RunStore.open_existing(run_key)
    meta = json.loads(store.meta_path.read_text(encoding="utf-8"))
    return {"run_key": run_key, "model": meta["model"], "provider": meta["provider"],
            "prompt_version": meta["prompt_version"], "prompt_fingerprint": meta["prompt_fingerprint"],
            "system_prompt": meta["system_prompt"]}


def prepare_review(review: dict[str, Any], note: dict[str, Any], *, source: str) -> dict[str, Any]:
    """A review shaped for the page: verdict line, findings with quote positions, MDM meanings, footer."""
    findings = []
    for i, f in enumerate(review["findings"]):
        span = quote_span(f.get("evidence"), note["note_text"])
        findings.append({
            "index": i,
            "type": f["type"],
            "type_label": ISSUE_LABELS.get(f["type"], f["type"]),
            "code": f.get("code"),
            "code_description": _descriptions().get(f.get("code") or ""),
            "severity": f["severity"],
            "explanation": f["explanation"],
            "evidence": f.get("evidence") or "",
            "grounding": f["grounding"],  # grounded | ungrounded | not_applicable
            "source": f.get("source", "model"),
            "span": list(span) if span else None,
            "counted": f["grounding"] != "ungrounded",
        })
    counted = [f for f in findings if f["counted"]]
    usage = review.get("usage") or {}
    tokens_in, tokens_out = usage.get("input_tokens") or 0, usage.get("output_tokens") or 0
    billed, recommended = review["submitted_claim"]["em_level"], review["recommended_em_level"]
    return {
        "source": source,
        "verdict": review["verdict"],
        "verdict_text": f"Flag for review, {len(counted)} finding{'s' if len(counted) != 1 else ''}"
        if review["verdict"] == "flag" else "Looks correct",
        "em": {"billed": billed, "agent": recommended,
               "direction": "same" if billed == recommended
               else ("billed higher" if EM_CODES.index(billed) > EM_CODES.index(recommended) else "billed lower")},
        "mdm": [{"element": k, "rating": review["mdm"][k], "meaning": MDM_MEANING[k].get(review["mdm"][k], "")}
                for k in ("problems", "data", "risk")],
        "recommended_icd10": describe_codes(review["recommended_icd10"]),
        "findings": findings,
        "confidence": review.get("confidence"),
        "footer": {
            "model": review["model"],
            "prompt_version": review["prompt_version"],
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "latency_s": usage.get("latency_s"),
            "cost_usd": estimate_cost(review["model"], tokens_in, tokens_out),
        },
    }


def saved_review(note_id: str, run_key: str | None) -> dict[str, Any]:
    """The demo run's saved review of this chart, or why there isn't one."""
    note, _ = get_pair(note_id)
    if not run_key:
        return {"available": False, "reason": "No saved eval run found. Set DEMO_RUN or run an eval first."}
    record = RunStore.open_existing(run_key).load().get(note_id)
    if record is None or record.get("status") != "ok":
        return {"available": False, "reason": "This chart has no saved review in the demo run."}
    if not is_current(record, note):
        return {"available": False, "reason": "The saved review predates a label correction for this chart "
                                              "(its claim changed), so it isn't shown."}
    return {"available": True, "review": prepare_review(record["review"], note, source="saved")}


# --- answer key --------------------------------------------------------------


def answer_key(note_id: str, review: dict[str, Any] | None = None) -> dict[str, Any]:
    """Gold level and injected error, and (given a raw review) where the agent was right or wrong."""
    note, label = get_pair(note_id)
    issues = [{
        "type": i["type"],
        "type_label": ISSUE_LABELS.get(i["type"], i["type"]),
        "code": i.get("code"),
        "code_description": _descriptions().get(i.get("code") or ""),
        "billed": i.get("billed"),
        "expected": i.get("expected"),
        "description": i.get("description", ""),
    } for i in label["issues"]]
    out: dict[str, Any] = {
        "gold_em_level": label["correct_em_level"],
        "gold_mdm": {k: label["mdm"][k] for k in ("problems", "data", "risk")},
        "supported_icd10": describe_codes(label["supported_icd10"]),
        "issues": issues,
        "clean": not issues,
    }
    if review is not None:
        m = metrics.match_chart(review, label)
        matched = {id(f) for f, _ in m["tp"]}
        flagged = bool(metrics.counted_findings(review))
        out["scoring"] = {
            "level_correct": review["recommended_em_level"] == label["correct_em_level"],
            "verdict_correct": flagged == bool(label["issues"]),
            "findings": ["ungrounded" if f["grounding"] == "ungrounded" else
                         ("correct" if id(f) in matched else "false_positive") for f in review["findings"]],
            "missed": [ISSUE_LABELS.get(i["type"], i["type"]) + (f" ({i.get('code')})" if i.get("code") else "")
                       for i in m["fn"]],
        }
    return out


def raw_saved_review(note_id: str, run_key: str | None) -> dict[str, Any] | None:
    note, _ = get_pair(note_id)
    if not run_key:
        return None
    record = RunStore.open_existing(run_key).load().get(note_id)
    return record["review"] if is_current(record, note) else None


# --- eval results ------------------------------------------------------------


def _latest_reports(reports_dir: Path) -> dict[tuple[str, str], dict[str, Any]]:
    """Latest report per (run key, split), for runs that still exist."""
    existing = set(_saved_runs())
    latest: dict[tuple[str, str], dict[str, Any]] = {}
    for path in reports_dir.glob("*.json"):
        try:
            r = json.loads(path.read_text(encoding="utf-8"))
            key, split = r["run"]["run_key"], r["run"].get("split")
        except (KeyError, ValueError):
            continue
        if key not in existing or split not in ("dev", "test") or r["run"]["dataset"] != DATASET:
            continue
        if (key, split) not in latest or r["generated_at"] > latest[(key, split)]["generated_at"]:
            latest[(key, split)] = r
    return latest


def _column(title: str, r: dict[str, Any]) -> dict[str, Any]:
    m, c = r["metrics"], r["charts"]
    flags, lvl, icd, g, u = m["chart_flags"], m["em_level"], m["icd10"], m["grounding"], m["usage"]
    return {
        "title": title,
        "split": r["run"]["split"],
        "model": r["run"]["model"],
        "prompt_version": r["run"]["prompt_version"],
        "prompt_fingerprint": r["run"].get("prompt_fingerprint"),
        "generated_at": r["generated_at"],
        "charts": {"scored": c["scored"], "selected": c["selected"], "stale": c.get("stale", 0)},
        "complete": _complete(r),
        "by_issue_type": {t: {"label": ISSUE_LABELS.get(t, t), "recall": v["recall"], "gold": v["gold"], "tp": v["tp"]}
                          for t, v in m.get("by_issue_type", {}).items()},
        "metrics": {
            "flag_precision": flags["precision"], "flag_recall": flags["recall"], "flag_f1": flags["f1"],
            "clean_flagged": flags["fp"], "clean_charts": flags["clean_charts"],
            "level_accuracy": lvl["accuracy"], "level_correct": lvl["correct"], "level_total": lvl["total"],
            "icd_precision": icd["precision"], "icd_recall": icd["recall"],
            "grounding_rate": g["rate"],
            "tokens_per_chart": u.get("tokens_per_chart"), "latency_p50_s": u.get("latency_p50_s"),
            "cost_per_chart_usd": u.get("cost_per_chart_usd"),
        },
    }


def _complete(r: dict[str, Any]) -> bool:
    c = r["charts"]
    return c["scored"] > 0 and c["failed"] == 0 and c["pending"] == c.get("stale", 0)


def eval_summary(reports_dir: Path | None = None) -> dict[str, Any]:
    """Baseline vs current best on dev, and the best prompt's held-out test result once it exists."""
    latest = _latest_reports(reports_dir or REPORTS_DIR)
    dev = {k: r for (k, split), r in latest.items() if split == "dev"}
    baseline = next((r for r in dev.values() if r["run"]["prompt_version"] == BASELINE_PROMPT), None)
    candidates = [r for r in dev.values() if r["run"]["prompt_version"] != BASELINE_PROMPT and _complete(r)]
    f1 = lambda r: (r["metrics"]["chart_flags"]["f1"] or 0, r["metrics"]["em_level"]["accuracy"] or 0)
    best = max(candidates, key=f1, default=None)
    columns = []
    if baseline:
        columns.append(_column("Baseline (dev)", baseline))
    if best:
        columns.append(_column("Current best (dev)", best))
        test = latest.get((best["run"]["run_key"], "test"))
        if test and test["charts"]["scored"]:
            columns.append(_column("Current best (held-out test)", test))
    history = [{**_column(r["run"]["prompt_version"], r),
                "change": dict(zip(("title", "detail"), PROMPT_CHANGES.get(r["run"]["prompt_version"], ("", ""))))}
               for r in sorted(dev.values(), key=lambda r: r["run"]["prompt_version"])]
    return {
        "columns": columns,
        "history": history,
        "test_pending": bool(best) and not any(c["split"] == "test" for c in columns),
        "note": "Dev charts are used for prompt work; the held-out test split is scored once a prompt is final.",
    }
