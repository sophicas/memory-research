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


def test_failed_cell_partner_diagnostics_separate_new_mapping_from_exclusions():
    from scripts.review_japan import explain

    row = dict(month="2017-02", flow="export", reporter="JP", source_id="trade_jp_estat",
               native_code="847150000", partner_name="107_モンゴル", partner_native="107", amount=9000)
    unknown = dict(row, partner_name="999_Unknown territory", partner_native="999", amount=1000)
    rows = [row, unknown, dict(row, flow="import"), dict(row, native_code="847180000"),
            dict(unknown, month="2017-03")]
    key = ("2017-02", "export", "847150")
    assert explain(rows, key, 9000, 10000) == dict(
        mapped_matches_archive=True, all_rows_match_world=True,
        excluded=[dict(code="999", label="999_Unknown territory", rows=1)])
    assert not explain(rows, key, 7000, 12000)["mapped_matches_archive"]
    assert not explain(rows, key, 7000, 12000)["all_rows_match_world"]
