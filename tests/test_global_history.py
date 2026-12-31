import json

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from memory_intel.api.route_metrics import corridor_detail
from memory_intel.orchestration.asia import build_asia, reconcile
from memory_intel.orchestration.history_panel import HistoryPanel
from memory_intel.orchestration.local_preview import subscription_panel


def test_mixed_history(tmp_path):
    legacy = dict(
        month="2026-01",
        reporter="DE",
        partner="US",
        hs6="854232",
        flow="import",
        usd=80.0,
        euros=71.0,
        kg=2.0,
        revision="HS2022",
    )
    other = dict(
        legacy,
        reporter="US",
        partner="DE",
        flow="export",
        euros=None,
        source_id="trade_un_comtrade",
        valuation="FOB",
        kg_estimated=True,
    )
    national = dict(other, source_id="trade_us_census", valuation="FAS", usd=0.0)
    files = []
    for i, rows in enumerate(([legacy], [other, national])):
        path = tmp_path / f"panel_{i}.parquet"
        pq.write_table(pa.Table.from_pylist(rows), path)
        files.append(str(path))
    with HistoryPanel().cursor(files, "routes") as con:
        assert con.execute("SELECT usd, kg FROM panel").fetchall() == [(0, None)]
        assert con.execute("SELECT count(*) FROM declarations").fetchone() == (2,)
        (row,) = corridor_detail(con, "true", [], ["US"], ["DE"], "US", "DE")
        assert row["source_id"] == "trade_us_census" and row["valuation"] == "FAS"
        assert row["importer_evidence"]["source_id"] == "trade_eurostat_comext"
    for bad in ([other, other], [dict(other, partner="US")], [dict(other, reporter="EL", partner="GR")]):
        pq.write_table(pa.Table.from_pylist(bad), files[1])
        with pytest.raises(ValueError, match="Duplicate or self"):
            HistoryPanel().cursor(files, "routes")


def sample():
    base = dict(
        period="202601",
        reporterCode=842,
        cmdCode="854232",
        typeCode="C",
        freqCode="M",
        flowCode="X",
        aggrLevel=6,
        partner2Code=0,
        motCode=0,
        customsCode="C00",
        isOriginalClassification=True,
        isAggregate=False,
        isReported=True,
        netWgt=11,
        isNetWgtEstimated=True,
        classificationCode="H6",
    )
    return [
        dict(base, partnerCode=code, partnerISO=iso, primaryValue=value, fobvalue=value)
        for code, iso, value in [(0, "W00", 100), (156, "CHN", 70), (490, "S19", 20), (899, "_X", 10)]
    ]


def test_world_gate():
    items = sample()
    with pytest.raises(ValueError, match="reconciliation"):
        reconcile(items[:-1], "US", ["202601"], ["854232"], "url")
    extra = [
        dict(items[1], **{k: v})
        for k, v in dict(
            partner2Code=1,
            motCode=2,
            customsCode="C01",
            aggrLevel=4,
            isAggregate=True,
            isReported=False,
            isOriginalClassification=False,
        ).items()
    ]
    rows = reconcile(items + extra, "US", ["202601"], ["854232"], "url")
    assert [r["partner"] for r in rows] == ["CN", "S19", "_X"]
    assert all(r["kg"] is None and r["valuation"] == "FOB" for r in rows)


def test_subscription_split_and_privacy(tmp_path, monkeypatch):
    import requests

    monkeypatch.setenv("UN_COMTRADE_API_KEY", "fake-test-marker")
    calls = []

    def get(self, url, *, params, headers, **kwargs):
        assert headers["Ocp-Apim-Subscription-Key"] == "fake-test-marker"
        assert params["includeDesc"] == "true"
        assert url.endswith("/data/v1/get/C/M/HS")
        months = params["period"].split(",")
        calls.append(len(months))
        items = sample() if "202601" in months else []
        response = requests.Response()
        response.status_code = 200
        response._content = json.dumps(
            dict(data=items, count=100000 if len(months) > 4 else len(items))
        ).encode()
        return response

    monkeypatch.setattr(requests.Session, "get", get)
    meta = build_asia(
        tmp_path, start="2026-01", end="2026-12", reporters=["US"], products=["854232"], sleep_s=0
    )
    assert calls == [12, 4, 4, 4]
    assert meta["flagged"] == 2 and meta["rows"] == 1
    assert not (tmp_path / "asia" / "active.txt").exists()
    assert all("fake-test-marker" not in p.read_text() for p in tmp_path.rglob("*.json"))
    path, coverage = subscription_panel(tmp_path, meta["vintage"])
    assert coverage == {"US": 1}
    with HistoryPanel().cursor([str(path)], "routes") as con:
        assert con.execute("SELECT partner, usd FROM panel").fetchall() == [("CN", 70)]
    from scripts.audit_ingest import audit

    report = audit(tmp_path, meta["vintage"])
    assert report["reporters"]["US"]["unmatched_pct"] == 100
    assert "Kioxia" in report["missing_companies"]
    pq.write_table(
        pa.Table.from_pylist(
            [dict(month="2026-01", reporter="US", hs6="854232", flow="export", world=200.0)]
        ),
        path.parent / "world.parquet",
    )
    with pytest.raises(ValueError, match="reconciliation"):
        audit(tmp_path, meta["vintage"])
    path.write_bytes(b"bad")
    with pytest.raises(ValueError, match="Invalid subscription"):
        subscription_panel(tmp_path, meta["vintage"])


def test_quarterly_metrics_exclude_ytd():
    from memory_intel.orchestration.context import parse_sec

    q = dict(form="10-Q", start="2025-04-01", end="2025-06-30", filed="2025-08-01", accn="q2")
    fields = {
        "RevenueFromContractWithCustomerExcludingAssessedTax": 50,
        "GrossProfit": 15,
        "NetCashProvidedByUsedInOperatingActivities": 12,
        "PaymentsToAcquirePropertyPlantAndEquipment": 5,
    }
    facts = {
        k: {"units": {"USD": [dict(q, val=v), dict(q, start="2025-01-01", val=999)]}}
        for k, v in fields.items()
    }
    rows = parse_sec("sample", {"facts": {"us-gaap": facts}}, {})
    assert all(r["basis"] == "quarterly" and r["value"] != 999 for r in rows)
    assert {r["metric"]: r["value"] for r in rows if r.get("calculated")} == {
        "FCF": 7,
        "Gross margin": 30,
    }
