import json
import tarfile

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml

from scripts import action_data as job


def test_national_audit_and_checkpoint(tmp_path):
    folder = tmp_path / "national/v20261231_120000"
    folder.mkdir(parents=True)
    report = {}
    for rep, source in job.SOURCES.items():
        rows = pa.table(dict(month=["2026-10"] * 2, source_id=[source] * 2,
                             flow=["import", "export"], usd=[0., 5.]))
        for kind in ("panel", "detail"):
            pq.write_table(rows, folder / f"{kind}_{rep}_2026-10.parquet")
        report[rep + "_202610"] = dict(panel=2, detail=2, imports=1)
    (folder / "manifest.json").write_text(json.dumps(report))
    (folder / "panel_comtrade_monthly.parquet").touch()
    job.audit(folder, ["2026-10"])
    target = tmp_path / "candidate.tgz"
    job.archive(tmp_path, folder, target, False)
    with tarfile.open(target) as tar:
        assert len(tar.getnames()) == 5
        assert not any("comtrade" in n or "active" in n for n in tar.getnames())
    pq.write_table(rows, folder / "panel_JP_2026-10.parquet")
    with pytest.raises(ValueError, match="Invalid panel_JP"):
        job.audit(folder, ["2026-10"])


def test_action_is_manual_and_only_uploads_ciphertext():
    workflow = (job.ROOT / ".github/workflows/data.yml").read_text()
    config = yaml.load(workflow, Loader=yaml.BaseLoader)
    assert list(config["on"]) == ["workflow_dispatch"]
    assert set(config["permissions"].values()) == {"read"}
    assert "UN_COMTRADE" not in workflow
    assert config["jobs"]["build"]["steps"][-1]["with"]["path"] == "sealed/*.gpg"
    assert len(job.months("2026-10")) == 58
    with pytest.raises(ValueError):
        job.months("2026-13")


def test_release_only_contains_active_files(tmp_path):
    folder = tmp_path / "national/v20261231_120000"
    folder.mkdir(parents=True)
    (folder / "manifest.json").write_text("{}")
    (folder.parent / "active.txt").write_text(folder.name)
    (tmp_path / "disclosures").mkdir()
    (tmp_path / "disclosures/active.json").write_text("{}")
    for name, version in [("policy", "p20261231_120000_123456.json"),
                          ("context", "v20261231_120000")]:
        root = tmp_path / name
        root.mkdir()
        (root / "active.txt").write_text(version)
        (root / (version.removesuffix(".json") + ".json")).write_text("{}")
        (root / "private.json").touch()
    target = tmp_path / "ready.tgz"
    job.archive(tmp_path, folder, target, True)
    with tarfile.open(target) as tar:
        assert len(tar.getnames()) == 7
        assert not any("private" in name for name in tar.getnames())


def test_deep_history_windows_and_resume(tmp_path):
    plan = job.windows("2013-01", "2026-10")
    assert len(plan["US"]) == 166 and plan["US"][0] == "2013-01"
    assert len(plan["JP"]) == 118 and plan["JP"][0] == "2017-01"
    assert job.windows("2013-01", "2013-01", True) == {"US": ["2013-01"]}
    assert job.windows("2013-01", "2017-01", True) == {"US": ["2017-01"], "JP": ["2017-01"]}
    (tmp_path / "manifest.json").write_text(json.dumps({"US_201301": {}, "JP_201701": {}}))
    job.validate_resume(tmp_path, plan)
    with pytest.raises(ValueError, match="outside"):
        job.validate_resume(tmp_path, job.windows("2022-01", "2026-10"))


def test_japanese_schedule_boundaries_and_archived_labels():
    from memory_intel.orchestration.national import detail_label, memory_label
    args = ("trade_jp_estat", "export", "854232911")
    for month in ("2006-12", "2010-13", "2027-01"):
        assert memory_label(*args, "", month) == "Unspecified ICs"
    assert memory_label(*args, "ダイナミック", "2017-01") == "DRAM"
    for month in ("2007-01", "2011-12", "2012-01", "2016-12", "2017-01", "2021-12"):
        assert detail_label(*args, "Unspecified ICs", month) == "DRAM"
        assert detail_label(args[0], "import", args[2], "Unspecified ICs", month) == "Unspecified ICs"
        assert detail_label(args[0], "import", "854232031", "", month) == "Flash"
        assert detail_label(args[0], "export", "854232919", "", month) == "Other RAM"
    assert detail_label(*args, "Unspecified ICs", "2022-01") == "DRAM"


