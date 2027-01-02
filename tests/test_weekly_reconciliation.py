import duckdb
import pytest

from scripts.weekly_reconciliation import check_classifications, compare_signals


def test_production_digest_retains_partner_amounts_and_zero(tmp_path):
    import pyarrow as pa
    import pyarrow.parquet as pq
    from scripts.weekly_cn8 import declaration_digest

    base = dict(month="2022-01", reporter="DE", flow="import", cn8="854232XX",
                revision="HS2022", source_id="trade_eurostat_comext", valuation="CIF",
                kg=None, supplementary=None, qty=None, qty_unit=None,
                kg_estimated=False, re_export_flag="unspecified")
    first = dict(base, partner="JP", euros=0., usd=0.)
    second = dict(base, partner="US", euros=2., usd=3.)
    path = tmp_path / "detail.parquet"
    with duckdb.connect() as db:
        def fingerprint(*rows):
            pq.write_table(pa.Table.from_pylist(rows), path)
            return declaration_digest(db, [path])

        expected = fingerprint(first, second)
        assert fingerprint(second, first) == expected
        assert fingerprint(second) != expected
        assert fingerprint(dict(first, partner="US"), dict(second, partner="JP")) != expected
        assert fingerprint(first, dict(second, kg=0.)) != expected


def test_modern_cn8_requires_partner_identity_and_monthly_mix(tmp_path):
    import pyarrow as pa
    import pyarrow.parquet as pq
    from scripts.stage_cn8 import check_parents, validate_month
    from scripts.weekly_cn8 import COMEXT, PRODUCTION, verify_mix

    month = "2022-01"
    base = dict(month=month, reporter="DE", flow="import")
    numeric, xx, hs = (tmp_path / name for name in ("numeric.parquet", "xx.parquet", "hs.parquet"))
    children = [dict(base, partner="US", cn8="85423261", euros=2, usd=3),
                dict(base, partner="US", cn8="85423269", euros=4, usd=6)]
    pq.write_table(pa.Table.from_pylist(children), numeric)
    residual = [dict(base, partner="US", cn8="854232XX", euros=2, usd=3),
                dict(base, partner="JP", cn8="854232XX", euros=0, usd=0)]
    pq.write_table(pa.Table.from_pylist(residual), xx)
    parents = [dict(base, partner="US", hs6="854232", euros=8, usd=12),
               dict(base, partner="JP", hs6="854232", euros=0, usd=0)]
    pq.write_table(pa.Table.from_pylist(parents), hs)
    reference = dict(cn8_vintage=PRODUCTION, rows=[
        dict(base, source=COMEXT, label="Flash", usd=9),
        dict(base, source=COMEXT, label="Unallocated (XX)", usd=3),
    ])
    with duckdb.connect() as db:
        def check():
            return check_parents(db, [numeric, xx], [hs], first=month, last=month)

        assert validate_month(db, numeric, month) == 2
        assert check() == 2
        assert verify_mix(db, [numeric, xx], reference) == 2
        reference["rows"][0]["usd"] = 9.01
        with pytest.raises(ValueError, match="mix differs"):
            verify_mix(db, [numeric, xx], reference)
        for changed in [residual[:1], [dict(residual[0], partner="JP"), residual[1]],
                        [dict(residual[0], usd=float("nan")), residual[1]]]:
            pq.write_table(pa.Table.from_pylist(changed), xx)
            with pytest.raises(ValueError, match="parent mismatch"):
                check()


def test_disappearing_evidence_does_not_count_as_resolved(tmp_path):
    with duckdb.connect() as db:
        files = [tmp_path / (name + ".parquet") for name in ("current", "observations", "previous")]
        for path, predicate, change in zip(files, ["i<=4", "i<=5", "i>=2"], [True, False, False]):
            db.execute(f"""
                COPY (SELECT 'JP' origin, 'US' destination, '854232' hs6,
                    '2026-0' || i AS month,
                    IF(i=3 AND {change}, 'same_revision','partner_absent') comparison,
                    IF(i=4 AND {change}, 12, 10) review_usd
                FROM range(1,7) t(i) WHERE {predicate}) TO ? (FORMAT PARQUET)
            """, [str(path)])
        assert compare_signals(db, *files[:2]) == {"baseline": 4}
        assert compare_signals(db, *files) == {
            "new": 1, "persistent": 1, "reclassified": 1, "revised": 1,
            "resolved": 1, "lost_evidence": 1,
        }


