"""Offline mocked tests for Phase 2 ingestion infrastructure and source adapters.

All payloads in this module are explicitly labelled SYNTHETIC TEST FIXTURES
(is_synthetic=True). Zero live network requests are made during test execution.
"""

from __future__ import annotations

import hashlib
import json
import random
import threading
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from pathlib import Path

import httpx
import pytest

from memory_intel.ingestion import (
    AdapterFetchError,
    BlockedSourceError,
    GateNotApprovedError,
    RateLimiter,
    RateLimitError,
    RawArtifactExistsError,
    RawArtifactWriter,
    RetryPolicy,
    SourceConfig,
    build_default_registry,
    compute_backoff_delay,
    load_source_configs,
    parse_retry_after,
)
from memory_intel.ingestion.adapters import (
    BISFxAdapter,
    ChinaGACCAdapter,
    ECBFxAdapter,
    EurostatComextAdapter,
    HongKongCensusAdapter,
    RSSFeedAdapter,
    TaiwanCustomsAdapter,
    UNComtradeAdapter,
    USCensusAdapter,
    XApiV2Adapter,
)
from memory_intel.ingestion.retry import execute_with_retry
from memory_intel.schema_utils import build_format_checker


class _FakeClock:
    """Deterministic monotonic clock paired with a recording sleep function."""

    def __init__(self, start: float = 0.0) -> None:
        self.now = start
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


# ---------------------------------------------------------------------------
# Shared schema_utils RFC 3339 \Z anchor check
# ---------------------------------------------------------------------------


def test_schema_utils_rejects_trailing_newline_in_rfc3339() -> None:
    checker = build_format_checker()
    assert checker.conforms("2026-12-27T09:00:00Z", "date-time")
    assert not checker.conforms("2026-12-27T09:00:00Z\n", "date-time")


# ---------------------------------------------------------------------------
# Rate limiter tests
# ---------------------------------------------------------------------------


def test_rate_limiter_enforces_min_interval_and_isolates_sources() -> None:
    fc = _FakeClock()
    limiter = RateLimiter(default_min_interval_s=2.0, clock=fc.clock, sleep=fc.sleep)

    # First acquisition per source is immediate.
    assert limiter.acquire("src_a") == 0.0
    assert limiter.acquire("src_b") == 0.0
    assert fc.sleeps == []

    # Second immediate call on src_a sleeps 2.0s.
    waited = limiter.acquire("src_a")
    assert waited == pytest.approx(2.0)
    assert fc.sleeps == [pytest.approx(2.0)]

    # src_b already had 2.0s elapse while src_a slept, so it proceeds immediately.
    assert limiter.acquire("src_b") == pytest.approx(0.0)


def test_rate_limiter_supports_burst_and_thread_safety() -> None:
    fc = _FakeClock()
    limiter = RateLimiter(default_min_interval_s=1.0, default_burst=2, clock=fc.clock, sleep=fc.sleep)
    limiter.configure("burst_src", min_interval_s=1.0, burst=2)

    assert limiter.acquire("burst_src") == 0.0
    assert limiter.acquire("burst_src") == 0.0
    assert limiter.acquire("burst_src") == pytest.approx(1.0)

    # Concurrent calls must not raise or corrupt state.
    real_limiter = RateLimiter(default_min_interval_s=0.0, default_burst=4)
    results: list[float] = []
    lock = threading.Lock()

    def worker() -> None:
        w = real_limiter.acquire("concurrent_src")
        with lock:
            results.append(w)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(results) == 8


# ---------------------------------------------------------------------------
# Retry & backoff tests
# ---------------------------------------------------------------------------


def test_parse_retry_after_numeric_and_http_date() -> None:
    now = datetime(2026, 12, 27, 9, 0, 0, tzinfo=UTC)
    assert parse_retry_after("12") == pytest.approx(12.0)
    assert parse_retry_after("-5") == pytest.approx(0.0)
    assert parse_retry_after(None) is None
    assert parse_retry_after("not-a-date") is None

    future_hdr = format_datetime(now + timedelta(seconds=30), usegmt=True)
    assert parse_retry_after(future_hdr, now=now) == pytest.approx(30.0)


def test_retry_honors_retry_after_on_429_then_succeeds() -> None:
    calls = 0
    sleeps: list[float] = []

    def fn() -> httpx.Response:
        nonlocal calls
        calls += 1
        req = httpx.Request("GET", "https://example.test/data")
        if calls == 1:
            return httpx.Response(429, headers={"Retry-After": "4"}, request=req)
        return httpx.Response(200, json={"fixture": "SYNTHETIC TEST FIXTURE"}, request=req)

    policy = RetryPolicy(max_attempts=3, base_delay_s=0.5, max_delay_s=10.0, jitter_ratio=0.0)
    resp = execute_with_retry("src_429", fn, policy, sleep=sleeps.append)
    assert resp.status_code == 200
    assert calls == 2
    assert sleeps == [pytest.approx(4.0)]


