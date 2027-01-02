import pyarrow as pa
import pyarrow.parquet as pq

from scripts.audit_pairs import audit


def test_audit_pairs(tmp_path):
    folder = tmp_path / "history/v20261231_010203"
    folder.mkdir(parents=True)
    (folder.parent / "active.txt").write_text(folder.name)
    base = dict(month="2010-01", hs6="854232", reporter="DE", partner="US", flow="export",
                revision="HS2007", usd=0., euros=0., kg=None)
    pq.write_table(pa.Table.from_pylist([
        base,
        dict(base, reporter="US", partner="DE", flow="import", usd=4.),
        dict(base, month="2026-01", flow="import", usd=5., revision="HS2022"),
        dict(base, partner="UK", usd=12.),
    ]), folder / "panel_test.parquet")
    stats = audit(tmp_path)
    assert stats["directed_pair_products"] == stats["economies"]*(stats["economies"]-1)*7
    assert stats["same_revision_matches"] == 1
    assert stats["mapped_declarations"] == 4
    assert stats["mirror_only_months"] == 1
    assert stats["with_observations"] == 3
    rows = pq.read_table(tmp_path / "audit/bilateral_coverage.parquet", filters=[
        ("origin","=","DE"), ("hs6","=","854232")
    ]).to_pylist()
    partners = {row["destination"]: row for row in rows}
    assert partners["US"]["reported_export_zeros"] == 1
    assert partners["GB"]["export_months"] == 1
    assert partners["JP"]["observed_months"] == 0
    assert partners["JP"]["first_seen"] is None
    assert "DE" not in partners
    assert partners["JP"]["exporter_absent"] == 192
    assert partners["JP"]["export_partner_absent"] == 1
    assert partners["US"]["import_partner_absent"] == 0
    assert stats["declaration_slots"] == stats["directed_pair_products"] * 193 * 2
    assert stats["zero_conflicts"] == [
        dict(hs6="854232", zero_side="export", observations=1, positive_usd=4.)
    ]
    conflict, = pq.read_table(tmp_path / "audit/zero_conflicts.parquet").to_pylist()
    assert (conflict["origin"], conflict["destination"], conflict["revision"]) == ("DE", "US", "HS2007")
    assert stats["reported_zero"] == 1
    assert stats["reported"] == 4
    assert stats["partner_absent"] == 3*(stats["economies"]-1) - 4
    assert stats["reported"]+stats["partner_absent"]+stats["reporter_absent"] == stats["declaration_slots"]
    queue = pq.read_table(tmp_path / "audit/review_queue.parquet").to_pylist()
    pair = next(r for r in queue if r["origin"] == "DE" and r["destination"] == "US")
    assert pair["symmetric_pct"] == 200 and pair["different_valuation"]
    assert pair["gap_usd"] == 4 and pair["priority"] == 1
    assert stats["review_counts"] == {"same_revision":1,"exporter_absent":1,"importer_absent":1}


