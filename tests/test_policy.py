from __future__ import annotations

import json
from pathlib import Path

from memory_intel.orchestration.policy import (
    _parse_eu,
    _parse_korea,
    _parse_nl,
    load_policy,
)


def _eu_payload() -> bytes:
    return json.dumps({"results": {"bindings": [
        {"celex": {"value": "32023R1781"}, "published": {"value": "2023-09-20"}},
        {"celex": {"value": "unselected"}, "published": {"value": "2023-09-20"}},
        {"celex": {"value": "32021R0821"}, "published": {"value": "2021-06-11"}},
        {"celex": {"value": "32025R2003"}, "published": {"value": "bad"}},
    ]}}).encode()


def _nl_payload() -> bytes:
    return b'''<?xml version="1.0"?><searchRetrieveResponse xmlns="http://www.loc.gov/zing/srw/">
      <records><record><recordData><identifier>stcrt-2023-18212</identifier>
      <title>Regeling geavanceerde productieapparatuur voor halfgeleiders</title><date>2023-06-30</date></recordData></record>
      <record><recordData><identifier>stcrt-2026-2298</identifier><title>Call for proposals halfgeleiders</title><date>2026-01-29</date></recordData></record></records>
    </searchRetrieveResponse>'''


def test_eu_parser_keeps_selected_http_metadata_only():
    rows = _parse_eu(_eu_payload(), retrieved="2026-12-28T00:00:00Z", vintage="ptest", source_url="https://official.example")
    assert [row["document_id"] for row in rows] == ["32023R1781", "32021R0821"]
    assert all(row["is_synthetic"] is False for row in rows)
    assert rows[0]["link"].startswith("https://eur-lex.europa.eu/")


def test_nl_parser_excludes_unrelated_records():
    rows = _parse_nl(_nl_payload(), retrieved="2026-12-28T00:00:00Z", vintage="ptest", source_url="https://official.example")
    assert len(rows) == 1
    assert rows[0]["document_id"] == "stcrt-2023-18212"
    assert rows[0]["jurisdiction"] == "NL"


def test_korea_parser_requires_dated_relevant_title():
    html = b"<html><title>Korea and U.S. discuss chip cooperation</title><body>2024-03-05</body></html>"
    rows = _parse_korea(html, retrieved="2026-12-28T00:00:00Z", vintage="ptest", link="https://english.motir.go.kr/example")
    assert rows[0]["date"] == "2024-03-05"
    assert "context-only" in rows[0]["tags"]
    assert _parse_korea(b"<title>Unrelated meeting</title>2024-03-05", retrieved="x", vintage="ptest", link="https://example") == []


def test_load_policy_is_fail_closed_without_pointer(tmp_path: Path):
    result = load_policy(tmp_path)
    assert result["policy"] == []
    assert result["data_label"] == "UNAVAILABLE"
    assert result["is_synthetic"] is False


def test_load_policy_reads_active_contract(tmp_path: Path):
    policy_dir = tmp_path / "policy"
    policy_dir.mkdir()
    (policy_dir / "p20261228_010203_000004.json").write_text(json.dumps({
        "vintage": "p20261228_010203_000004", "data_label": "REAL_PARTIAL",
        "is_synthetic": False, "policy": [], "unavailable": [], "scope_note": "x",
    }), encoding="utf-8")
    (policy_dir / "active.txt").write_text("p20261228_010203_000004.json\n", encoding="utf-8")
    assert load_policy(tmp_path)["vintage"] == "p20261228_010203_000004"


def test_refresh_policy_writes_real_partial_contract_with_http_200_mock(tmp_path: Path):
    import httpx

    from memory_intel.orchestration.policy import (
        EU_SPARQL_URL,
        FR_URL,
        KOREA_RELEASES,
        NL_SRU_URL,
        refresh_policy,
    )

    eu = _eu_payload().replace(b'"bad"', b'"2025-11-14"')
    nl = _nl_payload()
    korea = b"<html><title>Korea and U.S. discuss chip cooperation</title><span>Registration date</span><span>2024-03-05</span></html>"

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith(EU_SPARQL_URL):
            return httpx.Response(200, content=eu, headers={"content-type": "application/sparql-results+json"})
        if url.startswith(NL_SRU_URL):
            return httpx.Response(200, content=nl, headers={"content-type": "application/xml"})
        if url.startswith(FR_URL):
            return httpx.Response(200, json={"results": []})
        if any(url.startswith(item) for item in KOREA_RELEASES):
            return httpx.Response(200, content=korea, headers={"content-type": "text/html"})
        return httpx.Response(404)

    with httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True) as client:
        result = refresh_policy(tmp_path, allow_live=True, client=client)
    assert result["data_label"] == "REAL_PARTIAL"
    assert result["is_synthetic"] is False
    assert len(result["policy"]) >= 5
    assert (tmp_path / "policy" / "active.txt").is_file()
    assert load_policy(tmp_path)["vintage"] == result["vintage"]


def test_retain_missing_policy_with_fresh_correction():
    from memory_intel.orchestration.policy import retain_policy_history
    eu = dict(source="policy_eu_eurlex_trade", document_id="A", date="2024-01-01", retrieved="old")
    kr = dict(eu, source="policy_kr_motir")
    prior = dict(vintage="prior", policy=[eu, kr])
    corrected = dict(eu, date="2024-01-02", retrieved="new")
    candidate = dict(policy=[corrected], unavailable=[])
    retain_policy_history(candidate, prior)
    retain_policy_history(candidate, prior)
    assert candidate["policy"] == [kr, corrected]
    assert candidate["retained"]["counts"] == {"policy_kr_motir": 1}
    assert len(candidate["unavailable"]) == 1


def test_policy_outage_and_partial_recovery(tmp_path):
    import httpx
    from memory_intel.orchestration.policy import EU_SPARQL_URL, refresh_policy, policy_baseline
    directory = tmp_path / "policy"
    directory.mkdir()
    version = "p20261231_010203_123456"
    row = dict(source="policy_kr_motir", document_id="K", date="2024-01-01",
               is_synthetic=False, retrieved="2024-01-02T00:00:00Z", vintage=version)
    file = directory / (version + ".json")
    file.write_text(json.dumps(dict(vintage=version, is_synthetic=False, policy=[row])))
    pointer = directory / "active.txt"
    pointer.write_text(file.name)
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(503))) as client:
        failed = refresh_policy(tmp_path, allow_live=True, client=client)
    assert failed["data_label"] == "UNAVAILABLE" and pointer.read_text() == file.name

    def handler(request):
        if str(request.url).startswith(EU_SPARQL_URL):
            return httpx.Response(200, content=_eu_payload().replace(b'"bad"', b'"2025-11-14"'))
        return httpx.Response(503)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = refresh_policy(tmp_path / "candidate", baseline=tmp_path, allow_live=True, client=client)
    assert row in result["policy"] and len(result["policy"]) > 1
    assert result["retained"] == {"baseline": version, "counts": {"policy_kr_motir": 1}}
    assert policy_baseline(tmp_path / "candidate") == result
    assert pointer.read_text() == file.name


def test_reject_synthetic_policy_baseline(tmp_path):
    import pytest
    from memory_intel.orchestration.policy import policy_baseline
    folder = tmp_path / "policy"
    folder.mkdir()
    version = "p20261231_010203_123456"
    (folder / "active.txt").write_text(version + ".json")
    (folder / (version + ".json")).write_text(json.dumps(dict(
        vintage=version, policy=[{"is_synthetic": True}], is_synthetic=False)))
    with pytest.raises(ValueError, match="Invalid policy event"):
        policy_baseline(tmp_path)
