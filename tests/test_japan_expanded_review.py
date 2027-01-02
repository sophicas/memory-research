"""Exercise the finished-candidate gate with synthetic offline CSV fingerprints."""
import json

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from scripts import japan_expanded_review as review
from scripts import japan_partner_extension as ext
from scripts import stage_japan_partners as stage

from memory_intel.orchestration.national import normalize


@pytest.fixture
def candidate(tmp_path, monkeypatch):
    month, hs = "2018-01", "847180"
    files = {2018: ("a", "b", 1)}
    for module in (review, ext):
        monkeypatch.setattr(module, "FILES", files)
    monkeypatch.setattr(review, "PRODUCTS", (hs,))
    monkeypatch.setattr(review, "PROXIES", ())
    original = [dict(month=month, reporter="JP", currency="JPY", source_id="trade_jp_estat",
                     flow=f, valuation=v, native_code=hs + "921", native_label="商品",
                     partner_native="50107", partner_name="107_モンゴル", amount=1000000)
                for f, v in review.FLOWS.items()]
    group, label = stage.GROUP_326
    excluded = []
    inventory, changes = [], []
    for i, code, name, count in [(0, "50314", ext.IDENTITIES["50314"][0], 275),
                                 (1, "50520", ext.IDENTITIES["50520"][0], 1),
                                 (0, group, label, 358)]:
        prefix = [month, original[i]["flow"], hs, code]
        inventory.append(prefix + [name, count])
        if code != group:
            changes.append(prefix + [ext.IDENTITIES[code][1], count])
        excluded.extend(dict(original[i], native_code=f"{hs}{n:03}", partner_native=code,
                             partner_name=name, reason="unmapped_or_aggregate",
                             amount=10 if code == "50314" and n < 25 else int(code == group))
                        for n in range(count))
    fingerprint = review.change_digest(inventory)
    for module in (ext, stage):
        monkeypatch.setattr(module, "EXCLUSION_DIGEST", fingerprint)
    monkeypatch.setattr(ext, "ADDITIONAL_DIGEST", review.change_digest(changes))
    monkeypatch.setattr(ext, "REMAINING_DIGEST", review.change_digest(inventory[-1:]))
    monkeypatch.setattr(ext, "CSV_FIRST", review.change_digest([]))
    monkeypatch.setattr(ext, "CSV_NEXT", ext._partition(excluded, set())["declaration_digest"])
    panel, detail, _, _ = normalize(original, {(month, "JPY"): 0.007})
    controls = []
    for (_, flow, product), rows in review.partner_cells(original + excluded).items():
        world = sum(r["amount"] for r in rows)
        controls.append(dict(month=month, flow=flow, hs6=product, bilateral=1000000, world=world,
                             **review.reconcile(rows, {"MN": 1000000}, world)))
    audit = dict(excluded=excluded, additions=[], controls=controls)
    year = dict(files=[dict(flow=f, id=k, sha256="a"*64)
                       for f, k in zip(review.FLOWS, ("a", "b"), strict=True)],
                tables=dict(zip(review.FLOWS, review.trade_tables(2018), strict=True)),
                months={month: audit})
    report = dict(candidate="v20270101_123456", base=ext.VINTAGE, fx_base=ext.BASE,
                  key_digest=ext.V1_CHANGE_DIGEST, exclusion_digest=fingerprint,
                  declaration_digest=ext.CSV_FIRST, years={"2018": year}, files={})
    folder = tmp_path / "national" / report["candidate"]
    folder.mkdir(parents=True)

    def run():
        for kind, rows in (("panel", panel), ("detail", detail)):
            file = folder / f"{kind}_JP_{month}.parquet"
            pq.write_table(pa.Table.from_pylist(rows), file)
            report["files"][file.name] = review.digest(file)
        path = tmp_path / "verification.json"
        path.write_text(json.dumps(report))
        before = review.digest(path)
        result = review.review_expanded(tmp_path)
        assert review.digest(path) == before
        assert {p.name: review.digest(p) for p in folder.iterdir()} == report["files"]
        return json.loads(json.dumps(result, allow_nan=False))

    return run, audit, panel, detail, year


def test_write_private_review(candidate, tmp_path, capsys):
    expected = candidate[0]()
    review.write_review(tmp_path)
    assert json.loads((tmp_path / "expanded-review.json").read_bytes()) == expected
    assert "2 World checks, 1 exact and 1 explained" in capsys.readouterr().out
    with pytest.raises(FileExistsError):
        review.write_review(tmp_path)


def test_grouped_expansion(candidate):
    result = candidate[0]()
    assert (result["positive"], result["zero"], result["remaining"]) == (25, 251, 358)
    assert [(r["flow"], r["partner"], r["rows"], r["yen"]) for r in result["groups"]] == [
        ("export", "BM", 275, 250), ("import", "ML", 1, 0)]
    assert [(r["expanded"], r["residual"], r["exact"]) for r in result["controls"]] == [
        (1000250, 358, False), (1000000, 0, True)]


@pytest.mark.parametrize("fault", [
    "world", "duplicate", "missing", "flow", "product", "source", "panel", "fraction",
    "collision", "detail", "residual", "zero", "offset", "duplicate_native", "bilateral",
])
def test_reject_tampering_even_with_fresh_file_hashes(candidate, fault):
    run, audit, panel, detail, year = candidate
    controls, excluded = audit["controls"], audit["excluded"]
    if fault == "world":
        controls[0]["world"] += 1
    elif fault == "duplicate":
        controls.append(controls[0])
    elif fault == "missing":
        controls.pop()
    elif fault == "flow":
        controls[0]["flow"] = "import"
    elif fault == "product":
        controls[0]["hs6"] = "854232"
    elif fault == "source":
        year["files"][0]["id"] = "b"
    elif fault == "panel":
        panel[0]["native_value"] += 1
    elif fault == "fraction":
        panel[0]["native_value"] = 1000000.5
    elif fault == "collision":
        panel.append(dict(panel[1], partner="ML", native_value=0))
    elif fault == "detail":
        detail[0]["amount"] += 1
    elif fault == "residual":
        excluded[-1]["amount"] += 1
    elif fault == "zero":
        excluded.pop(275)
    elif fault == "offset":
        excluded[0]["amount"] -= 1
        excluded[1]["amount"] += 1
    elif fault == "duplicate_native":
        excluded[0]["native_code"] = excluded[1]["native_code"]
    elif fault == "bilateral":
        controls[0]["bilateral"] += 1
    with pytest.raises(ValueError):
        run()