def test_collected_coverage_endpoints(tmp_path):
    from fastapi.testclient import TestClient
    from memory_intel.api.app import create_app

    folder = tmp_path / "history/v20261231_010203"
    folder.mkdir(parents=True)
    (folder.parent / "active.txt").write_text(folder.name)
    base = dict(month="2021-12", hs6="854232", reporter="DE", partner="US", flow="export",
                revision="HS2017", usd=0., euros=0., kg=None)
    mirror = dict(base, reporter="US", partner="DE", flow="import", usd=4.)
    pq.write_table(pa.Table.from_pylist([
        base, mirror, dict(mirror, month="2022-01", revision="HS2022"),
        dict(base, month="2022-03", partner="FR", revision="HS2022"),
        dict(base, month="2022-04", usd=3.), dict(mirror, month="2022-04", revision="HS2022"),
        dict(base, month="2022-01", hs6="848620", usd=9.)
    ]), folder / "panel_test.parquet")
    client = TestClient(create_app(data_dir=tmp_path))
    def get(path):
        response = client.get("/api/coverage/" + path)
        assert response.status_code == 200, response.text
        return response.json()
    query = "?origin=DE&destination=US"
    summary = get("summary")
    assert summary["calendar"] == {"start_month":"2021-12", "end_month":"2022-04", "months":5}
    assert summary["review_threshold_pct"] == 10
    assert "JP" in summary["codes"] and not summary["restricted"]
    ranked = get("matrix?sort=observed&limit=1")
    assert ranked["total"] == summary["possible_pairs"]
    assert ranked["rows"][0]["origin"] == "DE"
    assert ranked["rows"][0]["destination"] == "US"
    assert ranked["rows"][0]["observed_months"] == 3
    active = get("matrix?sort=observed&active=1&limit=1&offset=1")
    assert active["total"] == 2 and active["rows"][0]["destination"] == "FR"
    assert get("matrix?active=1&offset=2")["rows"] == []
    assert get("matrix?active=1&origin=JP")["total"] == 0
    assert get("matrix?active=1&destination=US")["total"] == 1
    assert client.get("/api/coverage/matrix?sort=wrong").status_code == 422
    assert get("matrix?origin=DE&destination=US")["total"] == 1
    assert get("matrix?destination=US")["total"] == summary["economies"]-1
    assert get("matrix?destination=US&origin=DE&offset=1")["rows"] == []
    assert client.get("/api/coverage/matrix?destination=US&origin=US").status_code == 422
    assert summary["declarations"] == 6 and summary["observed_pairs"] == 2
    assert get("summary?hs6=848620")["declarations"] == 1
    assert get("summary?hs6=847180")["first_seen"] is None
    rows = get("pair" + query)["rows"]
    assert [r["status"] for r in rows] == [
        "reported_zero", "mirror_reported", "no_loaded_record", "no_loaded_record", "reported"]
    assert rows[0]["exporter_usd"] == 0 and rows[1]["exporter_usd"] is None
    assert not rows[2]["exporter_active"] and rows[3]["exporter_active"]
    assert rows[-1]["comparison"] == "incompatible_revision"
    assert rows[0]["export_status"] == "reported_zero"
    assert rows[2]["export_status"] == "reporter_absent"
    assert rows[3]["export_status"] == "partner_absent"
    assert rows[0]["symmetric_pct"] == 200 and rows[0]["different_valuation"]
    assert rows[1]["symmetric_pct"] is None and rows[-1]["symmetric_pct"] is None
    assert rows[0]["import_minus_export_usd"] == 4
    assert rows[-1]["import_minus_export_usd"] is None
    assert get("gaps"+query)["rows"] == rows
    inventory = get("countries")
    assert len(inventory["rows"]) == 4
    assert inventory["calendar_end"] == "2022-04"
    sources = {r["reporter"]: r for r in inventory["freshness"]}
    assert sources["US"]["internal_gaps"] == ["2022-02", "2022-03"]
    assert sources["DE"]["internal_gaps"] == ["2022-01", "2022-02"]
    assert sources["DE"]["observed_months"] == 3  # includes the two reported zeros
    assert sources["DE"]["months_behind_calendar"] == 0
    assert next(r for r in inventory["rows"] if r["reporter"] == "DE"
                and r["revision"] == "HS2022")["internal_gaps"] == []
    equipment = get("countries?hs6=848620")["freshness"][0]
    assert equipment["months_behind_calendar"] == 3 and equipment["internal_gaps"] == []
    assert get("countries?hs6=847180")["freshness"] == []
    assert len(get("revisions")["rows"]) == 2
    matrix = get("matrix?origin=DE&limit=500")
    assert matrix["total"] == summary["economies"]-1 == len(matrix["rows"])
    partners = {r["destination"]: r for r in matrix["rows"]}
    assert partners["US"]["observed_months"] == 3 and "DE" not in partners
    assert partners["JP"]["observed_months"] == 0 and partners["JP"]["first_seen"] is None
    assert get("matrix?offset=999999")["rows"] == []
    for path in ["pair?origin=US&destination=US","matrix?origin=ZZ","summary?hs6=core","matrix?limit=501"]:
        assert client.get("/api/coverage/"+path).status_code == 422


