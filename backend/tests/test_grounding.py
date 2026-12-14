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


def test_quote_span_points_at_the_original_text():
    from margin.grounding import quote_span

    note = "PLAN\n  Continue   lisinopril 10 mg\ndaily. Chest x-ray “clear”."
    start, end = quote_span("continue lisinopril 10 mg daily", note)
    assert note[start:end] == "Continue   lisinopril 10 mg\ndaily"
    start, end = quote_span('chest x‑ray "clear"', note)  # typographic folding both ways
    assert note[start:end] == "Chest x-ray “clear”"
    assert quote_span("not in the note", note) is None and quote_span("  ", note) is None


def test_quote_span_agrees_with_quote_in_note_on_every_stress_note():
    from margin.data.datasets import load_dataset
    from margin.grounding import _normalized_with_offsets, normalize_text, quote_span

    for note, _ in load_dataset("stress"):
        text = note["note_text"]
        assert _normalized_with_offsets(text)[0] == normalize_text(text)
        sentence = text.strip().splitlines()[-1]
        span = quote_span(sentence, text)
        assert span is not None and normalize_text(text[span[0]:span[1]]) == normalize_text(sentence)
