"""Run the review agent over a dataset, saving each chart's result as it finishes.

Results for a run live in results/evals/runs/<run_key>.jsonl (gitignored). The
run key is dataset + subset + model + prompt version + a hash of the prompt
text, so any prompt wording change starts a new run, and rerunning the same
command resumes: finished charts are skipped and failed ones are retried. A
daily-limit stop ends the run cleanly; the next day the same command continues.

Each agent call is tagged "eval:<run_uid>:<note_id>" in the LLM call log
(results/llm_calls.jsonl), which is where tokens and latency are read from.
The agent only ever receives the note; gold labels stay in the runner.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from margin.agent import prompt as prompts
from margin.agent.prompt import DEFAULT_PROMPT_VERSION, PROMPTS, get_prompt, text_fingerprint
from margin.agent.review import AgentOutputError, review_note
from margin.data.datasets import REPO_ROOT, load_dataset
from margin.data.jsonl import read_jsonl
from margin.llm.provider import DEFAULT_CALL_LOG, DailyLimitError, LLMError, Provider

RUNS_DIR = REPO_ROOT / "results" / "evals" / "runs"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9.]+", "-", text).strip("-").lower()


@dataclass(frozen=True)
class RunConfig:
    dataset: str
    subset: str | None
    provider: str
    model: str
    prompt_version: str = DEFAULT_PROMPT_VERSION
    # Exact system prompt text; None means the registry's current text for prompt_version.
    system_prompt: str | None = None

    @property
    def prompt_text(self) -> str:
        return self.system_prompt if self.system_prompt is not None else get_prompt(self.prompt_version)

    @property
    def prompt_fingerprint(self) -> str:
        return text_fingerprint(self.prompt_text)

    @property
    def run_key(self) -> str:
        return f"{self.dataset}-{self.subset or 'all'}-{slug(self.model)}-{self.prompt_version}-{self.prompt_fingerprint}"


def select_charts(dataset: str, subset: str | None = None, limit: int | None = None) -> tuple[list, dict[str, int]]:
    """(note, label) pairs to evaluate. ACI keeps only charts with a verified reference coding."""
    pairs = load_dataset(dataset, subset=subset)
    info = {"in_dataset": len(pairs)}
    if dataset == "aci":
        pairs = [(n, l) for n, l in pairs if (l.get("reference") or {}).get("verified")]
        info["verified"] = len(pairs)
    if limit is not None:
        pairs = pairs[:limit]
    info["selected"] = len(pairs)
    return pairs, info


def note_digest(note: dict[str, Any]) -> str:
    """Hash of what the agent sees (note text and submitted claim)."""
    seen = json.dumps({"text": note["note_text"], "claim": note["submitted_claim"]}, sort_keys=True)
    return hashlib.sha256(seen.encode("utf-8")).hexdigest()[:12]


def is_current(record: dict[str, Any] | None, note: dict[str, Any]) -> bool:
    """True if a successful saved result was made from this exact note and claim.

    Older records have no digest; for those the review's saved claim must match.
    """
    if not record or record.get("status") != "ok":
        return False
    if "note_digest" in record:
        return record["note_digest"] == note_digest(note)
    return record["review"].get("submitted_claim") == note["submitted_claim"]


def _with_prompt_text(meta: dict[str, Any], meta_path: Path) -> dict[str, Any]:
    """Check a run's saved prompt text against its fingerprint.

    Runs made before the text was saved get it from the registry, but only if the
    registry text still hashes to the run's recorded fingerprint.
    """
    text = meta.get("system_prompt")
    if text is None:
        version = meta["prompt_version"]
        registry = PROMPTS.get(version)
        if registry is None or text_fingerprint(registry) != meta.get("prompt_fingerprint"):
            raise ValueError(f"run {meta['run_key']!r} has no saved prompt text, and the registry has no "
                             f"{version!r} text with fingerprint {meta.get('prompt_fingerprint')!r}")
        meta["system_prompt"] = registry
        meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    elif text_fingerprint(text) != meta.get("prompt_fingerprint"):
        raise ValueError(f"run {meta['run_key']!r}: saved prompt text does not match its fingerprint")
    return meta


class RunStore:
    """Append-only per-chart results plus run metadata (the run_uid used to tag calls)."""

    def __init__(self, config: RunConfig, runs_dir: Path | None = None):
        self.config = config
        runs_dir = runs_dir or RUNS_DIR
        self.path = runs_dir / f"{config.run_key}.jsonl"
        self.meta_path = runs_dir / f"{config.run_key}.meta.json"

    @classmethod
    def open_existing(cls, run_key: str, runs_dir: Path | None = None) -> "RunStore":
        """Open a saved run by key, e.g. one made with an older wording of a prompt version."""
        runs_dir = runs_dir or RUNS_DIR
        meta_path = runs_dir / f"{run_key}.meta.json"
        if not meta_path.exists():
            raise FileNotFoundError(f"no saved run {run_key!r} in {runs_dir}")
        meta = _with_prompt_text(json.loads(meta_path.read_text(encoding="utf-8")), meta_path)
        store = cls.__new__(cls)
        store.config = RunConfig(**{k: meta[k] for k in ("dataset", "subset", "provider", "model", "prompt_version",
                                                          "system_prompt")})
        store.path, store.meta_path = runs_dir / f"{run_key}.jsonl", meta_path
        return store

    def exists(self) -> bool:
        return self.meta_path.exists()

    def start(self, fresh: bool = False) -> dict[str, Any]:
        """Load or create run metadata. fresh=True archives any previous results first."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if fresh and (self.path.exists() or self.meta_path.exists()):
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            for p in (self.path, self.meta_path):
                if p.exists():
                    p.rename(p.with_name(f"{p.name}.archived-{stamp}"))
        if self.meta_path.exists():
            return _with_prompt_text(json.loads(self.meta_path.read_text(encoding="utf-8")), self.meta_path)
        prompts.record_use(self.config.prompt_version, self.config.prompt_text)  # freezes the version's text
        meta = {"run_key": self.config.run_key, "run_uid": uuid.uuid4().hex[:12], "created_at": _now(),
                **self.config.__dict__, "system_prompt": self.config.prompt_text,
                "prompt_fingerprint": self.config.prompt_fingerprint}
        self.meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
        return meta

    def load(self) -> dict[str, dict[str, Any]]:
        """Latest record per chart."""
        if not self.path.exists():
            return {}
        return {r["note_id"]: r for r in read_jsonl(self.path)}

    def append(self, record: dict[str, Any]) -> None:
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")


