import json

import pyarrow.parquet as pq
import pytest

from scripts.sg_candidate import split, write_candidate


def sample():
    return [dict(currency="SGD", table_id="T010001", period_native="2008 Jan", partner_name_native=market, trade_type_native=kind, product_code_native=code,
                 value=value) for market in ("WORLD", "MAINLAND CHINA", "ASEAN")
            for code in ("854232", "85423200")
            for kind, value in (("MERCHANDISE IMPORTS", 0), ("DOMESTIC EXPORTS", 2),
                                ("RE-EXPORTS", 5), ("MERCHANDISE EXPORTS", 7))]


def test_candidate_round_trip_and_no_activation(tmp_path):
    root = tmp_path / "candidate"
    report = write_candidate(root, [("2008-01", sample(), ["digest"], .75)], {"classification": "AHTN2022"})
    assert not report["review_months"]
    assert report["totals"] == {"panel": 2, "reexports": 1, "evidence": 24}
    assert json.loads((root / "manifest.json").read_text())["status"] == "research_only"
    assert not list(tmp_path.rglob("active.txt"))
    panel = pq.read_table(root / "panel_SG_2008-01.parquet").to_pylist()
    assert [(r["partner"], r["flow"], r["usd"], r["revision"]) for r in panel] == [
        ("CN", "import", 0, "HS2022"), ("CN", "export", 1500, "HS2022")]
    assert panel[1]["re_export_flag"] == "direct_only"
    assert pq.read_table(root / "reexports_SG_2008-01.parquet")["usd"].to_pylist() == [3750]


def test_no_guessing_legacy_codes_or_replacing_disputed_exports():
    rows = sample()
    rows.extend([dict(r, partner_name_native="182") for r in rows[:8]])
    for row in rows:
        if row["partner_name_native"] == "MAINLAND CHINA" and row["trade_type_native"] == "MERCHANDISE EXPORTS":
            row["value"] = 8
    groups, report = split(rows, "2008-01", .75)
    assert set(report["review"]) == {"unassigned", "world", "components"}
    assert report["unmatched"] == ["182"]
    assert all(r["partner"] is None for r in groups["evidence"] if r["market"] == "182")
    assert groups["panel"][1]["native_value"] == 2000
    assert groups["reexports"][0]["native_value"] == 5000


@pytest.mark.parametrize("fx", [0, float("nan"), -1])
def test_invalid_fx_fails(fx):
    with pytest.raises(ValueError):
        split(sample(), "2008-01", fx)


def test_candidate_rejects_wrong_period():
    with pytest.raises(ValueError, match="period mismatch"):
        split(sample(), "2008-02", .75)


def test_continental_residuals_are_neither_countries_nor_unknown_codes():
    rows = sample() + [dict(r, partner_name_native="OC AFRICA") for r in sample()[:8]]
    groups, report = split(rows, "2008-01", .75)
    assert report["residuals"] == ["OC AFRICA"] and report["unmatched"] == []
    assert len(groups["panel"]) == 2
    assert all(r["partner"] is None and r["role"] == "residual"
               for r in groups["evidence"] if r["market"] == "OC AFRICA")


def test_replay_detects_altered_panel_and_missing_month(tmp_path):
    from scripts.reconcile_sg import replay

    root = tmp_path / "candidate"
    write_candidate(root, [("2008-01", sample(), ["digest"], .75)], {"classification": "AHTN2022"})
    assert replay(root, "2008-01", "2008-01") == dict(months=1, world_pass=4, exact=2)
    with pytest.raises(ValueError, match="window"):
        replay(root, "2008-01", "2008-02")
    path = root / "panel_SG_2008-01.parquet"
    pq.write_table(pq.read_table(path).slice(0, 1), path)
    with pytest.raises(ValueError, match="Replay"):
        replay(root, "2008-01", "2008-01")


def test_replay_keeps_missing_components_distinct_from_rounding():
    from scripts.reconcile_sg import inspect_month

    groups, _ = split(sample(), "2008-01", .75)
    rows = groups["evidence"]
    for r in rows:
        if r["kind"] == "DOMESTIC EXPORTS" and r["role"] == "partner":
            r["native_sgd"] = None
        if r["kind"] == "RE-EXPORTS" and r["role"] == "world":
            r["native_sgd"] += 1000
    counts = inspect_month(rows)
    assert counts["missing_domestic_positive_over_1pct"] == 1
    assert counts["rounding_compatible_unconfirmed_negative_over_1pct"] == 1
    assert counts["world_incomplete"] == counts["world_outside"] == 1
    rows.append(dict(rows[0], role="residual", kind="RE-EXPORTS", market="OC ASIA", native_sgd=1000))
    assert inspect_month(rows)["world_pass"] == 3


def test_archived_single_component_within_tolerance_is_now_queued(tmp_path):
    from scripts.reconcile_sg import replay
    from memory_intel.orchestration.singstat_audit import component_checks

    rows = [r for r in sample() if r["trade_type_native"] != "DOMESTIC EXPORTS"]
    for r in rows:
        if r["trade_type_native"] == "RE-EXPORTS":
            r["value"] = 100
        if r["trade_type_native"] == "MERCHANDISE EXPORTS":
            r["value"] = 101
    root = tmp_path / "archive"
    report = write_candidate(root, [("2008-01", rows, ["digest"], .75)], {"classification": "AHTN2022"})
    period = report["periods"][0]
    assert period["checks"]["exports"] == {"single_component_gap": 2}
    assert "components" in period["review"]
    assert period["discrepancies"][0]["signed_delta_sgd"] == "1000"
    report.pop("audit_version")
    period["checks"] = component_checks(rows, legacy=True)
    assert period["checks"]["exports"] == {"within_tolerance": 2}
    (root / "manifest.json").write_text(json.dumps(report), encoding="utf8")
    queue = []
    assert replay(root, "2008-01", "2008-01", queue)["review_months"] == 1
    assert len(queue) == 2 and queue[0]["missing"] == "DOMESTIC EXPORTS"
    assert not queue[0]["exceeds_one_percent"] and "signed_delta_sgd" not in queue[0]


def test_inclusive_world_counts_residuals_once_excludes_regions_and_hs8():
    rows = sample() + [dict(r, partner_name_native="OC ASIA") for r in sample()[:8]]
    for r in rows:
        if r["partner_name_native"] == "WORLD":
            r["value"] *= 2
    _, report = split(rows, "2008-01", .75)
    assert "review" in report["mapped_hs6_checks"].values()
    assert set(report["inclusive_hs6_checks"].values()) == {"within_one_percent"}
    assert "world" not in report["review"]
    rows[-2]["value"] = None
    _, report = split(rows, "2008-01", .75)
    assert "world" not in report["review"]  # HS8 never enters the HS6 sum
    rows[-6]["value"] = None
    assert "world" in split(rows, "2008-01", .75)[1]["review"]
