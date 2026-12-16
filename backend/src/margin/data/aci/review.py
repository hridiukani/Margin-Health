"""Review LLM-drafted reference codings one note at a time.

Shows the note and its draft coding, then lets you verify it or fix it:
change the MDM elements (which set the E/M level), add or delete codes, edit
quotes, toggle chronic, and edit history-only conditions. Every change is
saved immediately; `v` marks the coding verified.

`!!` marks a code that isn't in the official ICD-10-CM list, or a description that
isn't the code's official one. It is a prompt to look, and doesn't block verifying.
`~~` shows what the drafting check did with a code it questioned (margin.data.aci.validate).

Usage:
    uv run python -m margin.data.aci.review           # next unverified notes
    uv run python -m margin.data.aci.review --id D2N005
    uv run python -m margin.data.aci.review --eval-subset
"""

from __future__ import annotations

import argparse
import sys
import textwrap
from pathlib import Path
from typing import Any, Callable

from margin.data.aci.draft import REFERENCE_CODING
from margin.data.icd10cm import code_warning
from margin.data.schema import normalize_code
from margin.grounding import quote_in_note
from margin.data.aci.source import SOURCE_NOTES
from margin.data.aci.subset import load_eval_subset
from margin.data.jsonl import read_jsonl, write_jsonl
from margin.data.mdm import EM_CODE_BY_LEVEL, MDMLevel, mdm_level

LEVEL_SHORTCUTS = {"s": "straightforward", "l": "low", "m": "moderate", "h": "high"}

MENU = """
  [v] verify   [l] set MDM/level   [a] add code   [d] delete code   [q] edit quote   [c] toggle chronic
  [h] add history-only   [x] remove history-only   [p] print note again   [n] next   [s] save & quit"""


class QuitReview(Exception):
    pass