def run_eval(
    llm: Provider,
    pairs: list,
    store: RunStore,
    run_uid: str,
    *,
    review_fn: Callable[..., Any] | None = None,
    log: Callable[[str], None] = print,
    system_prompt: str | None = None,
) -> dict[str, Any]:
    """Review every chart not yet done. Returns progress counts and why it stopped.

    system_prompt: the run's saved prompt text (default: the store config's text).
    """
    review_fn = review_fn or review_note
    system_prompt = system_prompt if system_prompt is not None else store.config.prompt_text
    done = store.load()
    status: dict[str, Any] = {"reviewed": 0, "failed": 0, "skipped": 0, "stopped": None}
    for i, (note, _label) in enumerate(pairs, 1):  # the label is never passed to the agent
        note_id = note["note_id"]
        if is_current(done.get(note_id), note):  # a changed note or claim is reviewed again
            status["skipped"] += 1
            continue
        try:
            review = review_fn(llm, note, dataset=store.config.dataset, tag=f"eval:{run_uid}:{note_id}",
                               prompt_version=store.config.prompt_version, system_prompt=system_prompt)
        except DailyLimitError as e:
            status["stopped"] = "daily_limit"
            log(f"[{i}/{len(pairs)}] {note_id}: daily limit reached, stopping ({e})")
            break
        except (AgentOutputError, LLMError) as e:
            store.append({"note_id": note_id, "status": "failed", "error": str(e), "finished_at": _now()})
            status["failed"] += 1
            log(f"[{i}/{len(pairs)}] {note_id}: FAILED {e}")
            continue
        store.append({"note_id": note_id, "status": "ok", "note_digest": note_digest(note),
                      "review": review.model_dump(mode="json"), "finished_at": _now()})
        status["reviewed"] += 1
        log(f"[{i}/{len(pairs)}] {note_id}: {review.verdict} {review.recommended_em_level} "
            f"({len(review.findings)} findings, {review.usage.get('total_tokens', '?')} tokens)")
    return status


def usage_from_call_log(run_uid: str, path: Path = DEFAULT_CALL_LOG) -> dict[str, dict[str, Any]]:
    """Per-chart token, latency, and call totals for one run, from the LLM call log."""
    prefix = f"eval:{run_uid}:"
    per_chart: dict[str, dict[str, Any]] = {}
    if not path.exists():
        return per_chart
    for row in read_jsonl(path):
        tag = row.get("tag") or ""
        if not tag.startswith(prefix):
            continue
        agg = per_chart.setdefault(tag[len(prefix):], {"model": row["model"], "input_tokens": 0, "output_tokens": 0,
                                                        "latency_s": 0.0, "calls": 0})
        agg["input_tokens"] += row.get("input_tokens", 0)
        agg["output_tokens"] += row.get("output_tokens", 0)
        agg["latency_s"] += row.get("latency_s", 0.0)
        agg["calls"] += 1
    return per_chart


def code_descriptions() -> dict[str, str]:
    """Known ICD-10-CM descriptions, for the error analysis."""
    from margin.data.aci.claims import UNSUPPORTED_POOL
    from margin.data.aci.draft import REFERENCE_CODING
    from margin.data.stress.catalog import DESCRIPTIONS

    out = dict(DESCRIPTIONS)
    out.update({code: desc for code, desc, _ in UNSUPPORTED_POOL})
    if REFERENCE_CODING.exists():
        for rec in read_jsonl(REFERENCE_CODING):
            for item in rec["codes"] + rec["history_only"]:
                out.setdefault(item["code"], item["description"])
    return out