def test_retry_recovers_from_503_and_exhausts_on_persistent_errors() -> None:
    calls = 0
    sleeps: list[float] = []
    rng = random.Random(42)

    def flaky_503() -> httpx.Response:
        nonlocal calls
        calls += 1
        req = httpx.Request("GET", "https://example.test/flaky")
        if calls < 3:
            return httpx.Response(503, request=req)
        return httpx.Response(200, text="ok", request=req)

    policy = RetryPolicy(max_attempts=3, base_delay_s=1.0, max_delay_s=10.0, jitter_ratio=0.25)
    resp = execute_with_retry("src_503", flaky_503, policy, sleep=sleeps.append, rng=rng)
    assert resp.status_code == 200
    assert calls == 3
    assert len(sleeps) == 2

    # Persistent 429 exhausts into RateLimitError.
    def always_429() -> httpx.Response:
        req = httpx.Request("GET", "https://example.test/limit")
        return httpx.Response(429, headers={"Retry-After": "2"}, request=req)

    with pytest.raises(RateLimitError) as exc_429:
        execute_with_retry("src_limit", always_429, policy, sleep=lambda _: None)
    assert exc_429.value.retry_after_s == pytest.approx(2.0)

    # Persistent 503 exhausts into AdapterFetchError.
    def always_503() -> httpx.Response:
        req = httpx.Request("GET", "https://example.test/down")
        return httpx.Response(503, request=req)

    with pytest.raises(AdapterFetchError) as exc_503:
        execute_with_retry("src_down", always_503, policy, sleep=lambda _: None)
    assert exc_503.value.status_code == 503

    # Deterministic backoff math check.
    no_jitter = RetryPolicy(max_attempts=4, base_delay_s=1.0, max_delay_s=5.0, jitter_ratio=0.0)
    assert compute_backoff_delay(1, no_jitter) == pytest.approx(1.0)
    assert compute_backoff_delay(2, no_jitter) == pytest.approx(2.0)
    assert compute_backoff_delay(4, no_jitter) == pytest.approx(5.0)


# ---------------------------------------------------------------------------
# Immutable raw artifact writer tests
# ---------------------------------------------------------------------------


def test_raw_artifact_writer_sha256_sidecar_and_overwrite_refusal(tmp_path: Path) -> None:
    writer = RawArtifactWriter(base_dir=tmp_path / "raw")
    payload = json.dumps({"note": "SYNTHETIC TEST FIXTURE", "value": 0}).encode("utf-8")

    ref = writer.write(
        source_id="trade_us_census",
        vintage="2026-12",
        artifact_id="hs854232_sample",
        ext="json",
        payload=payload,
        url="https://api.census.gov/data/timeseries/intltrade/exports/hs",
        params={"E_COMMODITY": "854232"},
        http_status=200,
        content_type="application/json",
        retrieved_at="2026-12-27T09:15:00Z",
        is_synthetic=True,
    )

    assert ref.data_path == tmp_path / "raw" / "trade_us_census" / "2026-12" / "hs854232_sample.json"
    assert ref.meta_path == ref.data_path.with_name("hs854232_sample.json.meta.json")
    assert writer.verify(ref) is True

    meta = json.loads(ref.meta_path.read_text(encoding="utf-8"))
    assert meta["source_id"] == "trade_us_census"
    assert meta["vintage"] == "2026-12"
    assert meta["retrieved_at"] == "2026-12-27T09:15:00Z"
    assert meta["sha256"] == hashlib.sha256(payload).hexdigest()
    assert meta["byte_length"] == len(payload)
    assert meta["http_status"] == 200
    assert meta["is_synthetic"] is True

    # Overwriting an existing immutable artifact must raise RawArtifactExistsError.
    with pytest.raises(RawArtifactExistsError):
        writer.write(
            source_id="trade_us_census",
            vintage="2026-12",
            artifact_id="hs854232_sample",
            ext="json",
            payload=b"{}",
            url="https://example.test",
            is_synthetic=True,
        )

    # Path traversal segments must be rejected.
    with pytest.raises(ValueError):
        writer.write(
            source_id="../evil",
            vintage="2026-12",
            artifact_id="a",
            ext="json",
            payload=b"{}",
            url="https://example.test",
            is_synthetic=True,
        )


# ---------------------------------------------------------------------------
# Registry & Gate-1 / blocked guards
# ---------------------------------------------------------------------------