def test_release_inventory_detects_panel_filter_losses(tmp_path):
    plan = {"JP": ["2026-10"]}
    path = tmp_path / "panel_JP_2026-10.parquet"
    row = dict(month="2026-10", reporter="JP", partner="US", revision="HS2022",
               flow="export", hs6="854232", source_id="trade_jp_estat", usd=1.0)
    (tmp_path / "manifest.json").write_text(json.dumps({"JP_202610":{"panel":2}}))
    pq.write_table(pa.Table.from_pylist([row, dict(row, flow="import", usd=0.)]), path)
    assert job.verify_pair_inventory(tmp_path, plan)["reported_zero"] == 1
    pq.write_table(pa.Table.from_pylist([row, dict(row, partner="WW")]), path)
    with pytest.raises(ValueError, match="declarations lost"):
        job.verify_pair_inventory(tmp_path, plan)
    (tmp_path / "panel_JP_2026-09.parquet").touch()
    with pytest.raises(ValueError, match="Unexpected national panel set"):
        job.verify_pair_inventory(tmp_path, plan)


def test_independent_reporter_endpoints():
    plan = job.windows("2013-01", "2026-10", jp_end="2026-11")
    assert len(plan["US"]) == 166 and plan["US"][-1] == "2026-10"
    assert len(plan["JP"]) == 119 and plan["JP"][-1] == "2026-11"
    assert job.windows("2013-01", "2026-10", True, "2026-11") == {
        "US": ["2026-10"], "JP": ["2026-11"]}
    with pytest.raises(ValueError):
        job.windows("2013-01", "2026-10", jp_end="2026-13")


def test_japan_provisional_scope(tmp_path):
    from fastapi.testclient import TestClient
    from memory_intel.api.app import create_app
    from memory_intel.orchestration.jp_trade import release_status

    eu = tmp_path / "history/v20261231_010203"
    jp = tmp_path / "national/v20261231_010204"
    for folder in (eu, jp):
        folder.mkdir(parents=True)
        (folder.parent / "active.txt").write_text(folder.name)
    base = dict(month="2026-10", hs6="854232", reporter="DE", partner="US", flow="export",
                revision="HS2022", usd=10., euros=9., kg=None)
    pq.write_table(pa.Table.from_pylist([base]), eu / "panel_test.parquet")
    imports = dict(base, month="2026-11", reporter="JP", source_id="trade_jp_estat",
                   flow="import", euros=None)
    table = pa.Table.from_pylist([imports, dict(imports, flow="export", partner="DE")])
    for kind in ("panel", "detail"):
        pq.write_table(table, jp / f"{kind}_JP_2026-11.parquet")
    manifest = {"JP_202611": dict(panel=2, detail=2, imports=1)}
    file = jp / "manifest.json"
    file.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="publication status"):
        job.audit(jp, {"JP": ["2026-11"]})
    manifest["JP_202611"]["publication"] = release_status("2026-11")
    file.write_text(json.dumps(manifest))
    job.audit(jp, {"JP": ["2026-11"]})
    (jp / "detail_JP_2026-11.parquet").unlink()
    client = TestClient(create_app(data_dir=tmp_path))
    def get(query):
        response = client.get("/api/overview/history?" + query)
        assert response.status_code == 200, response.text
        return response.json()
    assert get("date_to=2026-10")["provisional_jp_imports"] == []
    assert get("compact=true")["provisional_jp_imports"] == ["2026-11"]
    assert get("corridor=JPN-DEU")["provisional_jp_imports"] == []
    pair = get("corridor=JPN-USA")
    assert pair["provisional_jp_imports"] == ["2026-11"]
    assert pair["rows"][0]["importer_evidence"]["publication_status"] == "provisional_9_digit"
    assert client.get("/api/coverage/summary").json()["provisional_jp_imports"] == ["2026-11"]
    assert client.get("/api/coverage/summary?hs6=848620").json()["provisional_jp_imports"] == []


def test_bootstrap_preflights_all_years_before_requests(tmp_path, monkeypatch):
    called = []
    monkeypatch.setattr(job.httpx, "get", lambda *a, **kw: called.append(a))
    with pytest.raises(ValueError, match="No verified Japanese commodity tables"):
        job.bootstrap(tmp_path, ["2026-12", "2027-01"])
    assert not called
    assert not (tmp_path / "estat_metadata").exists()