def test_review_threshold_and_one_sided_activity(tmp_path):
    from scripts.audit_pairs import inventory
    import duckdb
    values = [
        ("DE","US","export",0.0,"HS2022"),
        ("US","DE","import",0.0,"HS2022"),
        ("JP","US","export",95.0,"HS2022"),
        ("US","JP","import",105.0,"HS2022"),
        ("DE","JP","export",123.0,"HS2022"),
        ("JP","DE","import",900.0,"HS2017"),
        ("JP","DE","export",0.0,"HS2022"),
        ("US","DE","export",31.0,"HS2022"),
        ("DE","US","import",10.0,None),
    ]
    with duckdb.connect() as db:
        db.execute("""CREATE TABLE keyed(r VARCHAR, p VARCHAR, flow VARCHAR, usd DOUBLE,
            revision VARCHAR, hs6 VARCHAR DEFAULT '854232', month VARCHAR DEFAULT '2022-01',
            source_id VARCHAR DEFAULT 'fixture', valuation VARCHAR DEFAULT 'unspecified')""")
        db.executemany("INSERT INTO keyed(r,p,flow,usd,revision) VALUES (?,?,?,?,?)",values)
        stats = inventory(db, tmp_path, ["DE","US","JP"], ["854232"])
    assert stats["declaration_slots"] == 12
    assert stats["reported_zero"] == 3
    assert stats["reporter_absent"] == 0
    assert stats["partner_absent"] == 3
    assert stats["review_counts"] == {
        "incompatible_revision":1,"unknown_revision":1,"import_partner_absent":1}
    queue = pq.read_table(tmp_path / "review_queue.parquet").to_pylist()
    assert all(row["symmetric_pct"] is None and row["gap_usd"] is None for row in queue)
    assert all(row["different_valuation"] is None for row in queue)
    assert all(row["review_usd"] in (0,31,900) for row in queue)


def test_review_context_preserves_gaps_and_code_scope(tmp_path):
    folder = tmp_path / "national/v20261231_010203"
    folder.mkdir(parents=True)
    (folder.parent / "active.txt").write_text(folder.name)
    (folder / "manifest.json").write_text("{}")
    row = dict(month="2022-01", hs6="854232", reporter="US", partner="JP", flow="import",
               revision="HS2022", usd=100., euros=None, kg=None,
               source_id="trade_us_census", valuation="CUSTOMS")
    pq.write_table(pa.Table.from_pylist([
        row, dict(row, month="2021-12", revision="HS2017", usd=0.),
        dict(row, reporter="JP", partner="US", flow="export", usd=20.,
             source_id="trade_jp_estat", valuation="FOB"),
    ]), folder / "panel_test.parquet")
    pq.write_table(pa.Table.from_pylist([
        dict(row, native_code="8542320051", usd=90.),
        dict(row, native_code="8542320036", usd=10.),
        dict(row, native_code="8542320051", source_id="other", usd=999.),
        dict(row, native_code="8471500000", usd=999.),
    ]), folder / "detail_test.parquet")
    audit(tmp_path)
    slots = pq.read_table(tmp_path / "audit/review_context.parquet").to_pylist()
    case = [s for s in slots if s["case_month"] == "2022-01"]
    assert len(case) == 6
    prior, current, following = [s for s in case if s["flow"] == "import"]
    assert prior["revision"] == "HS2017" and prior["usd"] == 0
    assert prior["leading_share_pct"] is None
    assert current["detail_usd"] == 100 and current["leading_code"] == "8542320051"
    assert current["leading_share_pct"] == 90 and current["valuation"] == "CUSTOMS"
    assert following["month"] == "2022-02" and following["usd"] is None
    assert all(s["leading_code"] is None for s in case if s["flow"] == "export")