def test_registry_loads_source_catalogue_and_keeps_x_blocked() -> None:
    configs = load_source_configs()
    catalogue = Path(__file__).resolve().parents[1] / "config" / "sources"
    assert set(configs) == {p.stem for p in catalogue.rglob("*.yaml")}
    candidates = {
        "filings_gleif_lei", "fx_boj", "macro_ca_statcan", "macro_my_opendosm",
        "macro_nl_cbs", "policy_open_meteo_risk", "policy_uk_hmrc_tariff",
        "policy_usgs_seismic_risk",
    }
    assert len(configs.keys() - candidates) >= 28
    assert all(configs[key].status == "candidate" for key in candidates)
    assert "fx_cbc_twd" in configs
    assert "policy_nl_koop" in configs
    assert "policy_kr_motir" in configs
    assert configs["qual_x_api_v2"].status == "blocked"
    assert configs["qual_x_api_v2"].approval_status == "blocked"
    assert configs["qual_x_api_v2"].is_blocked is True

    registry = build_default_registry()
    for registered_id in registry.list_registered_adapters():
        assert registered_id in configs, f"Registered adapter {registered_id!r} missing YAML config"


def test_gate1_guard_blocks_live_calls_without_mock_transport() -> None:
    registry = build_default_registry()
    adapter = registry.create_adapter("fx_ecb")
    with pytest.raises(GateNotApprovedError):
        adapter.fetch("2026-12")


# ---------------------------------------------------------------------------
# X API v2 strict dual-gate tests
# ---------------------------------------------------------------------------


def test_x_api_v2_blocked_guard_and_offline_parse() -> None:
    registry = build_default_registry()
    blocked_cfg = registry.get_source_config("qual_x_api_v2")
    assert blocked_cfg.is_blocked

    # Even WITH X_BEARER_TOKEN set AND a mock transport, blocked config MUST raise BlockedSourceError.
    mock_payload = {
        "note": "SYNTHETIC TEST FIXTURE",
        "data": [
            {
                "id": "1000000001",
                "author_id": "2001",
                "text": "SYNTHETIC TEST FIXTURE: HBM packaging commentary placeholder.",
                "created_at": "2026-12-27T08:00:00Z",
                "lang": "en",
                "public_metrics": {"like_count": 3, "retweet_count": 1},
            }
        ],
        "includes": {
            "users": [
                {"id": "2001", "username": "synthetic_analyst", "name": "Synthetic Analyst"}
            ]
        },
    }
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, json=mock_payload)
    )

    blocked_adapter = XApiV2Adapter(
        blocked_cfg,
        app_config={"gate_status": {"live_ingestion_enabled": True}},
        env={"X_BEARER_TOKEN": "placeholder-test-token-for-mock"},
        transport=transport,
    )
    with pytest.raises(BlockedSourceError):
        blocked_adapter.fetch("2026-12", query="HBM")

    # Even if status were unblocked (and rights decision permitted), missing X_BEARER_TOKEN MUST raise BlockedSourceError.
    unblocked_cfg = SourceConfig.from_dict(
        {
            **blocked_cfg.raw,
            "status": "candidate",
            "approval_status": "approved",
            "rights_checklist": {
                **blocked_cfg.raw.get("rights_checklist", {}),
                "decision_status": "permitted",
            },
        }
    )
    no_token_adapter = XApiV2Adapter(
        unblocked_cfg,
        app_config={"gate_status": {"live_ingestion_enabled": False}},
        env={},
        transport=transport,
    )
    with pytest.raises(BlockedSourceError):
        no_token_adapter.fetch("2026-12", query="HBM")

    # Offline parse works cleanly and tags records as qualitative_lead / UNVERIFIED_LEAD.
    parsed = blocked_adapter.parse(json.dumps(mock_payload).encode("utf-8"))
    assert len(parsed) == 1
    assert parsed[0]["source_tier"] == "qualitative_lead"
    assert parsed[0]["tag"] == "UNVERIFIED_LEAD"
    assert parsed[0]["username"] == "synthetic_analyst"
    assert parsed[0]["url"] == "https://x.com/synthetic_analyst/status/1000000001"

    # Mocked fetch succeeds only when unblocked AND token provided AND MockTransport used.
    mock_ok_adapter = XApiV2Adapter(
        unblocked_cfg,
        env={"X_BEARER_TOKEN": "placeholder-test-token-for-mock"},
        transport=transport,
        sleep=lambda _: None,
    )
    result = mock_ok_adapter.fetch("2026-12", query="HBM")
    assert result.is_synthetic is True
    assert len(result.records) == 1


# ---------------------------------------------------------------------------
# RSS 2.0 & Atom parser tests
# ---------------------------------------------------------------------------


