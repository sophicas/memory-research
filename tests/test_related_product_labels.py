import pytest

from memory_intel.orchestration.national import detail_label, normalize


@pytest.mark.parametrize("hs6,expected", [
    ("852351", "Solid-state storage"),
    ("847330", "Computer parts"),
    ("848620", "Semiconductor equipment"),
    ("848690", "Equipment parts"),
    ("847150", "Processing units"),
    ("847180", "Other computer units"),
])
@pytest.mark.parametrize("reporter,source,suffix", [
    ("JP", "trade_jp_estat", "000"),
    ("US", "trade_us_census", "0000"),
])
def test_related_goods_do_not_inherit_ic_labels(hs6, expected, reporter, source, suffix):
    code = hs6 + suffix
    row = dict(month="2012-01", reporter=reporter, flow="export", valuation="FOB",
               native_code=code, native_label="DRAM", currency="USD", amount=0, source_id=source)
    panel, detail, rex, excluded = normalize([row], {}, resolver=lambda _: "DE")
    assert not rex and not excluded
    assert panel[0]["hs6"] == hs6 and panel[0]["usd"] == 0
    assert detail[0]["label"] == expected
    assert detail[0]["native_label"] == "DRAM"
    for legacy in ("Unspecified ICs", "NAND", "DRAM"):
        assert detail_label(source, "export", code, legacy, row["month"]) == expected