def test_review_context_matches_legacy_cn8_aliases(tmp_path):
    folder = tmp_path / "history/v20261231_010203"
    detail = tmp_path / "cn8/v20261231_010203_cn"
    for path in (folder, detail):
        path.mkdir(parents=True)
        (path.parent / "active.txt").write_text(path.name)
    row = dict(month="2022-01", reporter="EL", partner="UK", flow="export",
               revision="HS2022", usd=100., euros=90., kg=None)
    pq.write_table(pa.Table.from_pylist([dict(row, hs6="854232")]), folder / "panel_2022-01.parquet")
    pq.write_table(pa.Table.from_pylist([dict(row, cn8="85423231", usd=80.)]),
                   detail / "panel_2022-01.parquet")
    assert audit(tmp_path)["cn8_vintage"] == detail.name
    slots = pq.read_table(tmp_path / "audit/review_context.parquet").to_pylist()
    current, = [s for s in slots if s["usd"] is not None]
    assert (current["reporter"], current["partner"]) == ("GR", "GB")
    assert current["leading_code"] == "85423231" and current["leading_share_pct"] == 80


def test_reporter_gaps_keep_partner_evidence_separate(tmp_path):
    from fastapi.testclient import TestClient
    from memory_intel.api.app import create_app

    folder = tmp_path / "history/v20261231_010203"
    folder.mkdir(parents=True)
    (folder.parent / "active.txt").write_text(folder.name)
    row = dict(month="2026-01", reporter="CY", partner="DE", flow="export", revision="HS2022",
               hs6="854232", usd=0., euros=0., kg=None)
    partner = dict(row, reporter="DE", partner="CY", flow="import", month="2026-03", usd=20.)
    pq.write_table(pa.Table.from_pylist([
        row, partner, dict(partner, reporter="FR", usd=0.), dict(partner, reporter="NL", flow="export"),
        dict(row, month="2026-03", hs6="848620"), dict(partner, month="2026-01"),
    ]), folder / "panel_test.parquet")
    client = TestClient(create_app(data_dir=tmp_path))
    path = "/api/coverage/reporter-gaps?reporter=CY&flow="
    response = client.get(path + "export").json()
    assert response["partner_flow"] == "import" and response["total"] == 2
    march, feb = response["rows"]
    assert feb == {"month": "2026-02", "partners": []}
    assert march["month"] == "2026-03"
    assert [(p["reporter"], p["usd"]) for p in march["partners"]] == [("DE", 20), ("FR", 0)]
    assert march["partners"][0]["source_id"] == "trade_eurostat_comext"
    reverse = client.get(path + "import").json()
    assert reverse["total"] == 3 and reverse["rows"][0]["partners"][0]["reporter"] == "NL"
    assert client.get(path + "export&hs6=848620").json()["rows"][0]["month"] == "2026-02"
    for query in ("export&hs6=bad", "both", "export&reporter=ZZ"):
        assert client.get(path + query).status_code == 422


def test_zero_conflicts_keep_directions_and_require_positive_comparable_evidence(tmp_path):
    import duckdb
    from memory_intel.orchestration.pair_audit import zero_conflicts

    with duckdb.connect() as db:
        db.execute("""
            CREATE VIEW pair_observations AS
            SELECT 'JP' origin, 'US' destination, '2023-01' AS month, '854232' hs6,
                   'HS2022' export_revision, 'jp' export_source, 'us' import_source,
                   'FOB' export_valuation, 'CUSTOMS' import_valuation, *
            FROM (VALUES (0, 5, 'HS2022'), (8, 0, 'HS2022'), (0, 0, 'HS2022'),
                         (0, NULL, 'HS2022'), (NULL, 0, 'HS2022'), (10, 0, 'HS2017'),
                         (0, 7, NULL), (0, -5, 'HS2022'))
            t(exporter_usd, importer_usd, import_revision)
        """)
        assert zero_conflicts(db, tmp_path) == [
            dict(hs6="854232", zero_side="export", observations=1, positive_usd=5),
            dict(hs6="854232", zero_side="import", observations=1, positive_usd=8),
        ]