def test_rss2_and_atom_parsing_with_missing_fields() -> None:
    registry = build_default_registry()
    rss_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0">
      <channel>
        <title>SYNTHETIC TEST FIXTURE Feed</title>
        <item>
          <title>Synthetic Monthly Bulletin</title>
          <link>https://example.test/bulletin-1</link>
          <pubDate>Sun, 27 Dec 2026 08:00:00 GMT</pubDate>
          <description>SYNTHETIC TEST FIXTURE summary text.</description>
          <guid>fixture-guid-1</guid>
        </item>
        <item>
          <title>Item Missing Link And Summary</title>
        </item>
      </channel>
    </rss>"""

    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, content=rss_xml, headers={"Content-Type": "application/rss+xml"})
    )
    adapter = registry.create_adapter("qual_sia", transport=transport, sleep=lambda _: None)
    assert isinstance(adapter, RSSFeedAdapter)
    result = adapter.fetch("2026-12")
    assert result.is_synthetic is True
    assert len(result.records) == 2
    assert result.records[0]["source_tier"] == "qualitative_lead"
    assert result.records[0]["feed_format"] == "rss2"
    assert result.records[0]["guid"] == "fixture-guid-1"
    assert result.records[1]["link"] is None
    assert result.records[1]["summary"] is None

    atom_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <title>SYNTHETIC TEST FIXTURE Atom</title>
      <entry>
        <id>urn:fixture:entry:1</id>
        <title>Synthetic Atom Note</title>
        <link rel="alternate" href="https://example.test/atom-1"/>
        <updated>2026-12-27T08:00:00Z</updated>
        <summary>Atom summary fixture.</summary>
      </entry>
    </feed>"""
    atom_records = adapter.parse(atom_xml)
    assert len(atom_records) == 1
    assert atom_records[0]["feed_format"] == "atom"
    assert atom_records[0]["link"] == "https://example.test/atom-1"
    assert atom_records[0]["published_at"] == "2026-12-27T08:00:00Z"


# ---------------------------------------------------------------------------
# FX adapter tests (ECB & BIS)
# ---------------------------------------------------------------------------


def test_ecb_fx_csv_and_xml_parsing() -> None:
    registry = build_default_registry()
    csv_fixture = (
        b"FREQ,CURRENCY,CURRENCY_DENOM,TIME_PERIOD,OBS_VALUE\n"
        b"M,USD,EUR,2026-11,1.0800\n"
        b"M,JPY,EUR,2026-11,162.50\n"
    )

    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, content=csv_fixture, headers={"Content-Type": "text/csv"})
    )
    ecb = registry.create_adapter("fx_ecb", transport=transport, sleep=lambda _: None)
    assert isinstance(ecb, ECBFxAdapter)
    result = ecb.fetch("2026-12", currencies=("USD", "JPY"))
    assert result.is_synthetic is True
    assert len(result.records) == 2
    assert result.records[0]["currency"] == "USD"
    assert result.records[0]["base_currency"] == "EUR"
    assert result.records[0]["rate"] == pytest.approx(1.08)

    xml_fixture = b"""<?xml version="1.0" encoding="UTF-8"?>
    <message:GenericData xmlns:message="http://www.sdmx.org/resources/sdmxml/schemas/v2_1/message"
                         xmlns:generic="http://www.sdmx.org/resources/sdmxml/schemas/v2_1/data/generic">
      <message:DataSet>
        <generic:Series>
          <generic:SeriesKey>
            <generic:Value id="FREQ" value="M"/>
            <generic:Value id="CURRENCY" value="USD"/>
            <generic:Value id="CURRENCY_DENOM" value="EUR"/>
          </generic:SeriesKey>
          <generic:Obs>
            <generic:ObsDimension value="2026-11"/>
            <generic:ObsValue value="1.085"/>
          </generic:Obs>
        </generic:Series>
      </message:DataSet>
    </message:GenericData>"""
    xml_records = ecb.parse(xml_fixture, content_type="application/xml")
    assert len(xml_records) == 1
    assert xml_records[0]["period"] == "2026-11"
    assert xml_records[0]["rate"] == pytest.approx(1.085)


def test_bis_fx_csv_and_sdmx_json_parsing() -> None:
    registry = build_default_registry()
    bis_json = {
        "dataSets": [
            {
                "series": {
                    "0:0:0": {"observations": {"0": [1350.25], "1": [1360.50]}}
                }
            }
        ],
        "structure": {
            "dimensions": {
                "series": [
                    {"id": "FREQ", "values": [{"id": "M"}]},
                    {"id": "REF_AREA", "values": [{"id": "KR"}]},
                    {"id": "CURRENCY", "values": [{"id": "KRW"}]},
                ],
                "observation": [
                    {"id": "TIME_PERIOD", "values": [{"id": "2026-10"}, {"id": "2026-11"}]}
                ],
            }
        },
    }
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, json=bis_json, headers={"Content-Type": "application/json"})
    )
    bis = registry.create_adapter("fx_bis", transport=transport, sleep=lambda _: None)
    assert isinstance(bis, BISFxAdapter)
    result = bis.fetch("2026-12", ref_area="KR", currency="KRW", fmt="json")
    assert len(result.records) == 2
    assert result.records[0]["currency"] == "KRW"
    assert result.records[0]["quote_unit"] == "native_per_usd"
    assert result.records[1]["rate"] == pytest.approx(1360.50)

    csv_records = bis.parse(
        b"FREQ,REF_AREA,CURRENCY,TIME_PERIOD,OBS_VALUE\nM,TW,TWD,2026-11,32.10\n",
        content_type="text/csv",
    )
    assert len(csv_records) == 1
    assert csv_records[0]["currency"] == "TWD"
    assert csv_records[0]["rate"] == pytest.approx(32.10)


