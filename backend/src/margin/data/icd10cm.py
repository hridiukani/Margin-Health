"""The full official ICD-10-CM code list, for checking codes during human review.

icd10cm_2027.tsv.gz holds every billable code and its description from the CMS FY2027
release (in effect from 2026-10-01). US government work, public domain. Source:
https://www.cms.gov/files/zip/2027-code-descriptions-tabular-order.zip

This is separate from icd10.py, whose small table is part of prompt agent-v3d and frozen.

Rebuild from the icd10cm_codes_2027.txt file in that zip:
    uv run python -m margin.data.icd10cm path/to/icd10cm_codes_2027.txt
"""

from __future__ import annotations

import gzip
import math
import re
import sys
from collections import Counter
from functools import lru_cache
from pathlib import Path

RELEASE = "FY2027"
CODE_LIST = Path(__file__).with_name("icd10cm_2027.tsv.gz")


@lru_cache(maxsize=1)
def official_codes() -> dict[str, str]:
    """Every billable code (with its dot) mapped to its official description."""
    lines = gzip.decompress(CODE_LIST.read_bytes()).decode("utf-8").splitlines()
    return dict(line.split("\t", 1) for line in lines)


def _same(a: str, b: str) -> bool:
    return " ".join(a.lower().split()) == " ".join(b.lower().split())


def code_warning(code: str, description: str) -> str | None:
    """Why a code needs a second look, or None if code and description match the list.

    Only case and spacing are ignored, so harmless rewording is reported too.
    """
    official = official_codes().get(code)
    if official is None:
        return f"{code} is not in the official ICD-10-CM {RELEASE} list of billable codes"
    if not _same(description, official):
        return f"description doesn't match; {code} is officially \"{official}\""
    return None


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


@lru_cache(maxsize=1)
def _word_index() -> tuple[dict[str, set[str]], dict[str, float]]:
    """Each code's words, and a weight per word: rare words count for more."""
    words = {code: _words(d) for code, d in official_codes().items()}
    counts = Counter(w for ws in words.values() for w in ws)
    return words, {w: math.log(len(words) / n) for w, n in counts.items()}


def _shared_prefix(a: str, b: str) -> int:
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n


def close_codes(code: str, description: str, *, neighbours: int = 20, by_wording: int = 15) -> dict[str, str]:
    """Official codes close to a drafted one, best first, with their descriptions.

    Two sources: codes in the same three-character category (by shared prefix, then
    wording), and codes anywhere whose official wording is most like `description`.
    The second matters when the drafted category is itself wrong. Injury codes are
    listed only for the drafted encounter type (7th character, "A" if there is none),
    so variants of one injury don't crowd out other codes.
    """
    codes = official_codes()
    words, weight = _word_index()
    wanted = _words(description)

    def similarity(c: str) -> float:
        shared = sum(weight[w] for w in wanted & words[c])
        return shared / math.sqrt(sum(weight[w] for w in words[c]) or 1.0)

    encounter = code[7] if len(code) == 8 else "A"
    usable = [c for c in codes if c != code and (len(c) < 8 or c[7] == encounter)]
    category = [c for c in usable if c[:3] == code[:3]]
    category.sort(key=lambda c: (-_shared_prefix(code, c), -similarity(c), c))
    scored = sorted(((similarity(c), c) for c in usable if wanted & words[c]), key=lambda x: (-x[0], x[1]))
    picked = category[:neighbours] + [c for _, c in scored[:by_wording]]
    return {c: codes[c] for c in dict.fromkeys(picked)}


def build(source: Path, target: Path = CODE_LIST) -> int:
    """Convert the CMS fixed-width file (7-character code, then description)."""
    rows = []
    for line in source.read_text(encoding="utf-8-sig").splitlines():
        if line.strip():
            raw, description = line[:7].strip(), line[7:].strip()
            rows.append(f"{raw[:3]}.{raw[3:]}\t{description}" if len(raw) > 3 else f"{raw}\t{description}")
    target.write_bytes(gzip.compress("\n".join(rows).encode("utf-8"), 9, mtime=0))
    return len(rows)


if __name__ == "__main__":
    print(f"Saved {build(Path(sys.argv[1]))} codes to {CODE_LIST}")
