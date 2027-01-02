"""Offline tests for Eurostat Comext history parsing and DuckDB querying."""

from __future__ import annotations

import json
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from memory_intel.orchestration.history import parse_panel, query_cn8_breakdown, query_history


def _cell(
    time: str,
    reporter: str,
    partner: str,
    product: str,
    flow: str,
    indicator: str,
    value: float | None,
    *,
    freq: str = "M",
    status_flag: str | None = None,
) -> dict:
    return {
        "freq": freq,
        "time": time,
        "reporter": reporter,
        "partner": partner,
        "product": product,
        "flow": flow,
        "indicators": indicator,
        "value": value,
        "status_flag": status_flag,
    }


def test_parse_panel_filters_aggregates_and_maps_revisions() -> None:
    fx = {"2021-12": 1.13, "2022-01": 1.10}
    cells = [
        _cell("2021-12", "NL", "KR", "854232", "1", "VALUE_IN_EUROS", 1000.0),
        _cell("2021-12", "NL", "KR", "854232", "1", "QUANTITY_IN_100KG", 2.0),
        _cell("2022-01", "NL", "TW", "854232", "2", "VALUE_IN_EUROS", 500.0),
        # Aggregate / non-bilateral partner codes must be excluded
        _cell("2022-01", "NL", "EU", "854232", "1", "VALUE_IN_EUROS", 999.0),
        _cell("2022-01", "NL", "QW", "854232", "1", "VALUE_IN_EUROS", 999.0),
        _cell("2022-01", "NL", "XX", "854232", "1", "VALUE_IN_EUROS", 999.0),
        _cell("2022-01", "NL", "EXT_EU27_2020", "854232", "1", "VALUE_IN_EUROS", 999.0),
        # Missing / suppressed observation
        _cell("2022-01", "NL", "JP", "854232", "1", "VALUE_IN_EUROS", None, status_flag=":"),
        # Non-monthly row
        _cell("2022-01", "NL", "JP", "854232", "1", "VALUE_IN_EUROS", 100.0, freq="A"),
        # QA (Qatar) is a valid ISO-2 partner despite starting with Q
        _cell("2022-01", "NL", "QA", "854232", "1", "VALUE_IN_EUROS", 200.0),
    ]
    rows = list(parse_panel(cells, fx))
    assert len(rows) == 3

    by_partner = {r["partner"]: r for r in rows}
    assert by_partner["KR"]["revision"] == "HS2017"
    assert by_partner["KR"]["flow"] == "import"
    assert by_partner["KR"]["usd"] == pytest.approx(1130.0)
    assert by_partner["KR"]["kg"] == pytest.approx(200.0)

    assert by_partner["TW"]["revision"] == "HS2022"
    assert by_partner["TW"]["flow"] == "export"
    assert by_partner["TW"]["usd"] == pytest.approx(550.0)
    assert by_partner["TW"]["kg"] is None

    assert by_partner["QA"]["usd"] == pytest.approx(220.0)


def test_parse_panel_rejects_duplicate_and_negative_values() -> None:
    fx = {"2022-01": 1.1}
    dup = [
        _cell("2022-01", "NL", "KR", "854232", "1", "VALUE_IN_EUROS", 10.0),
        _cell("2022-01", "NL", "KR", "854232", "1", "VALUE_IN_EUROS", 20.0),
    ]
    with pytest.raises(ValueError, match="Duplicate"):
        list(parse_panel(dup, fx))

    neg = [_cell("2022-01", "NL", "KR", "854232", "1", "VALUE_IN_EUROS", -1.0)]
    with pytest.raises(ValueError, match="Invalid Comext amount"):
        list(parse_panel(neg, fx))


def test_query_history_missing_and_invalid_pointer(tmp_path: Path) -> None:
    assert query_history(tmp_path, "NL", "854232", "import") == {"series": [], "partners": []}

    pointer = tmp_path / "history" / "active.txt"
    pointer.parent.mkdir(parents=True)
    pointer.write_text("../escape", encoding="ascii")
    with pytest.raises(ValueError, match="Invalid history pointer"):
        query_history(tmp_path, "NL", "854232", "import")


