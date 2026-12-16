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
import sys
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
