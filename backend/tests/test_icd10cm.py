"""The full official code list and the warnings built on it."""

from margin.data.icd10 import descriptions
from margin.data.icd10cm import build, code_warning, official_codes


def test_list_is_complete_and_dotted():
    codes = official_codes()
    assert len(codes) == 74879
    assert codes["I10"] == "Essential (primary) hypertension"
    assert codes["E11.9"] == "Type 2 diabetes mellitus without complications"


def test_list_agrees_with_the_frozen_prompt_table():
    assert {c: official_codes().get(c) for c in descriptions()} == descriptions()


def test_unknown_or_unbillable_code_warns():
    assert "R51 is not in the official" in code_warning("R51", "Headache")  # needs R51.0 or R51.9


def test_wrong_description_warns_with_the_official_one():
    assert "Ectopic kidney" in code_warning("Q63.2", "Renal hypoplasia")


def test_matching_description_ignores_case_and_spacing():
    assert code_warning("I10", "essential  (primary) Hypertension ") is None


def test_build_reads_the_cms_format(tmp_path):
    import gzip

    source, target = tmp_path / "codes.txt", tmp_path / "out.gz"
    source.write_text("I10    Essential (primary) hypertension\nS83511ASprain of ACL\n", encoding="utf-8")
    assert build(source, target) == 2
    assert gzip.decompress(target.read_bytes()).decode() == "I10\tEssential (primary) hypertension\nS83.511A\tSprain of ACL"
