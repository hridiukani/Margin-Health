import pytest

from margin.data.schema import normalize_code
from margin.grounding import normalize_text, quote_in_note

NOTE = "ASSESSMENT AND PLAN\n\nHypertension.\nMedical Reasoning: Blood pressure is elevated today.\n"


@pytest.mark.parametrize(
    "quote",
    [
        "Blood pressure is elevated today.",
        "blood   pressure is\nelevated today.",
        "Medical Reasoning: Blood pressure is elevated today.",
    ],
)
def test_quote_matching_tolerates_whitespace_and_case(quote):
    assert quote_in_note(quote, NOTE)


def test_quote_matching_folds_typographic_punctuation():
    note = "Given that his right knee x-ray was unremarkable, it's \"mild\" -- ok"
    assert quote_in_note("knee x‑ray was unremarkable", note)  # non-breaking hyphen, as gpt-oss writes it
    assert quote_in_note("it’s “mild”", note)
    assert not quote_in_note("knee MRI was unremarkable", note)


@pytest.mark.parametrize("quote", ["", "   ", None, 42])
def test_empty_or_non_string_quotes_never_match(quote):
    assert not quote_in_note(quote, NOTE)


def test_normalize_text():
    assert normalize_text("  X‑Ray  Done… ") == "x-ray done..."


@pytest.mark.parametrize("raw, code", [("i10", "I10"), ("E119", "E11.9"), (" m10.9 ", "M10.9"), ("hypertension", None), (None, None)])
def test_normalize_code(raw, code):
    assert normalize_code(raw) == code
