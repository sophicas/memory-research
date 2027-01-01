"""Offline national backfill regressions."""

import json
from pathlib import Path

import httpx
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from memory_intel.api.app import create_app
from memory_intel.ingestion.registry import build_default_registry
from memory_intel.orchestration.national import detail_label, memory_label
from scripts.refresh_disclosures import fetch_twse
from scripts.refresh_national import build

V = "v20261231_100000"


@pytest.mark.parametrize(
    "flow,suffix,text,expected",
    [
        ("export", "911", "メモリ", "DRAM"),
        ("export", "921", "", "Flash"),
        ("export", "100", "実装してないもの", "Unmounted memory"),
        ("export", "919", "その他", "Other RAM"),
        ("import", "011", "", "DRAM"),
        ("import", "021", "", "DRAM"),
        ("import", "031", "", "Flash"),
        ("import", "029", "", "Other RAM"),
        ("import", "911", "不明", "Unspecified ICs"),
        ("import", "001", "スタティックランダムアクセスメモリー", "SRAM"),
        ("export", "001", "ＮＡＮＤ型フラッシュメモリー", "Flash"),
    ],
)
def test_jp_schedule(flow, suffix, text, expected):
    assert memory_label("trade_jp_estat", flow, "854232" + suffix, text) == expected


@pytest.mark.parametrize("classify", [memory_label, detail_label])
def test_flash_subtype_requires_schedule_evidence(classify):
    for label in ("NAND", "ＮＯＲ", "NAND/NOR Flash", "ナンド"):
        assert classify("trade_us_census", "import", "8542320099", label, "2025-01") == "Flash"
        assert classify("trade_jp_estat", "export", "854232921", label, "2025-01") == "Flash"
        assert classify("trade_jp_estat", "export", "854232100", label, "2025-01") == "Unmounted memory"
    assert classify("trade_us_census", "import", "8542320099", "DRAM + NAND", "2025-01") == "Unspecified ICs"
    assert classify("trade_us_census", "import", "8542320099", "DRAM", "2025-01") == "DRAM"
    assert memory_label("trade_us_census", "import", "8542320099", "Neither RAM nor ROM", "2025-01") == "Unspecified ICs"


@pytest.mark.parametrize("month,revision", [
    ("2007-01", "HS2007"), ("2012-01", "HS2012"), ("2017-01", "HS2017"), ("2026-05", "HS2022"),
])
def test_existing_shards_in_both_views(tmp_path, month, revision):
    base = tmp_path / "national" / V
    base.mkdir(parents=True)
    (base.parent / "active.txt").write_text(V)
    (base / "manifest.json").write_text("{}")
    common = dict(
        source_id="trade_jp_estat", month=month, flow="export", reporter="JP", partner="US"
    )
    pd.DataFrame(
        [
            dict(common, native_code="854232" + k, label="Unspecified ICs", usd=v)
            for k, v in [("911", 80), ("100", 20)]
        ]
    ).to_parquet(base / f"detail_JP_{month}.parquet")
    pd.DataFrame(
        [dict(common, hs6="854232", usd=100.0, euros=None, kg=None, revision=revision)]
    ).to_parquet(base / f"panel_JP_{month}.parquet")
    (tmp_path / "history").mkdir()
    (tmp_path / "history/active.txt").write_text(V)
    app = create_app(
        repo_root=Path(__file__).resolve().parents[1],
        data_dir=tmp_path,
        backups_dir=tmp_path / "backups",
    )
    with TestClient(app) as client:
        mix = client.get("/api/industry/mix").json()
        assert mix["national_vintage"] == V and mix["cn8_vintage"] is None
        assert {r["native_code"] for r in mix["rows"]} == {"854232911", "854232100"}
        corridor = client.get("/api/overview/history?corridor=JPN-USA").json()
        for rows in [mix["rows"], corridor["memory_detail"]]:
            assert {r["label"]: r["usd"] for r in rows} == {"DRAM": 80, "Unmounted memory": 20}