# ---------------------------------------------------------------------------
# Trade adapter mocked HTTP tests (UN Comtrade, US Census, Eurostat Comext)
# ---------------------------------------------------------------------------


def test_un_comtrade_mocked_fetch_sends_subscription_key_and_parses() -> None:
    captured: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["key"] = request.headers.get("Ocp-Apim-Subscription-Key", "")
        return httpx.Response(
            200,
            json={
                "note": "SYNTHETIC TEST FIXTURE",
                "data": [
                    {
                        "period": "202611",
                        "reporterCode": 410,
                        "reporterISO": "KOR",
                        "partnerCode": 842,
                        "partnerISO": "USA",
                        "flowCode": "X",
                        "cmdCode": "854232",
                        "classificationCode": "H6",
                        "customsCode": "C00",
                        "primaryValue": 123456.0,
                        "fobvalue": 123456.0,
                        "netWgt": 100.5,
                        "qty": 5000,
                        "qtyUnitCode": 5,
                        "isAggregate": False,
                    }
                ],
            },
        )

    registry = build_default_registry()
    adapter = registry.create_adapter(
        "trade_un_comtrade",
        transport=httpx.MockTransport(handler),
        env={"UN_COMTRADE_API_KEY": "placeholder-comtrade-key"},
        sleep=lambda _: None,
    )
    assert isinstance(adapter, UNComtradeAdapter)
    result = adapter.fetch("2026-12", reporter_code="410", partner_code="842", cmd_code="854232", period="202611")
    assert captured["key"] == "placeholder-comtrade-key"
    assert "cmdCode=854232" in captured["url"]
    assert result.is_synthetic is True
    assert len(result.records) == 1
    assert result.records[0]["primary_value"] == pytest.approx(123456.0)


def test_us_census_mocked_fetch_and_redacts_key_in_metadata() -> None:
    captured_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_urls.append(str(request.url))
        return httpx.Response(
            200,
            json=[
                ["E_COMMODITY", "CTY_CODE", "CTY_NAME", "ALL_VAL_MO", "QTY_1_MO", "UNIT_QY1"],
                ["854232", "5800", "KOREA, SOUTH", "987654", "4200", "NO"],
            ],
        )

    registry = build_default_registry()
    adapter = registry.create_adapter(
        "trade_us_census",
        transport=httpx.MockTransport(handler),
        env={"US_CENSUS_API_KEY": "placeholder-census-key"},
        sleep=lambda _: None,
    )
    assert isinstance(adapter, USCensusAdapter)
    result = adapter.fetch("2026-12", flow="exports", hs_code="854232", time_period="2026-11")
    assert "key=placeholder-census-key" in captured_urls[0]
    assert result.params.get("key") == "***REDACTED***"
    assert "placeholder-census-key" not in str(result.params)
    assert len(result.records) == 1
    assert result.records[0]["CTY_CODE"] == "5800"
    assert result.records[0]["ALL_VAL_MO"] == "987654"


def test_us_census_requires_api_key_raises_blocked() -> None:
    assert USCensusAdapter.requires_api_key_env == "US_CENSUS_API_KEY"

    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        raise AssertionError("HTTP request must not be sent when US_CENSUS_API_KEY is missing")

    registry = build_default_registry()
    for env in ({}, {"US_CENSUS_API_KEY": "   "}):
        adapter = registry.create_adapter(
            "trade_us_census",
            transport=httpx.MockTransport(handler),
            env=env,
            sleep=lambda _: None,
        )
        assert isinstance(adapter, USCensusAdapter)
        with pytest.raises(BlockedSourceError, match="US_CENSUS_API_KEY"):
            adapter.build_request(flow="exports", hs_code="854232", time_period="2026-11")
        with pytest.raises(BlockedSourceError, match="US_CENSUS_API_KEY"):
            adapter.fetch("2026-12", flow="exports", hs_code="854232", time_period="2026-11")

    assert calls == []


