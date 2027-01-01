import hashlib

import duckdb
import pytest

from scripts.verify_national_release import conflict_digest, validate_revisions


def test_only_additive_national_release():
    report = {"panel": {"unchanged": 75390, "added": 237458},
              "detail": {"unchanged": 138259, "added": 1}}
    validate_revisions(report)
    for reason in ("removed", "revised", "conversion_changed", "basis_changed"):
        with pytest.raises(ValueError):
            validate_revisions({**report, "detail": {**report["detail"], reason: 1}})
    with pytest.raises(ValueError):
        validate_revisions({**report, "panel": {"unchanged": 75390, "added": 1}})


def test_release_conflict_digest_requires_comparable_bilateral_evidence():
    with duckdb.connect() as db:
        db.execute("""CREATE TABLE keyed AS SELECT * FROM (VALUES
          ('JP','FR','export','2019-01','854232',0,'trade_jp_estat','FOB','HS2017','unspecified'),
          ('FR','JP','import','2019-01','854232',100,'trade_eurostat_comext','CIF','HS2017','unspecified')
        ) AS t(r,p,flow,month,hs6,usd,source_id,valuation,revision,re_export_flag)""")
        expected = b"JP|FR|2019-01|HS2017|trade_jp_estat|trade_eurostat_comext|FOB|CIF|100.00"
        assert conflict_digest(db) == (1, hashlib.sha256(expected).hexdigest())
        db.execute("UPDATE keyed SET usd=101 WHERE r='FR'")
        assert conflict_digest(db)[1] != hashlib.sha256(expected).hexdigest()
        db.execute("UPDATE keyed SET revision='HS2012' WHERE r='FR'")
        assert conflict_digest(db)[0] == 0
