import pytest

from memory_intel.orchestration.jp_world import parse_values


HEADER = "Exp or Imp,Year,HS,Value-Year,Value-Jan,Value-Feb,Value-Mar\n"


def parse(rows):
    return parse_values((HEADER + rows).encode("utf-8-sig"), 2026, "export", ["854232"], 2)


def test_japan_commodity_totals_use_native_codes_and_published_months_only():
    values = parse("1,2026,'854232',8,0,8,0\n1,2026,'854232921',5,0,5,0\n1,2026,854232911,3,0,3,0\n")
    assert values == {("2026-01", "export", "854232"): 0, ("2026-02", "export", "854232"): 8000}


def test_incomplete_commodity_is_not_zero():
    values = parse("1,2026,854232921,0,,0,0\n1,2026,854232911,3,2,1,0\n")
    assert values == {("2026-02", "export", "854232"): 1000}


@pytest.mark.parametrize("row", [
    "2,2026,854232921,5,2,3,0", "1,2025,854232921,5,2,3,0",
    "1,2026,854232921,6,2,3,0", "1,2026,854232921,5,2,-3,0",
    "1,2026,854232,5,2,3,0", "1,2026,854232921,5,2,3,0\n" * 2,
])
def test_incompatible_or_duplicate_commodity_file(row):
    with pytest.raises(ValueError):
        parse(row)