def test_eurostat_comext_json_stat_parsing() -> None:
    # 2x2 JSON-stat 2.0 synthetic fixture
    fixture = {
        "version": "2.0",
        "class": "dataset",
        "note": "SYNTHETIC TEST FIXTURE",
        "id": ["reporter", "partner", "time"],
        "size": [2, 1, 2],
        "dimension": {
            "reporter": {"category": {"index": {"DE": 0, "FR": 1}}},
            "partner": {"category": {"index": {"US": 0}}},
            "time": {"category": {"index": {"2026-10": 0, "2026-11": 1}}},
        },
        "value": {"0": 100.0, "1": 200.0, "3": 0.0},
        "status": {"2": ":"},
    }
    registry = build_default_registry()
    adapter = registry.create_adapter(
        "trade_eurostat_comext",
        transport=httpx.MockTransport(lambda req: httpx.Response(200, json=fixture)),
        sleep=lambda _: None,
    )
    assert isinstance(adapter, EurostatComextAdapter)
    result = adapter.fetch("2026-12", product="854232")
    assert len(result.records) == 3
    by_key = {(r["reporter"], r["time"]): r["value"] for r in result.records}
    assert by_key[("DE", "2026-10")] == pytest.approx(100.0)
    assert by_key[("DE", "2026-11")] == pytest.approx(200.0)
    assert by_key[("FR", "2026-11")] == pytest.approx(0.0)


def test_national_trade_stubs_are_registered_and_guard_live_fetches() -> None:
    registry = build_default_registry()
    stub_expectations = [
        ("trade_tw_customs", TaiwanCustomsAdapter, GateNotApprovedError),
        ("trade_cn_gacc", ChinaGACCAdapter, BlockedSourceError),
    ]
    for source_id, cls, exc_type in stub_expectations:
        adapter = registry.create_adapter(
            source_id,
            app_config={"gate_status": {"gate_1_approved": True, "live_ingestion_enabled": True}},
            synthetic_mode=True,
        )
        assert isinstance(adapter, cls)
        with pytest.raises(exc_type):
            adapter.fetch("2026-12")

    # HK Trade-IDDS adapter is now implemented (no longer a stub); without Gate 1 it raises GateNotApprovedError.
    hk = registry.create_adapter(
        "trade_hk_csd",
        app_config={"gate_status": {"gate_1_approved": False, "live_ingestion_enabled": True}},
    )
    assert isinstance(hk, HongKongCensusAdapter)
    with pytest.raises(GateNotApprovedError):
        hk.fetch("2026-12", period_start="202601", period_end="202601", trade_type="2")

    # Offline CSV fixture parsing works on stub.
    tw = registry.create_adapter("trade_tw_customs", synthetic_mode=True)
    rows = tw.parse(b"period,hs_code,value_usd\n2026-11,8542320000,12345\n", fmt="csv")
    assert len(rows) == 1
    assert rows[0]["source_id"] == "trade_tw_customs"


# ---------------------------------------------------------------------------
# PR #4 review fix regression tests
# ---------------------------------------------------------------------------


def test_xml_parsers_reject_xxe_and_billion_laughs() -> None:
    registry = build_default_registry()
    rss = registry.create_adapter("qual_sia", transport=httpx.MockTransport(lambda r: httpx.Response(200)))
    ecb = registry.create_adapter("fx_ecb", transport=httpx.MockTransport(lambda r: httpx.Response(200)))

    xxe_rss = (
        b'<?xml version="1.0"?>'
        b'<!DOCTYPE rss [<!ENTITY xxe SYSTEM "file:///etc/hostname">]>'
        b"<rss><channel><item><title>&xxe;</title></item></channel></rss>"
    )
    billion_laughs_rss = (
        b'<?xml version="1.0"?>'
        b'<!DOCTYPE lolz ['
        b'<!ENTITY lol "lol">'
        b'<!ENTITY lol1 "&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;">'
        b'<!ENTITY lol2 "&lol1;&lol1;&lol1;&lol1;&lol1;&lol1;&lol1;&lol1;&lol1;&lol1;">'
        b'<!ENTITY lol3 "&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;">'
        b'<!ENTITY lol4 "&lol3;&lol3;&lol3;&lol3;&lol3;&lol3;&lol3;&lol3;&lol3;&lol3;">'
        b'<!ENTITY lol5 "&lol4;&lol4;&lol4;&lol4;&lol4;&lol4;&lol4;&lol4;&lol4;&lol4;">'
        b"]>"
        b"<rss><channel><item><title>&lol5;</title></item></channel></rss>"
    )
    xxe_ecb = (
        b'<?xml version="1.0"?>'
        b'<!DOCTYPE message [<!ENTITY xxe SYSTEM "file:///etc/hostname">]>'
        b"<GenericData><Series>&xxe;</Series></GenericData>"
    )
    billion_laughs_ecb = (
        b'<?xml version="1.0"?>'
        b'<!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol1 "&lol;&lol;">]>'
        b"<GenericData><Series>&lol1;</Series></GenericData>"
    )

    for payload in (xxe_rss, billion_laughs_rss):
        with pytest.raises(AdapterFetchError, match="forbidden|Invalid"):
            rss.parse(payload)

    for payload in (xxe_ecb, billion_laughs_ecb):
        with pytest.raises(AdapterFetchError, match="forbidden|Invalid"):
            ecb.parse(payload, content_type="application/xml")