def test_resume_after_failure_and_seed(tmp_path, monkeypatch):
    monkeypatch.setenv("US_CENSUS_API_KEY", "offline-fixture")
    registry = build_default_registry()
    seen = []

    def get(url, params, headers):
        seen.append(params["time"])
        if fail and params["time"] == "2026-04":
            raise RuntimeError("interrupted")
        hs = params.get("I_COMMODITY", params.get("E_COMMODITY"))[:6]
        cols = params["get"].split(",")
        row = [hs + "0001", "DRAM", "5700", "CHINA", "12"]
        if "GEN_CIF_MO" in cols:
            row.append("13")
        return json.dumps([cols, row]).encode()

    old = "v20261231_015609"
    fail = False
    active = build(tmp_path, "2026-05", "2026-05", ["US"], get, registry, vintage=old)
    (active.parent / "active.txt").write_text(old)
    with pytest.raises(ValueError, match="active"):
        build(tmp_path, "2026-03", "2026-04", ["US"], get, registry, vintage=old)
    fail = True
    args = (tmp_path, "2026-03", "2026-04", ["US"], get, registry)
    with pytest.raises(RuntimeError, match="interrupted"):
        build(*args, vintage=V, seed_active=True)
    fail = False
    seen.clear()
    folder = build(*args, vintage=V, seed_active=True)
    assert set(seen) == {"2026-04"}
    assert set(json.loads((folder / "manifest.json").read_text())) == {
        "US_202603",
        "US_202604",
        "US_202605",
    }
    assert not (active / "panel_US_2026-03.parquet").exists()
    assert (active.parent / "active.txt").read_text() == old

    manifest = folder / "manifest.json"
    stats = json.loads(manifest.read_text())
    stats["US_202603"]["excluded"] = 1
    manifest.write_text(json.dumps(stats))
    seen.clear()
    build(*args, vintage=V, seed_active=True, release_resume=True)
    assert not seen
    (folder / "detail_US_2026-04.parquet").unlink()
    build(*args, vintage=V, seed_active=True, release_resume=True)
    assert set(seen) == {"2026-04"}
    seen.clear()
    build(*args, vintage=V, seed_active=True)
    assert set(seen) == {"2026-03"}


def test_sg_page_limit_no_partial_panel(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("scripts.refresh_national.historical_fx", lambda *a: {("2025-01", "SGD"): 1})

    def get(url, params, headers):
        return json.dumps({"Data": dict(id="T010001", rows=[], isMore=True, nextCursor="more")}).encode()

    with pytest.raises(ValueError, match="page limit"):
        build(
            tmp_path, "2025-01", "2025-01", ["SG"], get, build_default_registry(), vintage=V, max_pages=1
        )
    assert "page 1/1" in capsys.readouterr().out
    assert not list(tmp_path.rglob("panel_*.parquet"))
    assert not list(tmp_path.rglob("manifest.json"))


def test_hk_world_never_enters_bilateral(tmp_path, monkeypatch):
    monkeypatch.setattr("scripts.refresh_national.historical_fx", lambda *a: {("2025-01", "HKD"): 1})

    def get(url, params, headers):
        item = dict(
            period="202501",
            freq="M",
            ttype=params["ttype"],
            sv="VCm",
            code=params["code"],
            unitEN="HKD",
            figure="50",
        )
        return json.dumps(
            {"header": {"status": {"code": 0}, "count": {"noOfRecords": 1}}, "dataSet": [item]}
        ).encode()

    folder = build(tmp_path, "2025-01", "2025-01", ["HK"], get, build_default_registry(), vintage=V)
    assert set(pd.read_parquet(folder / "world_HK_2025-01.parquet").partner_native) == {"W00"}
    assert not list(folder.glob("panel_*"))


def test_phison_only_from_otc(tmp_path):
    def handle(req):
        otc = req.url.host == "www.tpex.org.tw"
        return httpx.Response(
            200,
            json=[
                {"公司代號": "8299", "資料年月": "11510", "營業收入-當月營收": "123" if otc else "999"}
            ],
        )

    with httpx.Client(transport=httpx.MockTransport(handle)) as c:
        rows, coverage = fetch_twse(c, tmp_path, "2026-12-31")
    assert len(rows) == 1 and rows[0]["value"] == 123000 and rows[0]["period"] == "2026-10-01"
    assert rows[0]["source"] == "TPEx MOPS"
    assert next(r for r in coverage if r["company"] == "Phison")["record_count"] == 1


def test_disclosure_cli_loads_local_env_before_coverage(monkeypatch, tmp_path):
    import sys
    from scripts import refresh_disclosures as command

    monkeypatch.setattr(sys, "argv", ["refresh_disclosures.py", "--root", str(tmp_path)])
    monkeypatch.setattr(command, "ROOT", tmp_path)
    keys = ("SEC_USER_AGENT", "KR_DART_API_KEY", "JP_EDINET_API_KEY")
    for key in keys:
        monkeypatch.setenv(key, "test")
        monkeypatch.delenv(key)
    (tmp_path / ".env").write_text("".join(key + "=fixture\n" for key in keys))
    monkeypatch.setattr(command, "fetch_twse", lambda *args: ([], []))
    monkeypatch.setattr(command, "fetch_skhynix", lambda *args: ([], {"status": "unavailable"}))
    assert command.main() == 0
    body = (tmp_path / "disclosures/active.json").read_text(encoding="utf8")
    assert "key_required" not in body and "fixture" not in body


def test_comtrade_retry_respects_request_budget(monkeypatch, tmp_path):
    import requests
    from memory_intel.orchestration import asia

    monkeypatch.setenv("UN_COMTRADE_API_KEY", "test-marker")
    monkeypatch.setattr(asia.time, "sleep", lambda delay: None)
    calls = []

    def timeout(*args, **kwargs):
        calls.append(True)
        raise requests.exceptions.ReadTimeout()

    monkeypatch.setattr(requests.Session, "get", timeout)
    with pytest.raises(RuntimeError, match="Call limit"):
        asia.build_asia(tmp_path, reporters=["HK"], max_calls=1)
    assert len(calls) == 1
