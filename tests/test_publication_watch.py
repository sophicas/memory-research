from datetime import UTC, datetime
import json

import httpx
import pytest

from scripts import watch_publications as monitor


NOW = datetime(2027, 1, 12, tzinfo=UTC)


def test_comparison():
    assert monitor.months(NOW, 4) == ["2026-09", "2026-10", "2026-11", "2026-12"]
    key = "US/import/2026-12"
    args = (["2026-12"], ["US"])
    zero = {key: {("123", "8542320051"): 0.}}
    empty, _ = monitor.compare({}, {}, *args)
    baseline, changes = monitor.compare(empty, zero, *args)
    assert changes["new"] == [key]
    assert monitor.compare(baseline, zero, *args)[1]["unchanged"] == [key]
    assert monitor.compare(baseline, {}, *args)[1]["lost"] == [key]
    zero[key][("123", "8542320051")] = 1.
    assert monitor.compare(baseline, zero, *args)[1]["revised"] == [key]


@pytest.fixture
def registry(monkeypatch):
    monkeypatch.setenv("US_CENSUS_API_KEY", "private-test-key")
    monkeypatch.setattr(monitor.time, "sleep", lambda _: None)
    return monitor.build_default_registry()


def test_sources(registry):
    def handler(request):
        if request.url.host == "api.census.gov":
            if "exports" in request.url.path or request.url.params["time"] != "2026-11":
                return httpx.Response(204)
            return httpx.Response(200, json=[
                ["I_COMMODITY", "I_COMMODITY_LDESC", "GEN_VAL_MO", "CTY_NAME", "CTY_CODE", "time"],
                ["8542320051", "memory", "0", "Japan", "5880", "2026-11"],
            ])
        dims = dict(freq="M", product="854232", reporter="DE", partner="CN",
                    flow="2", time="2026-10", indicators="VALUE_IN_EUROS")
        return httpx.Response(200, json={
            "id": list(dims), "size": [1] * len(dims), "value": {"0": 500},
            "dimension": {k: {"category": {"index": [v]}} for k, v in dims.items()},
        })

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        state, report = monitor.watch(client, registry, NOW, {}, False)
    assert state["DE/export/2026-10"]["count"] == state["US/import/2026-11"]["count"] == 1
    assert state["US/import/2026-12"]["count"] == 0
    assert report["sources"]["trade_us_census"]["latest_observed"] == "2026-11"
    assert "private-test-key" not in json.dumps([state, report])


def test_failed_sources_do_not_erase_baseline(registry):
    requests = []

    def handler(request):
        requests.append(request.url.host)
        if request.url.host == "api.census.gov":
            raise httpx.ReadTimeout(str(request.url))
        return httpx.Response(429)

    old = {"US/import/2026-12": {"count": 2}}
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        state, report = monitor.watch(client, registry, NOW, old, True)
        registry.app_config["gate_status"]["live_ingestion_enabled"] = False
        with pytest.raises(PermissionError):
            monitor.watch(client, registry, NOW, old, True)
    assert state == old and len(requests) == 4
    assert all("error" in x for x in report["sources"].values())
    assert "private-test-key" not in json.dumps(report)