def test_action_data_isolates_held_jp_from_us_and_withholds_promotion(tmp_path, monkeypatch, capsys):
    import sys

    monkeypatch.chdir(tmp_path)
    events = []
    monkeypatch.setattr(job, "latest_completed_month", lambda now=None: "2027-01")
    monkeypatch.setattr(
        job,
        "bootstrap",
        lambda root, periods, all_p=False: events.append(("bootstrap", list(periods))),
    )
    monkeypatch.setattr(
        job,
        "run",
        lambda script, *args: (
            events.append(("run", script, args[args.index("--reporters") + 1], args[1], args[3])),
            (tmp_path / "data/national").mkdir(parents=True, exist_ok=True),
        ),
    )
    monkeypatch.setattr(job, "audit", lambda folder, plan, *a: events.append(("audit", dict(plan))))
    monkeypatch.setattr(job, "verify_pair_inventory", lambda folder, plan: events.append(("inventory", dict(plan))))
    monkeypatch.setattr(job, "archive", lambda root, folder, target, ready: events.append(("archive", target, ready)))

    # Smoke mode: JP 2027-01 held, US 2027-01 still runs, no JP requests made.
    monkeypatch.setattr(sys, "argv", ["action_data.py", "--start", "2022-01", "--end", "2027-01", "--smoke"])
    job.main()
    out = capsys.readouterr().out
    assert "::warning::" in out and "2027-01" in out
    assert not any(e[0] == "bootstrap" for e in events)
    assert any(e[0] == "run" and e[2] == "US" and e[4] == "2027-01" for e in events)
    assert not any(e[0] == "run" and e[2] == "JP" for e in events)

    # Release mode: US runs before verified JP, held JP 2027-01 skipped, checkpoint only, no active.txt.
    events.clear()
    monkeypatch.setattr(job.time, "strftime", lambda *a: "20270201_000000")
    monkeypatch.setattr(
        job,
        "run",
        lambda script, *args: (
            events.append(("run", args[args.index("--reporters") + 1], args[1], args[3])),
            (tmp_path / "data/national/v20270201_000000").mkdir(parents=True, exist_ok=True),
        ),
    )
    monkeypatch.setattr(sys, "argv", ["action_data.py", "--start", "2022-01", "--end", "2027-01"])
    with pytest.raises(ValueError, match="no release promoted"):
        job.main()
    out = capsys.readouterr().out
    assert "::warning::" in out and "2027-01" in out
    run_reporters = [e[1] for e in events if e[0] == "run"]
    assert run_reporters[0] == "US"
    assert ("bootstrap", [p for p in job.months("2026-12", "2022-01")]) in events
    assert not any(e[0] == "run" and e[1] == "JP" and e[3] == "2027-01" for e in events)
    assert ("archive", "checkpoint.tar.gz", False) in events
    assert not (tmp_path / "data/national/active.txt").exists()


def test_refresh_national_preflights_jp_and_isolates_from_us(tmp_path, monkeypatch, capsys):
    from datetime import date
    from memory_intel.ingestion.registry import build_default_registry
    from scripts import refresh_national as rn

    monkeypatch.setenv("US_CENSUS_API_KEY", "offline-fixture")
    monkeypatch.setenv("JAPAN_ESTAT_APP_ID", "offline-jp")
    registry = build_default_registry()
    requested_hosts = []

    def get(url, params, headers):
        requested_hosts.append((url, dict(params)))
        if "api.census.gov" in url:
            hs = params.get("I_COMMODITY", params.get("E_COMMODITY"))[:6]
            cols = params["get"].split(",")
            row = [hs + "0001", "DRAM", "5700", "CHINA", "12"]
            if "GEN_CIF_MO" in cols:
                row.append("13")
            return json.dumps([cols, row]).encode()
        raise AssertionError(f"Unexpected non-US request: {url}")

    # JP-only unverified month raises before any HTTP/FX request.
    with pytest.raises(ValueError, match="No verified Japanese commodity tables"):
        rn.build(
            tmp_path, "2027-01", "2027-01", ["JP"], get, registry,
            vintage="v20270201_000000", now=date(2027, 2, 1),
        )
    assert not requested_hosts

    # JP + US: JP 2027-01 held with warning, US 2027-01 still succeeds, no JP/FX request made.
    folder = rn.build(
        tmp_path, "2027-01", "2027-01", ["JP", "US"], get, registry,
        vintage="v20270201_000001", now=date(2027, 2, 1),
    )
    out = capsys.readouterr().out
    assert "::warning::" in out and "2027-01" in out
    assert requested_hosts and all("api.census.gov" in url for url, _ in requested_hosts)
    assert "US_202701" in json.loads((folder / "manifest.json").read_text())
    assert "JP_202701" not in json.loads((folder / "manifest.json").read_text())


def test_refresh_national_promote_blocked_when_jp_held(tmp_path, monkeypatch):
    import sys
    from scripts import refresh_national as rn

    monkeypatch.setattr(rn, "ROOT", tmp_path)
    monkeypatch.setattr(rn, "resolve_reporter_ends", lambda *a, **kw: {"US": "2027-01", "JP": "2027-01"})
    monkeypatch.setattr(rn, "build_default_registry", lambda: type("R", (), {"app_config": {"gate_status": {"gate_1_approved": True, "live_ingestion_enabled": True}}})())
    monkeypatch.setattr(rn, "check_global_gate", lambda *a: None)
    monkeypatch.setattr(rn, "build", lambda *a, **kw: tmp_path / "data/national/v20270201_000002")
    monkeypatch.setattr(sys, "argv", ["refresh_national.py", "--start", "2027-01", "--reporters", "US", "JP", "--promote", "--allow-live"])
    with pytest.raises(SystemExit, match="Held JP months"):
        rn.main()
    assert not (tmp_path / "data/national/active.txt").exists()
