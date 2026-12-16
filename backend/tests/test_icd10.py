"""Saved ICD-10-CM descriptions: coverage, lookup, and the frozen table."""

from margin.data import icd10
from margin.data.datasets import load_dataset


def test_every_code_billed_in_the_stress_set_has_a_description():
    billed = {c for note, _ in load_dataset("stress") for c in note["submitted_claim"]["icd10_codes"]}
    assert billed and all(icd10.describe(c) for c in billed)


def test_lookup_returns_the_official_text_or_none():
    assert icd10.describe("J30.2") == "Other seasonal allergic rhinitis"
    assert icd10.describe("ZZZ.99") is None


def test_table_is_frozen():
    # agent-v3d puts these descriptions in its prompt. Changing them changes that prompt:
    # add a new prompt version with its own table instead.
    assert icd10.table_sha256() == "60baa65f2808695ffcf115acf57acd6f6615c89714b1ed4a6f4dc4566cd3df77"
