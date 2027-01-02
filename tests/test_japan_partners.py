"""Offline weekly Japan partner replacement controls."""
import json
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from scripts import review_japan as review
from scripts import stage_japan_partners as jp
from memory_intel.orchestration.national import normalize


def sample(month="2017-01", count=2, positive=1):
    rates = {(month, "JPY"): 0.0071}
    original, additions, grouped = [], [], []
    for flow, valuation in (("export", "FOB"), ("import", "CIF")):
        for hs in jp.PRODUCTS + jp.PROXIES:
            row = dict(month=month, flow=flow, valuation=valuation, reporter="JP", currency="JPY",
                       source_id="trade_jp_estat", native_code=hs + "921", amount=1000000.,
                       native_label="商品", partner_native="50107", partner_name="107_モンゴル")
            original.append(row)
            if len(additions) < count:
                additions.append(dict(row, partner_native="50548", partner_name="548_レユニオン(仏)",
                                      amount=1000. if len(additions) < positive else 0.))
    grouped.append(dict(original[0], partner_native=jp.GROUP_326[0], partner_name=jp.GROUP_326[1], amount=2000.))
    panel, detail, _, _ = normalize(original, rates)
    stats = dict(partner_version=1, panel=len(panel), detail=len(detail), imports=len(panel)//2,
                 reexports=0, excluded=count+1)
    rows = original + additions + grouped
    worlds = {k: int(sum(r["amount"] for r in v)) for k, v in review.partner_cells(rows).items()}
    reported = [dict(month=month, flow=r["flow"], product=r["native_code"][:6], code="50548",
                     partner="RE", native_code=r["native_code"], yen=int(r["amount"])) for r in additions]
    return [month, rows, rates, pa.Table.from_pylist(panel), pa.Table.from_pylist(detail), stats, worlds, reported]


@pytest.mark.parametrize("fault", ["yen", "duplicate", "missing_zero", "wrong_fx", "no_fx", "world",
                                    "label", "drift", "version", "group", "valuation", "duplicate_panel"])
def test_rejects_inconsistent_inputs(fault):
    args = sample()
    month, rows, rates, panel, detail, stats, worlds, reported = args
    if fault == "yen":
        reported[0]["yen"] += 1
    elif fault == "duplicate":
        rows.append(rows[0])
    elif fault == "missing_zero":
        rows.pop(-2)
    elif fault == "wrong_fx":
        rates[month, "JPY"] += 0.000001
    elif fault == "no_fx":
        rates.clear()
    elif fault == "world":
        worlds[next(iter(worlds))] += 1
    elif fault == "label":
        rows[0]["native_label"] = "changed"
    elif fault == "drift":
        rows[0]["amount"] += 1
        worlds[next(iter(worlds))] += 1
    elif fault == "version":
        stats["partner_version"] = 2
    elif fault == "group":
        rows[-1]["partner_name"] = "326_unknown"
    elif fault == "valuation":
        rows[-2]["valuation"] = "CIF"
    elif fault == "duplicate_panel":
        args[3] = pa.concat_tables([panel, panel.slice(0, 1)])
        stats["panel"] += 1
    with pytest.raises(ValueError):
        jp.build_month(*args)


@pytest.mark.parametrize("rate", [0, float("inf"), float("nan"), 0.01])
def test_invalid_or_duplicate_rates(tmp_path, rate):
    path = tmp_path / "fx.parquet"
    row = dict(month="2017-01", currency="JPY", usd_per_unit=float(rate))
    pq.write_table(pa.Table.from_pylist([row] * (2 if rate == 0.01 else 1)), path)
    with pytest.raises(ValueError):
        jp.read_rates(path)


@pytest.mark.parametrize("manifest", ['{"JP_201701":{},"JP_201701":{}}', '{"JP_201701":{}}'])
def test_duplicate_or_incomplete_inventory(tmp_path, manifest):
    (tmp_path / "manifest.json").write_text(manifest)
    with pytest.raises(ValueError):
        jp.check_inventory(tmp_path)


def test_staging_requires_explicit_weekly_mode(monkeypatch):
    monkeypatch.setattr(review.sys, "argv", ["review_japan", "2017", "--stage-partners"])
    with pytest.raises(ValueError, match="weekly"):
        review.main()


