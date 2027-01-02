"""Synthetic finished weekly inputs only."""
import json

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from scripts import stage_japan_expanded as stage

from memory_intel.orchestration.national import resolve_partner
from test_japan_expanded_review import candidate  # noqa: F401


@pytest.fixture
def weekly(candidate, tmp_path, monkeypatch):  # noqa: F811
    run, audit, panel, detail, _ = candidate
    review = run()
    folder = tmp_path / "national" / review["candidate"]
    path = tmp_path / "verification.json"
    report = json.loads(path.read_bytes())
    stats = dict(stage._stats(panel, detail, audit["excluded"]), partner_version=2,
                 publication=stage.release_status("2018-01"))
    monkeypatch.setattr(stage, "EARLY_MONTHS", ("2007-01",))
    manifest = {"JP_201801": stats, "US_201801": {"untouched": True},
                "JP_200701": {"memory_only": True}}
    for kind in ("detail", "panel"):
        pq.write_table(pa.table({"test": [123]}), folder / f"{kind}_US_2018-01.parquet")
        pq.write_table(pa.table({"history": [456]}), folder / f"{kind}_JP_2007-01.parquet")
    rates = [dict(month="2018-01", currency="JPY", usd_per_unit=0.007),
             dict(month="2018-02", currency="JPY", usd_per_unit=0.008)]

    def finish():
        pq.write_table(pa.Table.from_pylist(rates), folder / stage.FX)
        (folder / "manifest.json").write_text(json.dumps(manifest))
        report["files"] = stage._hashes(folder)
        path.write_text(json.dumps(report))

    finish()
    return tmp_path, tmp_path.with_name(tmp_path.name + "-expanded"), folder, stats, rates, finish


def test_isolated_expansion(weekly):
    root, target, source, _, _, _ = weekly
    before = stage._hashes(source)
    review = stage.review_expanded(root)
    (root / "expanded-review.json").write_text(json.dumps(review))
    result = stage.stage(root, target)
    assert result == dict(output=str(target.resolve()), panel_added=2, detail_added=276,
                          positive=25, zero=251, excluded=358, controls=2, exact=1)
    folder = target / "national" / source.name
    evidence = json.loads((target / "expanded-verification.json").read_bytes())
    assert evidence["files"] == stage._hashes(folder)
    assert evidence["controls"] == review["controls"]
    assert len(evidence["excluded"]) == 358
    assert stage._hashes(source) == before
    assert stage.review_expanded(root) == review
    for name in before:
        if "_US_" in name or "2007-01" in name or name == stage.FX:
            assert stage.digest(folder / name) == before[name]
    for kind in ("panel", "detail"):
        name = f"{kind}_JP_2018-01.parquet"
        old = pq.read_table(source / name)
        new = pq.read_table(folder / name)
        assert new.slice(0, len(old)).equals(old, check_metadata=True)
    lines = new.to_pylist()[len(old):]
    assert len(lines) == 276 and sum(r["amount"] == 0 for r in lines) == 251
    assert all(r["usd"] == r["amount"] * 0.007 and resolve_partner(r) is None for r in lines)
    manifest = json.loads((folder / "manifest.json").read_bytes())
    assert manifest["US_201801"] == {"untouched": True}
    assert manifest["JP_200701"] == {"memory_only": True}
    stats = manifest["JP_201801"]
    assert (stats["imports"], stats["panel"], stats["detail"], stats["excluded"]) == (2, 4, 278, 358)
    assert {r["bilateral"] for r in stats["world_checks"]} == {1000250, 1000000}
    with pytest.raises(ValueError):
        stage.stage(root, target)


@pytest.mark.parametrize("fault", ["rate", "missing", "count", "stale", "us", "nested", "label", "roundtrip", "early"])
def test_rejects_changed_inputs(weekly, fault, monkeypatch):
    root, target, source, stats, rates, finish = weekly
    if fault == "rate":
        rates[0]["usd_per_unit"] = 0.008
    elif fault == "early":
        (source / "detail_JP_2007-01.parquet").unlink()
    elif fault == "missing":
        rates.pop(0)
    elif fault == "count":
        stats["detail"] += 1
    finish()
    if fault == "stale":
        (root / "expanded-review.json").write_text("{}")
    elif fault == "us":
        (source / "panel_US_2018-01.parquet").write_bytes(b"changed")
    elif fault == "nested":
        target = root / "child"
    elif fault == "label":
        path = root / "verification.json"
        report = json.loads(path.read_bytes())
        report["years"]["2018"]["months"]["2018-01"]["excluded"][0]["partner_name"] += " "
        path.write_text(json.dumps(report))
    elif fault == "roundtrip":
        write = pq.write_table
        monkeypatch.setattr(pq, "write_table", lambda table, *a, **kw: write(table.slice(1), *a, **kw))
    before = stage._hashes(source)
    with pytest.raises(ValueError):
        stage.stage(root, target)
    assert not target.exists()
    assert stage._hashes(source) == before
