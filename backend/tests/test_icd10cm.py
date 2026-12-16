"""The full official code list and the warnings built on it."""

from margin.data.icd10 import descriptions
from margin.data.icd10cm import build, close_codes, code_warning, official_codes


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


def test_close_codes_include_more_specific_children():
    assert {"M54.50", "M54.51", "M54.59"} <= set(close_codes("M54.5", "Low back pain"))


def test_close_codes_find_the_right_code_in_another_category():
    assert "Q60.5" in close_codes("Q63.2", "Renal hypoplasia")


def test_close_codes_are_official_and_leave_out_the_code_itself():
    close = close_codes("S93.401A", "Sprain of unspecified ligament of left ankle, initial encounter")
    assert "S93.402A" in close and "S93.401A" not in close
    assert close.items() <= official_codes().items()
    assert not [c for c in close if len(c) == 8 and c[7] != "A"]


def test_build_reads_the_cms_format(tmp_path):
    import gzip

    source, target = tmp_path / "codes.txt", tmp_path / "out.gz"
    source.write_text("I10    Essential (primary) hypertension\nS83511ASprain of ACL\n", encoding="utf-8")
    assert build(source, target) == 2
    assert gzip.decompress(target.read_bytes()).decode() == "I10\tEssential (primary) hypertension\nS83.511A\tSprain of ACL"
