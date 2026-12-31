import duckdb
import pytest

from scripts.weekly_reconciliation import check_classifications, compare_signals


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