def test_retry_redacts_sensitive_query_params_on_error_url() -> None:
    def always_503() -> httpx.Response:
        req = httpx.Request(
            "GET",
            "https://api.census.gov/data?E_COMMODITY=854232&key=super-secret&api_key=k2&token=t1&subscription-key=s1&bearer=b1",
        )
        return httpx.Response(503, request=req)

    policy = RetryPolicy(max_attempts=1, base_delay_s=0.0, max_delay_s=0.0, jitter_ratio=0.0)
    with pytest.raises(AdapterFetchError) as exc_info:
        execute_with_retry("trade_us_census", always_503, policy, sleep=lambda _: None)

    err_url = exc_info.value.url or ""
    assert "E_COMMODITY=854232" in err_url
    for secret in ("super-secret", "k2", "t1", "s1", "b1"):
        assert secret not in err_url
    assert "key=REDACTED" in err_url
    assert "api_key=REDACTED" in err_url
    assert "token=REDACTED" in err_url
    assert "subscription-key=REDACTED" in err_url
    assert "bearer=REDACTED" in err_url


def test_raw_artifact_writer_cleans_up_data_file_on_sidecar_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    writer = RawArtifactWriter(base_dir=tmp_path / "raw")
    real_open = Path.open

    def fail_meta_open(self: Path, mode: str = "r", *args: object, **kwargs: object) -> object:
        if self.name.endswith(".meta.json") and "xb" in mode:
            raise OSError("simulated disk full on sidecar write")
        return real_open(self, mode, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "open", fail_meta_open)

    with pytest.raises(OSError, match="simulated disk full"):
        writer.write(
            source_id="fx_ecb",
            vintage="2026-12",
            artifact_id="orphan_check",
            ext="csv",
            payload=b"FREQ,CURRENCY\nM,USD\n",
            url="https://example.test/fx",
            is_synthetic=True,
        )

    expected_data = tmp_path / "raw" / "fx_ecb" / "2026-12" / "orphan_check.csv"
    expected_meta = expected_data.with_name("orphan_check.csv.meta.json")
    assert not expected_data.exists()
    assert not expected_meta.exists()


def test_live_guard_blocks_synthetic_mode_without_transport_and_pending_approval() -> None:
    registry = build_default_registry()

    # synthetic_mode=True alone without transport must NOT bypass Gate 1.
    ecb_no_transport = registry.create_adapter(
        "fx_ecb",
        app_config={"gate_status": {"live_ingestion_enabled": False}},
        synthetic_mode=True,
    )
    assert ecb_no_transport.is_mocked_or_synthetic is False
    with pytest.raises(GateNotApprovedError, match="Gate 1"):
        ecb_no_transport.enforce_live_guards()

    # pending_maintainer_approval must be blocked for live access even when Gate 1 is enabled.
    rss_pending = registry.create_adapter(
        "qual_sia",
        app_config={"gate_status": {"gate_1_approved": True, "live_ingestion_enabled": True}},
    )
    assert rss_pending.config.approval_status == "pending_maintainer_approval"
    with pytest.raises(GateNotApprovedError, match="pending_review"):
        rss_pending.enforce_live_guards()

    # With an explicit MockTransport, offline mocked tests remain allowed.
    rss_mocked = registry.create_adapter(
        "qual_sia",
        app_config={"gate_status": {"live_ingestion_enabled": True}},
        transport=httpx.MockTransport(lambda req: httpx.Response(200, content=b"<rss/>")),
    )
    rss_mocked.enforce_live_guards()


# ---------------------------------------------------------------------------
# 8 newly catalogued keyless candidate source adapters (offline / Gate-1 safe)
# ---------------------------------------------------------------------------