class Reviewer:
    def __init__(
        self,
        notes: list[dict[str, Any]],
        records: list[dict[str, Any]],
        path: Path = REFERENCE_CODING,
        *,
        ask: Callable[[str], str] = input,
        say: Callable[[str], None] = print,
    ):
        self.notes = {n["note_id"]: n for n in notes}
        self.records = records
        self.path = path
        self.ask = ask
        self.say = say

    # --- persistence ----------------------------------------------------

    def save(self) -> None:
        write_jsonl(self.path, self.records)

    def _log(self, rec: dict[str, Any], change: dict[str, Any]) -> None:
        rec.setdefault("review", None)
        if rec["review"] is None:
            rec["review"] = {"changes": []}
        rec["review"]["changes"].append(change)
        self.save()

    # --- display --------------------------------------------------------

    def show_note(self, rec: dict[str, Any]) -> None:
        note = self.notes[rec["note_id"]]
        src = note.get("source", {})
        done = sum(r["verified"] for r in self.records)
        self.say("=" * 100)
        self.say(f"{rec['note_id']}  (split {src.get('split', '?')}, subset {src.get('subset', '?')})"
                 f"   verified {done}/{len(self.records)}")
        self.say("=" * 100)
        self.say(note["note_text"].rstrip())

    def show_coding(self, rec: dict[str, Any]) -> None:
        m = rec["mdm"]
        self.say("-" * 100)
        self.say(f"E/M LEVEL: {rec['em_level']}   (problems {m['problems']}, data {m['data']}, risk {m['risk']})")
        if m.get("rationale"):
            self.say(textwrap.fill(f"Rationale: {m['rationale']}", 100, subsequent_indent="  "))
        self.say("CODES:")
        for i, c in enumerate(rec["codes"], 1):
            flag = "ok " if c["quote_found"] else "?? "
            chronic = " [chronic]" if c.get("chronic") else ""
            self.say(f"  {i}. {c['code']}  {c['description']}{chronic}")
            self.say(f"       {flag}\"{c['quote']}\"")
            self._warn(rec, c)
        self.say("HISTORY ONLY (mentioned, not addressed):")
        if not rec["history_only"]:
            self.say("  (none)")
        for i, h in enumerate(rec["history_only"], 1):
            flag = "ok " if h["quote_found"] else "?? "
            self.say(f"  {i}. {h['code']}  {h['description']}")
            self.say(f"       {flag}\"{h['quote']}\"")
            self._warn(rec, h)
        warnings = (rec.get("draft") or {}).get("warnings") or []
        if warnings and rec.get("review") is None:
            self.say("DRAFT WARNINGS: " + "; ".join(warnings))
        self.say("('??' = quote not found verbatim in the note)")

    def _warn(self, rec: dict[str, Any], item: dict[str, Any]) -> None:
        """Flag a code that isn't official, or a description that isn't that code's, and
        show what the drafting check did (its stored description hides the first draft)."""
        warning = code_warning(item["code"], item["description"])
        if warning:
            self.say(f"       !! {warning}")
        validation = (rec.get("draft") or {}).get("validation") or {}
        for c in validation.get("changes", []):
            if item["code"] != (c["to"] or c["from"]):
                continue
            first = f"first drafted as {c['from']} \"{c['drafted_description']}\""
            if c["action"] == "unresolved":
                first = "the model found no fitting code" + (f", suggested {c['not_offered']}" if c.get("not_offered") else "")
            self.say(f"       ~~ {c['action']}: {first}" + (f" ({c['reason']})" if c["reason"] else ""))

    # --- prompts --------------------------------------------------------

    def _prompt(self, text: str) -> str:
        value = self.ask(text).strip()
        if value.lower() in ("!quit", "!q"):
            raise QuitReview
        return value

    def _pick(self, items: list[Any], what: str) -> int | None:
        if not items:
            self.say(f"No {what} to choose from.")
            return None
        raw = self._prompt(f"Which {what} number? ")
        if raw.isdigit() and 1 <= int(raw) <= len(items):
            return int(raw) - 1
        self.say("Not a valid number.")
        return None

    def _code(self) -> str | None:
        code = normalize_code(self._prompt("ICD-10-CM code: "))
        if code is None:
            self.say("That is not a valid ICD-10-CM code.")
        return code

    def _quote(self, note_text: str) -> tuple[str, bool] | None:
        quote = self._prompt("Exact supporting quote from the note: ")
        found = quote_in_note(quote, note_text)
        if not found and self._prompt("Quote not found in the note. Keep it anyway? [y/N] ").lower() != "y":
            return None
        return quote, found

    def _mdm_level(self, element: str, current: str) -> str | None:
        raw = self._prompt(f"  {element} [s/l/m/h, enter keeps {current}]: ").lower()
        if raw == "":
            return current
        value = LEVEL_SHORTCUTS.get(raw, raw)
        if value not in LEVEL_SHORTCUTS.values():
            self.say("  Use s, l, m, or h.")
            return None
        return value

    # --- actions ----------------------------------------------------------

    def set_mdm(self, rec: dict[str, Any]) -> None:
        new = {}
        for element in ("problems", "data", "risk"):
            value = self._mdm_level(element, rec["mdm"][element])
            if value is None:
                return
            new[element] = value
        level = EM_CODE_BY_LEVEL[mdm_level(*(MDMLevel[new[e].upper()] for e in ("problems", "data", "risk")))]
        old = rec["em_level"]
        rec["mdm"].update(new)
        rec["em_level"] = level
        self._log(rec, {"action": "set_mdm", "mdm": new, "from": old, "to": level})
        self.say(f"E/M level is now {level}.")

    def add_code(self, rec: dict[str, Any]) -> None:
        code = self._code()
        if code is None:
            return
        if any(c["code"] == code for c in rec["codes"]):
            self.say(f"{code} is already coded.")
            return
        description = self._prompt("Description: ")
        chronic = self._prompt("Chronic condition? [y/N] ").lower() == "y"
        q = self._quote(self.notes[rec["note_id"]]["note_text"])
        if q is None:
            return
        rec["codes"].append({"code": code, "description": description, "chronic": chronic, "quote": q[0], "quote_found": q[1]})
        rec["history_only"] = [h for h in rec["history_only"] if h["code"] != code]
        self._log(rec, {"action": "add_code", "code": code})

    def delete_code(self, rec: dict[str, Any]) -> None:
        i = self._pick(rec["codes"], "code")
        if i is None:
            return
        removed = rec["codes"].pop(i)
        self._log(rec, {"action": "delete_code", "code": removed["code"]})

    def edit_quote(self, rec: dict[str, Any]) -> None:
        i = self._pick(rec["codes"], "code")
        if i is None:
            return
        q = self._quote(self.notes[rec["note_id"]]["note_text"])
        if q is None:
            return
        rec["codes"][i]["quote"], rec["codes"][i]["quote_found"] = q
        self._log(rec, {"action": "edit_quote", "code": rec["codes"][i]["code"]})

    def toggle_chronic(self, rec: dict[str, Any]) -> None:
        i = self._pick(rec["codes"], "code")
        if i is None:
            return
        rec["codes"][i]["chronic"] = not rec["codes"][i].get("chronic", False)
        self._log(rec, {"action": "toggle_chronic", "code": rec["codes"][i]["code"], "chronic": rec["codes"][i]["chronic"]})

    def add_history(self, rec: dict[str, Any]) -> None:
        code = self._code()
        if code is None:
            return
        if any(c["code"] == code for c in rec["codes"] + rec["history_only"]):
            self.say(f"{code} is already listed.")
            return
        description = self._prompt("Description: ")
        q = self._quote(self.notes[rec["note_id"]]["note_text"])
        if q is None:
            return
        rec["history_only"].append({"code": code, "description": description, "quote": q[0], "quote_found": q[1]})
        self._log(rec, {"action": "add_history_only", "code": code})

    def remove_history(self, rec: dict[str, Any]) -> None:
        i = self._pick(rec["history_only"], "history-only condition")
        if i is None:
            return
        removed = rec["history_only"].pop(i)
        self._log(rec, {"action": "remove_history_only", "code": removed["code"]})

    def verify(self, rec: dict[str, Any]) -> bool:
        if not rec["codes"]:
            self.say("A verified coding needs at least one diagnosis code.")
            return False
        rec["verified"] = True
        if rec.get("review") is None:
            rec["review"] = {"changes": []}
        rec["review"]["edited"] = bool(rec["review"]["changes"])
        self.save()
        self.say(f"{rec['note_id']} verified.")
        return True

    # --- loop -------------------------------------------------------------

    def review(self, rec: dict[str, Any]) -> None:
        """Review one record until it is verified or skipped."""
        actions = {
            "l": self.set_mdm, "a": self.add_code, "d": self.delete_code, "q": self.edit_quote,
            "c": self.toggle_chronic, "h": self.add_history, "x": self.remove_history,
        }
        self.show_note(rec)
        self.show_coding(rec)
        while True:
            self.say(MENU)
            choice = self._prompt("> ").lower()
            if choice == "v":
                if self.verify(rec):
                    return
            elif choice == "n":
                return
            elif choice == "s":
                raise QuitReview
            elif choice == "p":
                self.show_note(rec)
                self.show_coding(rec)
            elif choice in actions:
                actions[choice](rec)
                self.show_coding(rec)
            else:
                self.say("Unknown choice.")

    def run(self, note_id: str | None = None, only: set[str] | None = None) -> None:
        """Review one note, or every unverified note (optionally only IDs in `only`)."""
        if note_id:
            queue = [r for r in self.records if r["note_id"] == note_id]
            if not queue:
                self.say(f"No draft coding for {note_id}.")
                return
        else:
            queue = [r for r in self.records if not r["verified"] and (only is None or r["note_id"] in only)]
            if not queue:
                self.say("Nothing to review: every drafted coding is verified.")
                return
        try:
            for rec in queue:
                self.review(rec)
        except (QuitReview, EOFError, KeyboardInterrupt):
            pass
        self.save()
        self.say(f"Saved. {sum(r['verified'] for r in self.records)}/{len(self.records)} codings verified.")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Review and verify ACI-Bench reference codings.")
    parser.add_argument("--id", help="review one note (verified or not)")
    parser.add_argument("--eval-subset", action="store_true", help="only the fixed 50-chart eval subset")
    args = parser.parse_args(argv)
    if not REFERENCE_CODING.exists():
        sys.exit("No drafts yet. Run: uv run python -m margin.data.aci.draft")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # notes contain bullets; Windows consoles default to cp1252
    only = set(load_eval_subset()) if args.eval_subset else None
    Reviewer(read_jsonl(SOURCE_NOTES), read_jsonl(REFERENCE_CODING)).run(args.id, only)


if __name__ == "__main__":
    main()