def test_classification_breaks_and_missing_editions(tmp_path):
    with duckdb.connect() as db:
        path = str(tmp_path / "history.parquet")
        db.execute("""COPY (SELECT * FROM (VALUES ('2011-12','HS2007'), ('2012-01','HS2012'),
                   ('2017-01','HS2017'), ('2022-01','HS2022')) t(month,revision))
                   TO ? (FORMAT PARQUET)""", [path])
        check_classifications(db, [path])
        bad = str(tmp_path / "bad.parquet")
        db.execute("""COPY (SELECT * FROM (VALUES ('2022-01','HS2017'), ('2026-01',NULL))
                   t(month,revision)) TO ? (FORMAT PARQUET)""", [bad])
        with pytest.raises(ValueError, match="2 declarations"):
            check_classifications(db, [path, bad])


def test_weekly_japan_memory_history_has_explicit_product_boundary(tmp_path):
    import json
    import pyarrow as pa
    import pyarrow.parquet as pq
    from scripts.action_data import audit, windows
    from scripts.weekly_reconciliation import MONTHS

    assert len(MONTHS) == 120
    assert MONTHS[0] == "2007-01" and MONTHS[-1] == "2016-12"
    modern = windows("2013-01", "2026-10", jp_end="2026-11")
    assert len(modern["JP"]) == 119 and modern["JP"][0] == "2017-01"
    for month in ("2016-12", "2017-01"):
        rows = [dict(month=month, source_id="trade_jp_estat", flow=flow, usd=0, hs6="854232")
                for flow in ("import", "export")]
        for kind in ("panel", "detail"):
            pq.write_table(pa.Table.from_pylist(rows), tmp_path / f"{kind}_JP_{month}.parquet")
        manifest = tmp_path / "manifest.json"
        record = dict(panel=2, detail=2, imports=1, products=["854232"])
        key = "JP_" + month.replace("-", "")
        manifest.write_text(json.dumps({key: record}))
        plan = {"JP": [month]}
        with pytest.raises(ValueError, match="Incomplete product coverage"):
            audit(tmp_path, plan, jp_all_products=True)
        if month == "2016-12":
            audit(tmp_path, plan, jp_all_products=True, jp_memory_only=MONTHS)
            manifest.write_text(json.dumps({key: dict(record, products=[])}))
            with pytest.raises(ValueError, match="memory-only manifest"):
                audit(tmp_path, plan, jp_all_products=True, jp_memory_only=MONTHS)
        else:
            with pytest.raises(ValueError, match="Incomplete product coverage"):
                audit(tmp_path, plan, jp_all_products=True, jp_memory_only=MONTHS)


def test_weekly_cn8_requires_complete_reconciled_inventory(tmp_path, monkeypatch):
    import json
    from scripts import stage_cn8
    from scripts.weekly_reconciliation import historical_cn8

    checked = []
    monkeypatch.setattr(stage_cn8, "controls", lambda folder, dates: checked.extend(dates))
    monkeypatch.setattr(stage_cn8, "validate_month",
                        lambda db, path, month: 733149 if month == "2010-01" else 1)
    monkeypatch.setattr(stage_cn8, "check_parents", lambda db, children, parents: 216435)
    for first, last in [(2010, 2016), (2017, 2021)]:
        folder = tmp_path / str(first) / "cn-private"
        folder.mkdir(parents=True)
        files = {f"detail_{m}.parquet": "digest" for m in stage_cn8.months(first, last)}
        (folder / "manifest.json").write_text(json.dumps({"files": files}))
    assert historical_cn8(None, tmp_path, tmp_path)["months"] == 144
    assert checked == stage_cn8.months(2010, 2021)
    monkeypatch.setattr(stage_cn8, "check_parents", lambda db, children, parents: 216434)
    with pytest.raises(ValueError, match="totals differ"):
        historical_cn8(None, tmp_path, tmp_path)
    (folder / "manifest.json").write_text('{"files": {}}')
    with pytest.raises(ValueError, match="Unverified CN8"):
        historical_cn8(None, tmp_path, tmp_path)