_KEYLESS_CONTEXT_FIXTURES = {
    "fx_boj": (
        {"db": "FM08", "code": "FXERM07"},
        {
            "RESULTSET": [
                {
                    "SERIES_CODE": "FXERM07",
                    "NAME_OF_TIME_SERIES_E": "USD/JPY Monthly Average",
                    "FREQUENCY": "MONTHLY",
                    "UNIT_E": "JPY per USD",
                    "VALUES": {"SURVEY_DATES": [202610, 202611], "VALUES": [151.2, None]},
                }
            ]
        },
        lambda recs: len(recs) == 2 and recs[0]["value"] == pytest.approx(151.2) and recs[1]["value"] is None,
    ),
    "macro_my_opendosm": (
        {"dataset_id": "ipi"},
        [{"date": "2026-10-01", "series": "abs", "index": 128.4}, {"date": "2026-11-01", "series": "abs", "index": 130.1}],
        lambda recs: len(recs) == 2 and recs[0]["index_value"] == pytest.approx(128.4) and recs[1]["period"] == "2026-11-01",
    ),
    "macro_nl_cbs": (
        {"table_id": "84957ENG"},
        {"value": [{"ID": 0, "Periods": "2026MM10", "Value_1": 420.5}]},
        lambda recs: len(recs) == 1 and recs[0]["table_id"] == "84957ENG" and recs[0]["Periods"] == "2026MM10",
    ),
    "policy_uk_hmrc_tariff": (
        {"heading": "8542"},
        {
            "data": {"id": "8542", "type": "heading", "attributes": {"goods_nomenclature_item_id": "8542000000"}},
            "included": [
                {
                    "id": "854232",
                    "type": "commodity",
                    "attributes": {
                        "goods_nomenclature_item_id": "8542320000",
                        "formatted_description": "Electronic integrated circuits: Memories",
                        "declarable": False,
                    },
                }
            ],
        },
        lambda recs: len(recs) == 1 and recs[0]["goods_nomenclature_item_id"] == "8542320000",
    ),
    "macro_ca_statcan": (
        {"endpoint": "getAllCubesListLite"},
        [{"productId": 12100119, "cansimId": "228-0059", "cubeTitleEn": "International merchandise trade"}],
        lambda recs: len(recs) == 1 and recs[0]["product_id"] == 12100119,
    ),
    "policy_usgs_seismic_risk": (
        {"min_magnitude": 4.5, "bbox": (24.65, 24.90, 120.88, 121.15)},
        {
            "type": "FeatureCollection",
            "features": [
                {
                    "id": "us7000test",
                    "properties": {"mag": 4.8, "magType": "mww", "place": "Near Hsinchu", "time": 1700000000000, "alert": "green", "tsunami": 0},
                    "geometry": {"type": "Point", "coordinates": [121.0, 24.78, 12.5]},
                }
            ],
        },
        lambda recs: len(recs) == 1 and recs[0]["event_id"] == "us7000test" and recs[0]["depth_km"] == pytest.approx(12.5),
    ),
    "filings_gleif_lei": (
        {"lei": "549300EXAMPLE0000001"},
        {
            "data": {
                "id": "549300EXAMPLE0000001",
                "attributes": {
                    "lei": "549300EXAMPLE0000001",
                    "entity": {
                        "legalName": {"name": "Example Memory Corp."},
                        "jurisdiction": "US-DE",
                        "status": "ACTIVE",
                        "legalAddress": {"country": "US", "city": "Boise"},
                    },
                    "registration": {"status": "ISSUED"},
                },
                "relationships": {
                    "ultimate-parent": {"links": {"related": "https://api.gleif.org/api/v1/lei-records/549300PARENT00000001"}}
                },
            }
        },
        lambda recs: len(recs) == 1 and recs[0]["lei"] == "549300EXAMPLE0000001" and recs[0]["country"] == "US",
    ),
    "policy_open_meteo_risk": (
        {"latitude": 24.78, "longitude": 121.00},
        {
            "latitude": 24.78,
            "longitude": 121.00,
            "timezone": "UTC",
            "daily_units": {"temperature_2m_max": "°C", "precipitation_sum": "mm"},
            "daily": {
                "time": ["2026-12-29", "2026-12-30"],
                "temperature_2m_max": [21.5, 22.0],
                "precipitation_sum": [0.0, 4.2],
            },
        },
        lambda recs: len(recs) == 2 and recs[1]["precipitation_sum"] == pytest.approx(4.2) and recs[0]["temperature_2m_max_unit"] == "°C",
    ),
}


@pytest.mark.parametrize("source_id", sorted(_KEYLESS_CONTEXT_FIXTURES))
def test_keyless_context_adapters_registered_gate1_closed_and_mock_parse(source_id: str) -> None:
    registry = build_default_registry()
    kwargs, payload, check = _KEYLESS_CONTEXT_FIXTURES[source_id]

    # Live fetch MUST fail closed while config/app.yaml Gate 1 is closed.
    live_adapter = registry.create_adapter(source_id)
    with pytest.raises(GateNotApprovedError):
        live_adapter.fetch("2026-12", **kwargs)

    # Mocked offline fetch succeeds and parses fixture cleanly.
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json=payload))
    mock_adapter = registry.create_adapter(source_id, transport=transport, sleep=lambda _: None)
    result = mock_adapter.fetch("2026-12", **kwargs)
    assert result.source_id == source_id
    assert result.is_synthetic is True
    assert check(result.records)


