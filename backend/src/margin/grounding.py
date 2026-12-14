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


def _normalized_with_offsets(text: str) -> tuple[str, list[int]]:
    """normalize_text(text), plus the index in `text` of every normalized character."""
    out: list[str] = []
    offsets: list[int] = []
    in_space = True  # drops leading whitespace, like .strip()
    for i, ch in enumerate(text):
        for folded in ch.translate(_PUNCT_FOLD):
            if re.match(r"\s", folded):
                if not in_space:
                    out.append(" ")
                    offsets.append(i)
                in_space = True
                continue
            for c in folded.lower():
                out.append(c)
                offsets.append(i)
            in_space = False
    while out and out[-1] == " ":  # trailing whitespace, like .strip()
        out.pop()
        offsets.pop()
    return "".join(out), offsets


def quote_span(quote: Any, note_text: str) -> tuple[int, int] | None:
    """(start, end) of the quote in the original note text under the quote_in_note rules, or None."""
    if not isinstance(quote, str) or not quote.strip():
        return None
    needle = normalize_text(quote)
    haystack, offsets = _normalized_with_offsets(note_text)
    pos = haystack.find(needle)
    if pos < 0:
        return None
    return offsets[pos], offsets[pos + len(needle) - 1] + 1
