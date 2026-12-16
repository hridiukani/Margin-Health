"""Official ICD-10-CM descriptions, looked up from a saved table (no network, no model).

icd10_descriptions.json holds the description of each valid code the project uses,
fetched from the NLM Clinical Tables ICD-10-CM service on 2026-12-15
(https://clinicaltables.nlm.nih.gov/apidoc/icd10cm/v3/doc.html). Prompt agent-v3d
shows these descriptions to the model, so the table is frozen: a test pins its hash.
"""

from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path

TABLE = Path(__file__).with_name("icd10_descriptions.json")


@lru_cache(maxsize=1)
def descriptions() -> dict[str, str]:
    return json.loads(TABLE.read_text(encoding="utf-8"))


def describe(code: str) -> str | None:
    """The official description, or None if the code isn't in the table."""
    return descriptions().get(code)


def table_sha256() -> str:
    """Hash of the table's content, independent of file formatting and line endings."""
    return hashlib.sha256(json.dumps(descriptions(), sort_keys=True).encode("utf-8")).hexdigest()
