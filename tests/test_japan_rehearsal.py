import json
from decimal import Decimal

import pytest

from scripts.rehearse_japan import build_month, compare_routes, verify_fx


def test_quotes_independent_of_period_order():
    def check(dates, values):
        raw = {"RESULTSET": [dict(SERIES_CODE="FXERM07", FREQUENCY="M",
                                  VALUES=dict(SURVEY_DATES=dates, VALUES=values))]}
        return verify_fx(json.dumps(raw), {("2007-01", "JPY"): .01, ("2007-02", "JPY"): .008},
                         ["2007-01", "2007-02"])
    assert check([200702, 200701], [125, 100])["2007-02"] == 125
    for periods, values in [([200702, 200701], [100, 125]), ([200701, 200701], [100, 100]),
                            ([200701], [100]), ([200701], [100, 125])]:
        with pytest.raises(ValueError):
            check(periods, values)


def test_japan_extension_keeps_group_separate_and_rechecks_archived_rates():
    row = dict(month="2007-01", reporter="JP", currency="JPY", source_id="trade_jp_estat",
               native_code="854232911", native_label="", flow="export", usd_per_jpy=.01,
               amount=1000, usd=10, partner_name="United States", partner_native="50304", valuation="FOB")
    rows = [row, dict(row, flow="import", native_code="854232031", amount=0, usd=0, valuation="CIF"),
            dict(row, partner_name="622_米領オセアニア", partner_native="50622")]
    def build():
        return build_month("2007-01", rows, {("2007-01", "JPY"): .01}, Decimal(100))
    panel, detail, grouped = build()
    assert len(panel) == 2 and len(grouped) == 1
    assert {r["label"] for r in detail} == {"DRAM", "Flash"}
    row["usd_per_jpy"] = .02
    with pytest.raises(ValueError):
        build()


def test_route_comparison_preserves_existing_exports_and_records_reported_zero():
    key = ("2007-01", "JP", "US")
    reverse = ("2007-01", "US", "JP")
    old = {key: ("import", 80, "HS2007"), reverse: ("export", 10, "HS2007")}
    new = dict(old)
    new[key] = ("export", 0, "HS2007")
    rows = [dict(month="2007-01", partner="US", flow=f, usd=0, revision="HS2007")
            for f in ("import", "export")]
    assert compare_routes(old, new, rows)["positive_to_zero"] == 1
    with pytest.raises(ValueError):
        compare_routes(old, old, rows)


def test_staging_requires_all_files_and_matching_digests(tmp_path):
    from scripts.stage_japan import check_extension, MONTHS
    from scripts.rehearse_japan import digest
    files = {f"{kind}_JP_{m}.parquet" for m in MONTHS for kind in ("detail", "panel")}
    report = {"files": {}}
    with pytest.raises(ValueError, match="inventory"):
        check_extension(tmp_path, report)
    for name in files | {"rates.parquet", "coverage.json"}:
        (tmp_path / name).write_bytes(b"test")
        report["files"][name] = digest(tmp_path / name)
    assert check_extension(tmp_path, report) == files
    (tmp_path / "panel_JP_2010-10.parquet").write_bytes(b"changed")
    with pytest.raises(ValueError, match="digest"):
        check_extension(tmp_path, report)


def test_zero_dispute_retains_importer_and_requires_numeric_children():
    import duckdb
    from scripts.stage_japan import verify_conflicts
    with duckdb.connect() as db:
        db.execute("""
            CREATE TABLE keyed AS SELECT '2008-01' AS month, '854232' AS hs6,
                'HS2007' AS revision, 'unspecified' AS re_export_flag, *
            FROM (VALUES ('JP','US','export',0,'trade_jp_estat','FOB',true),
                         ('US','JP','import',10,'trade_us_census','CUSTOMS',false))
            t(r,p,flow,usd,source_id,valuation,in_routes)
        """)
        db.execute("CREATE TABLE children AS SELECT 'US' AS partner, '2008-01' AS month, 'export' AS flow, 0 AS amount")
        assert verify_conflicts(db) == dict(cases=1, partners=1, explicit_zeros=1, absent_fields=5)
        db.execute("UPDATE children SET amount=1")
        with pytest.raises(ValueError):
            verify_conflicts(db)


def test_live_comparison_scopes_japan_and_distinguishes_missing_weight():
    from scripts.compare_japan_live import review, fingerprint
    from scripts.compare_cn8_live import VINTAGE
    key = ("2013-04", "DE", "JP", "export")
    expected = {key: dict(revision="HS2012", euros=10, usd=13.001, kg=None)}
    def get(url, params):
        assert params["partner"] == "JP" and params["date_to"] == "2016-12"
        return json.dumps(dict(total_count=1, page=1, page_size=500, counting="declarations",
            snapshot_meta={"snapshot_id": "history:" + VINTAGE}, rows=[dict(
                period_key=key[0], reporter_code_native="DE", partner_code_native="JP",
                flow_code="export", vintage_id=VINTAGE, is_synthetic=False,
                source_id="trade_eurostat_comext", native_currency="EUR", product_code_native="854232",
                classification_revision="HS2012", native_value=10, canonical_usd_value=13, quantity_1=None)]))
    assert review(expected, get)["matched"] == {"exact": 1}
    before = fingerprint(expected)
    expected[key]["usd"] = 13.002
    assert fingerprint(expected) != before
    expected[key]["kg"] = 0
    with pytest.raises(ValueError):
        review(expected, get)


def test_rehearsal_and_live_history_must_match_at_full_precision(tmp_path, monkeypatch):
    from scripts import stage_japan as stage
    import pyarrow as pa
    import pyarrow.parquet as pq
    history = tmp_path / "history"
    rows = [dict(month="2014-05", reporter="DE", partner="JP", hs6="854232", flow="import",
                 revision="HS2012", euros=10, usd=12.001, kg=None)]
    for version in (stage.EU, stage.LIVE_EU):
        folder = history / version
        folder.mkdir(parents=True)
        (history / "active.txt").write_text(version)
        path = folder / "panel_test.parquet"
        pq.write_table(pa.Table.from_pylist(rows), path)
        if version == stage.EU:
            monkeypatch.setattr(stage, "EU_DIGEST", stage.fingerprint(stage.controls(tmp_path)))
        assert stage.verify_eu(tmp_path) == version
    rows[0]["usd"] = 12.002
    pq.write_table(pa.Table.from_pylist(rows), path)
    with pytest.raises(ValueError, match="precision"):
        stage.verify_eu(tmp_path)
