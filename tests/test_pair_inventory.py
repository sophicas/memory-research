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
    assert summary["declarations"] == 6 and summary["observed_pairs"] == 2
    assert get("summary?hs6=848620")["declarations"] == 1
    assert get("summary?hs6=847180")["first_seen"] is None
    rows = get("pair" + query)["rows"]
    assert [r["status"] for r in rows] == [
        "reported_zero", "mirror_reported", "no_loaded_record", "no_loaded_record", "reported"]
    assert rows[0]["exporter_usd"] == 0 and rows[1]["exporter_usd"] is None
    assert not rows[2]["exporter_active"] and rows[3]["exporter_active"]
    assert rows[-1]["comparison"] == "incompatible_revision"
    assert rows[0]["import_minus_export_usd"] == 4
    assert rows[-1]["import_minus_export_usd"] is None
    assert get("gaps"+query)["rows"] == rows
    assert len(get("countries")["rows"]) == 4
    assert len(get("revisions")["rows"]) == 2
    matrix = get("matrix?origin=DE&limit=500")
    assert matrix["total"] == summary["economies"]-1 == len(matrix["rows"])
    partners = {r["destination"]: r for r in matrix["rows"]}
    assert partners["US"]["observed_months"] == 3 and "DE" not in partners
    assert partners["JP"]["observed_months"] == 0 and partners["JP"]["first_seen"] is None
    assert get("matrix?offset=999999")["rows"] == []
    for path in ["pair?origin=US&destination=US","matrix?origin=ZZ","summary?hs6=core","matrix?limit=501"]:
        assert client.get("/api/coverage/"+path).status_code == 422