def test_canary_islands_kept_outside_iso_and_inventory_pinned(monkeypatch):
    args = sample()
    row = args[1][-1]
    row.update(partner_native="50523", partner_name="523_カナリー諸島(西)")
    panel, detail, _, audit = jp.build_month(*args)
    assert "50523" not in detail["partner_native"].to_pylist()
    assert "ES" not in panel["partner"].to_pylist()
    expected = review.change_digest([[row["month"], row["flow"], row["native_code"][:6],
                                      row["partner_native"], row["partner_name"], 1]])
    monkeypatch.setattr(jp, "EXCLUSION_DIGEST", expected)
    assert jp.check_exclusions(audit["excluded"]) == expected
    for invalid in ([], [row, row], [dict(row, partner_name="changed")], [dict(row, flow="import")]):
        with pytest.raises(ValueError, match="inventory"):
            jp.check_exclusions(invalid)


def test_weekly_isolation_and_round_trip(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(jp, "FILES", {2017: ("a", "b", 10)})
    monkeypatch.setattr(review, "FILES", jp.FILES)
    for base, version in (("data", jp.VINTAGE), ("original", jp.BASE)):
        folder = Path(base, "national", version)
        folder.mkdir(parents=True)
        (folder.parent / "active.txt").write_text(version)
        (folder / "manifest.json").write_text("{}")
    source = Path("data/national") / jp.VINTAGE
    manifest, cells, worlds, changes, fx = {}, {}, {}, [], []
    for i in range(1, 11):
        month = f"2017-{i:02}"
        _, rows, rates, panel, detail, stats, totals, reported = sample(
            month, 14 if i < 10 else 6, 13 if i == 1 else 0)
        fx.append(dict(month=month, currency="JPY", usd_per_unit=rates[month, "JPY"]))
        manifest["JP_" + month.replace("-", "")] = stats
        cells.update(review.partner_cells(rows))
        worlds.update(totals)
        changes.extend([month, r["flow"], r["product"], "50548", "RE", 1] for r in reported)
        for kind, table in (("panel", panel), ("detail", detail)):
            pq.write_table(table, source / f"{kind}_JP_{month}.parquet")
    (source / "manifest.json").write_text(json.dumps(manifest))
    pq.write_table(pa.Table.from_pylist(fx), folder / "fx_rates.parquet")
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    calls = []
    monkeypatch.setattr(review, "fetch_cells", lambda *args: calls.append(1) or cells)
    monkeypatch.setattr(review, "commodity_file", lambda client, file_id: b"synthetic")
    monkeypatch.setattr(review, "parse_values", lambda raw, year, flow, *args:
                        {k: v for k, v in worlds.items() if k[1] == flow})
    monkeypatch.setattr(jp, "active_national", lambda p: source if p == Path("data") else folder)
    # Avoid requiring Windows symlink privileges in the fixture.
    monkeypatch.setattr(Path, "samefile", lambda self, other: self == source and other == Path("national") / jp.VINTAGE)
    monkeypatch.delenv("CHECK_FRANCE_FIELDS", raising=False)
    monkeypatch.delenv("CHECK_JP_PARTNERS", raising=False)

    def run(candidate):
        review.review(source, 2017, None, None, frozen=True, candidate=candidate)
        # Live reviews group exports and imports separately across all months.
        by_flow = sorted(changes, key=lambda item: item[1])
        assert by_flow != candidate.changes
        candidate.finish(by_flow)
        return 0

    target = Path("jp-partner-candidate")
    monkeypatch.setattr(jp, "EXCLUSION_DIGEST", review.change_digest([
        [f"2017-{i:02}", "export", jp.PRODUCTS[0], *jp.GROUP_326, 1] for i in range(1, 11)
    ]))
    with pytest.raises(ValueError, match="scope"):
        jp.stage(run)
    assert not target.exists()
    monkeypatch.setattr(jp, "V1_CHANGE_DIGEST", review.change_digest(changes))
    assert jp.stage(run) == 0
    assert calls == [1, 1]
    assert all(p.read_bytes() == data for p, data in before.items())
    assert not list(target.rglob("active.txt"))
    result, = (target / "national").iterdir()
    audit = json.loads((target / "verification.json").read_text())["years"]["2017"]["months"]["2017-01"]
    assert audit["excluded"][0]["partner_native"] == "50326"
    assert all(r["exact"] and r["partner_mismatches"] == 0 for r in audit["controls"])
    rows = pq.read_table(result / "detail_JP_2017-01.parquet").to_pylist()
    added = [r for r in rows if r["partner"] == "RE"]
    assert len(added) == 14 and added[-1]["amount"] == added[-1]["usd"] == 0
    assert added[0]["usd"] == 1000 * 0.0071 and added[0]["native_label"] == "商品"
    assert json.loads((result / "manifest.json").read_text())["JP_201701"]["partner_version"] == 2
    with pytest.raises(ValueError, match="isolated"):
        jp.stage(run)
