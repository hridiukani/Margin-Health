"""Check that a quote really comes from a note.

Used for LLM-drafted reference codings and for the review agent's evidence, so
both are held to exactly the same matching rules: whitespace, case, and
typographic punctuation are ignored; everything else must match verbatim.
"""

from __future__ import annotations

import re
from typing import Any

# Models often swap ASCII punctuation for typographic look-alikes when copying text
# (gpt-oss writes "x‑ray" for "x-ray"). Fold them before comparing quotes.
_PUNCT_FOLD = str.maketrans({
    **{c: "-" for c in "‐‑‒–—―−"},
    **{c: "'" for c in "‘’‚′"},
    **{c: '"' for c in "“”„″"},
    " ": " ", " ": " ", " ": " ", "…": "...",
})


def normalize_text(text: str) -> str:
    """Fold typographic punctuation, collapse whitespace, and lowercase."""
    return re.sub(r"\s+", " ", text.translate(_PUNCT_FOLD)).strip().lower()


def quote_in_note(quote: Any, note_text: str) -> bool:
    """True if the quote appears in the note verbatim, ignoring whitespace, case, and typographic punctuation."""
    return isinstance(quote, str) and bool(quote.strip()) and normalize_text(quote) in normalize_text(note_text)
