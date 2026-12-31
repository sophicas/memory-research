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