def test_query_history_returns_series_partners_and_null_unit_value(tmp_path: Path) -> None:
    vintage = "v20261229_000000"
    folder = tmp_path / "history" / vintage
    folder.mkdir(parents=True)
    (tmp_path / "history" / "active.txt").write_text(vintage, encoding="ascii")
    (folder / "manifest.json").write_text(
        json.dumps(
            {
                "vintage": vintage,
                "data_label": "REAL_PARTIAL",
                "is_synthetic": False,
                "sources": [{"key": "panel_2025-01"}],
            }
        ),
        encoding="utf-8",
    )
    rows = [
        {
            "month": "2024-01",
            "reporter": "NL",
            "partner": "KR",
            "hs6": "854232",
            "flow": "import",
            "revision": "HS2022",
            "euros": 100.0,
            "usd": 110.0,
            "kg": 10.0,
        },
        {
            "month": "2025-01",
            "reporter": "NL",
            "partner": "KR",
            "hs6": "854232",
            "flow": "import",
            "revision": "HS2022",
            "euros": 200.0,
            "usd": 220.0,
            "kg": 20.0,
        },
        {
            "month": "2025-01",
            "reporter": "NL",
            "partner": "TW",
            "hs6": "854232",
            "flow": "import",
            "revision": "HS2022",
            "euros": 100.0,
            "usd": 110.0,
            "kg": None,
        },
    ]
    pq.write_table(pa.Table.from_pylist(rows), folder / "panel_2024-01.parquet")

    all_res = query_history(tmp_path, "NL", "854232", "import")
    assert all_res["vintage"] == vintage
    assert all_res["scope"] == {
        "reporter_count": 1,
        "first_month": "2024-01",
        "last_month": "2025-01",
        "source_count": 1,
    }
    assert all_res["series"] == [
        ("2024-01", "HS2022", 110.0, 100.0, 11.0),
        ("2025-01", "HS2022", 330.0, 100.0, 11.0),
    ]
    assert all_res["partners"] == [
        ("KR", 220.0, 110.0),
        ("TW", 110.0, None),
    ]

    tw_res = query_history(tmp_path, "NL", "854232", "import", "TW")
    assert tw_res["series"] == [
        ("2024-01", "HS2022", None, None, None),
        ("2025-01", "HS2022", 110.0, 33.33, None),
    ]


def test_history_weights_match_values_across_shard_schemas(tmp_path: Path) -> None:
    folder = tmp_path / "history" / "v20270102_000001"
    folder.mkdir(parents=True)
    (folder.parent / "active.txt").write_text(folder.name)
    (folder / "manifest.json").write_text("{}")
    base = dict(month="2007-06", revision="HS2007", reporter="SE", flow="export", hs6="854232")
    legacy = [dict(base, partner="JO", usd=0.0, kg=600.0),
              dict(base, partner="DE", usd=700.0, kg=100.0)]
    recent = [dict(base, partner="GB", usd=300.0, kg=1.0, kg_estimated=True),
              dict(base, partner="FR", usd=400.0, kg=0.0, kg_estimated=False),
              dict(base, partner="NL", usd=200.0, kg=None, kg_estimated=False)]
    for name, rows in (("legacy", legacy), ("recent", recent)):
        pq.write_table(pa.Table.from_pylist(rows), folder / f"{name}.parquet")
    args = tmp_path, "SE", "854232", "export"
    assert query_history(*args)["series"] == [("2007-06", "HS2007", 1600.0, 100.0, 1.0)]
    assert query_history(*args, "JO")["series"][0][-1] == 0.0
    for partner in ("GB", "FR", "NL"):
        assert query_history(*args, partner)["series"][0][-1] is None


def test_query_cn8_breakdown_keeps_detail_separate(tmp_path: Path) -> None:
    assert query_cn8_breakdown(tmp_path) == []
    vintage = "v20261229_000000_cn"
    folder = tmp_path / "cn8" / vintage
    folder.mkdir(parents=True)
    (tmp_path / "cn8" / "active.txt").write_text(vintage, encoding="ascii")
    (folder / "manifest.json").write_text(json.dumps({"vintage": vintage}), encoding="utf-8")
    pq.write_table(pa.Table.from_pylist([
        {"month": "2025-01", "reporter": "NL", "partner": "KR", "cn8": "85423231", "flow": "import", "usd": 40.0},
        {"month": "2025-01", "reporter": "NL", "partner": "KR", "cn8": "85423245", "flow": "import", "usd": 60.0},
    ]), folder / "panel_2025-01.parquet")
    result = query_cn8_breakdown(tmp_path)
    assert [(r["label"], r["share_pct"]) for r in result] == [("SRAM", 60), ("DRAM", 40)]
    assert (result[0]["imports"], result[0]["exports"]) == (60, 0)
    assert result[0]["start"] == result[0]["end"] == "2025-01"
    from memory_intel.orchestration.history import query_cn8_report

    parent = tmp_path / "hs6.parquet"
    row = dict(month="2025-01", reporter="NL", partner="KR", hs6="854232", flow="import", usd=90.)
    pq.write_table(pa.Table.from_pylist([
        row, dict(row, partner="TW", usd=10.), dict(row, month="2024-12"),
        dict(row, hs6="852351"), dict(row, flow="export"),
    ]), parent)
    detail, checks = query_cn8_report(tmp_path, parent_files=[str(parent)])
    assert detail[1]["capacity"] == [
        {"code": "85423231", "above_512_mbit": False, "imports": 40., "exports": 0.}
    ]
    # Equal aggregate values must not cancel opposing bilateral discrepancies.
    assert checks == {"imports": {
        "months": 1, "parent": 100., "detail": 100., "shortfall": 10., "excess": 10.,
    }}
    assert query_cn8_breakdown(tmp_path, date_to="2024-12") == []
    assert query_cn8_breakdown(tmp_path, date_from="2025-02") == []
    from memory_intel.orchestration.history import CN8_LABELS, SUBCODES
    assert [CN8_LABELS.get(code, "Other memory") for code in sorted(SUBCODES)] == [
        "Multi-component ICs", "Multichip ICs", "DRAM", "DRAM", "SRAM",
        "UV EPROM", "Flash", "Flash", "Non-flash EEPROM", "Unspecified ICs",
    ]


