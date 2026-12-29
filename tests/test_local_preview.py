import hashlib
import json

import pytest
from fastapi.testclient import TestClient

from memory_intel.api.app import create_app
from memory_intel.orchestration.local_preview import SOURCE_ID, read_preview

VINTAGE = "v20261229_092251"


def store_month(root, *, corrupt=False, count=3, **changes):
    path = root / "raw" / SOURCE_ID / VINTAGE / "preview_US_202601_854232.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    item = dict(reporterISO="USA", reporterCode=842, period="202601", cmdCode="854232",
                freqCode="M", typeCode="C", flowCode="X", aggrLevel=6, partner2Code=0,
                motCode=0, customsCode="C00", isAggregate=False, isReported=True,
                isOriginalClassification=True, partnerISO="JPN", partnerCode=392,
                primaryValue=13, fobvalue=13, netWgt=3, isNetWgtEstimated=True)
    item.update(changes)
    data = [item, dict(item, partnerISO="S19", partnerCode=490),
            dict(item, partnerISO="W00", partnerCode=0)]
    raw = json.dumps(dict(data=data, count=count)).encode()
    path.write_bytes(raw)
    meta = dict(source_id=SOURCE_ID, vintage=VINTAGE, artifact_id=path.stem, http_status=200,
                is_synthetic=False, byte_length=len(raw),
                sha256="bad" if corrupt else hashlib.sha256(raw).hexdigest())
    path.with_suffix(".json.meta.json").write_text(json.dumps(meta))


def test_verified_bilateral_only(tmp_path):
    store_month(tmp_path)
    rows, coverage = read_preview(tmp_path, VINTAGE)
    assert coverage == {"US": 1}
    assert [(r["partner"], r["kg"], r["valuation"]) for r in rows] == [("JP", None, "FOB")]


@pytest.mark.parametrize("changes", [{"count": 4}, {"period": "202602"}, {"corrupt": True}])
def test_reject_invalid_month(tmp_path, changes):
    store_month(tmp_path, **changes)
    with pytest.raises(ValueError):
        read_preview(tmp_path, VINTAGE)


def test_loopback_only(tmp_path, monkeypatch):
    store_month(tmp_path)
    monkeypatch.setenv("K_SERVICE", "example")
    with pytest.raises(ValueError, match="Cloud Run"):
        create_app(data_dir=tmp_path, local_preview=VINTAGE)
    monkeypatch.delenv("K_SERVICE")
    app = create_app(data_dir=tmp_path, local_preview=VINTAGE)
    client = TestClient(app, base_url="http://localhost", client=("127.0.0.1", 50000))
    assert "no-store" in client.get("/api/health").headers["cache-control"]
    for headers in [{"host": "example.org"}, {"x-forwarded-for": "192.0.2.1"}]:
        assert client.get("/api/health", headers=headers).status_code == 403
    assert TestClient(app, base_url="http://localhost").get("/api/health").status_code == 403