def test_australia_primary_code_wins_over_territorial_aliases(tmp_path: Path) -> None:
    from memory_intel.api.app import _load_geojson_iso2_to_adm0

    path = tmp_path / "countries.geojson"
    for codes in (["ATC", "AUS", "IOA"], ["AUS", "IOA", "ATC"]):
        path.write_text(json.dumps({"features": [
            {"properties": {"ADM0_A3": code, "ISO_A2_EH": "AU",
                            "ISO_A2": "AU" if code == "AUS" else "-99"}}
            for code in codes
        ]}), encoding="utf-8")
        assert _load_geojson_iso2_to_adm0(path)["AU"]["iso3"] == "AUS"


@pytest.mark.parametrize("failure", [None, "missing_product", "duplicate_fx"])
def test_comext_proxy_batches_are_separate_and_atomic(tmp_path, monkeypatch, failure):
    import httpx
    from memory_intel.orchestration import history
    from memory_intel.orchestration.asia import PROXIES

    registry = history.build_default_registry()
    adapter = registry.create_adapter(history.COMEXT)
    monkeypatch.setattr(type(adapter), "parse", lambda self, raw: json.loads(raw)["cells"])
    monkeypatch.setattr(history.time, "sleep", lambda delay: None)
    monkeypatch.setattr(history, "REPORTERS", ["FR"])
    requests = []

    def get(client, url, params):
        if url == history.ECB:
            csv = "TIME_PERIOD,OBS_VALUE\n" + "".join(f"2025-0{i},1.2\n" for i in range(1, 5))
            return httpx.Response(200, text=csv + ("2025-01,1.3\n" if failure == "duplicate_fx" else ""))
        products = params["product"]
        requests.append((len(params["time"]), len(products)))
        cells = [_cell(m, "FR", "JP", hs, "2", "VALUE_IN_EUROS", 10)
                 for m in params["time"] for hs in products
                 if not (failure == "missing_product" and hs == "848620" and m == "2025-04")]
        return httpx.Response(200, json={"dimension": {"product": {"category": {}}}, "cells": cells})

    monkeypatch.setattr(history.httpx.Client, "get", get)
    directory = tmp_path / "history"
    directory.mkdir()
    pointer = directory / "active.txt"
    pointer.write_text("previous")
    args = dict(allow_live=True, start_year=2025, end="2025-04", include_proxies=True)
    if failure:
        with pytest.raises(ValueError, match="product month|Duplicate monthly"):
            history.build_history(tmp_path, **args)
        assert pointer.read_text() == "previous"
        return
    folder = directory / history.build_history(tmp_path, **args)
    assert pointer.read_text() == folder.name
    assert requests == [(4, 3), (3, 4), (1, 4)]
    manifest = json.loads((folder / "manifest.json").read_text())
    assert manifest["rows"] == 28 and not manifest["missing"]
    for name in manifest["files"]:
        table = pq.read_table(folder / name)
        assert set(table["hs6"].to_pylist()) == set(PROXIES if "proxy" in name else history.PRODUCTS)
        assert set(table["usd"].to_pylist()) == {12.0}


def test_historical_antilles_preserved_outside_modern_pair_files(tmp_path):
    from memory_intel.orchestration.history import separate_historical_groups
    import hashlib

    records = list(parse_panel([
        _cell("2012-12", "FR", "AN", "848620", "2", "VALUE_IN_EUROS", 0),
        _cell("2012-12", "FR", "AN", "847150", "1", "VALUE_IN_EUROS", 10),
        _cell("2012-12", "FR", "JP", "847150", "1", "VALUE_IN_EUROS", 20),
    ], {"2012-12": 1.2}))
    manifest = {"historical_groups": []}
    current = separate_historical_groups(records, tmp_path, "panel_proxy_2012-10", manifest)
    assert [r["partner"] for r in current] == ["JP"]
    entry, = manifest["historical_groups"]
    path = tmp_path / entry["path"]
    assert not list(tmp_path.glob("panel_*.parquet"))
    assert entry["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert entry["rows"] == 2 and entry["code"] == "AN"
    assert pq.read_table(path)["usd"].to_pylist() == [0, 12]
    for invalid in (dict(records[0], month="2013-01"), dict(records[0], source_id="other")):
        with pytest.raises(ValueError, match="unexpected AN"):
            separate_historical_groups([invalid], tmp_path, "panel_2013-01", manifest)
