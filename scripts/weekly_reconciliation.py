"""Reconcile pinned public-source archives. This job never promotes a vintage."""
import json
from pathlib import Path

import duckdb

from scripts.action_data import audit as audit_national, windows
from scripts.audit_pairs import audit
from scripts.stage_japan import MONTHS, VINTAGE
from memory_intel.orchestration.revisions import check_release
from memory_intel.orchestration.company_coverage import REQUIRED, company_coverage


def compare_signals(db, current, observations, previous=None):
    """A missing declaration is not evidence that a discrepancy was resolved."""
    if previous is None:
        return {"baseline": db.execute("SELECT count(*) FROM read_parquet(?)", [str(current)]).fetchone()[0]}
    rows = db.execute("""
        WITH prior AS (SELECT * FROM read_parquet(?)),
             latest AS (SELECT * FROM read_parquet(?)),
             observed AS (SELECT * FROM read_parquet(?)),
             changes AS (
                 SELECT CASE WHEN p.month IS NULL THEN 'new'
                             WHEN c.month IS NULL AND o.month IS NULL THEN 'lost_evidence'
                             WHEN c.month IS NULL THEN 'resolved'
                             WHEN c.comparison <> p.comparison THEN 'reclassified'
                             WHEN c.review_usd IS DISTINCT FROM p.review_usd THEN 'revised'
                             ELSE 'persistent' END AS status
                 FROM prior p FULL JOIN latest c USING (origin,destination,hs6,month)
                 LEFT JOIN observed o USING (origin,destination,hs6,month)
             )
        SELECT status,count(*) FROM changes GROUP BY status
    """, [str(previous), str(current), str(observations)]).fetchall()
    return dict(rows)


def check_classifications(db, files):
    invalid = db.execute("""
        SELECT count(*) FROM read_parquet(?, union_by_name=true)
        WHERE revision IS DISTINCT FROM CASE
          WHEN month < '2012-01' THEN 'HS2007'
          WHEN month < '2017-01' THEN 'HS2012'
          WHEN month < '2022-01' THEN 'HS2017'
          ELSE 'HS2022' END
    """, [files]).fetchone()[0]
    if invalid:
        raise ValueError(f"Unexpected HS edition on {invalid} declarations")


def historical_cn8(db, archives, history):
    from scripts.stage_cn8 import check_parents, controls, months, validate_month

    children = []
    rows = 0
    for first, last in [(2010, 2016), (2017, 2021)]:
        folder = archives / str(first) / "cn-private"
        dates = months(first, last)
        controls(folder, dates)
        files = json.loads((folder / "manifest.json").read_text())["files"]
        for month in dates:
            path = folder / f"detail_{month}.parquet"
            if path.name not in files:
                raise ValueError(f"Unverified CN8 detail for {month}")
            rows += validate_month(db, path, month)
            children.append(path)
    parents = check_parents(db, children, sorted(history.glob("panel_*.parquet")))
    if (len(children), rows, parents) != (144, 733292, 216435):
        raise ValueError("Historical CN8 totals differ from reviewed release")
    return dict(first="2010-01", last="2021-12", months=len(children), rows=rows, parents=parents)


def run(root, baseline, previous=None, *, archives=Path("archives")):
    def active(name):
        folder = root / name
        return folder / (folder / "active.txt").read_text().strip()

    national = active("national")
    history = active("history")
    plan = windows("2013-01", "2026-10", jp_end="2026-11")
    if national.name != VINTAGE:
        raise ValueError("Missing verified Japanese historical extension")
    plan["JP"] = MONTHS + plan["JP"]
    audit_national(national, plan, jp_all_products=True, jp_memory_only=MONTHS)
    meta = json.loads((history / "manifest.json").read_text())
    groups = meta["historical_groups"]
    if any(g["code"] != "AN" or g["last"] >= "2013-01" for g in groups):
        raise ValueError("Unexpected historical customs group")
    grouped = sum(g["rows"] for g in groups)
    if grouped + meta["rows"] != meta["parsed_rows"]:
        raise ValueError("Unaccounted EU declarations")
    output = root / "audit"
    summary = audit(root)
    if summary["unmapped"] or summary["reported"] != summary["mapped_declarations"]:
        raise ValueError("Unmapped declarations")
    stats = json.loads((national / "manifest.json").read_text())
    if summary["reported"] != meta["rows"] + sum(s["panel"] for s in stats.values()):
        raise ValueError("Archive row totals differ from the mapped inventory")
    us_checks = [s for key, row in stats.items() if key.startswith("US_") for s in row["world_checks"]]
    if len(us_checks) != 14 * len(plan["US"]) or any(
            s.get("status") not in {"within_tolerance", "both_zero"} for s in us_checks):
        raise ValueError("US World reconciliation incomplete")
    context = json.loads(active("context").with_suffix(".json").read_text(encoding="utf8"))
    disclosures = json.loads((root / "disclosures/active.json").read_text(encoding="utf8"))
    financial = company_coverage(context["financials"] + disclosures["records"])
    required = list(REQUIRED)
    missing = financial["missing_required"]
    if missing:
        raise ValueError(f"Missing company values for {missing}")
    issuer_rows = financial["issuers"]
    no_quarters = sum("quarterly" in r["no_revenue_bases"] for r in issuer_rows.values())
    holes = sum(len(s["gaps"]) for r in issuer_rows.values()
                for s in r["metrics"]["Revenue"] if s["basis"] == "quarterly")
    revisions = check_release(baseline, root, output / "revisions")
    with duckdb.connect(config={"threads": 2, "memory_limit": "512MB"}) as db:
        cn8 = historical_cn8(db, archives, history)
        check_classifications(db, [str(p) for folder in (national, history)
                                   for p in folder.glob("panel_*.parquet")])
        changes = compare_signals(db, output / "review_signals.parquet",
                                  output / "observations.parquet", previous)
        cases = db.execute("""
            SELECT origin,destination,hs6,month,gap_usd FROM read_parquet(?)
            WHERE comparison='same_revision' ORDER BY gap_usd DESC,month,origin,destination LIMIT 10
        """, [str(output / "review_signals.parquet")]).fetchall()
    disclosures_audit = revisions["disclosures"]
    lines = [
        "## Weekly trade reconciliation",
        f"Archives {history.name} and {national.name} cover {summary['first']} through {summary['last']}.",
        f"Japan includes {len(MONTHS)} months of HS 854232 only (2007–2016) and "
        f"{len(plan['JP']) - len(MONTHS)} months covering all seven products from 2017.",
        f"EU CN8 (2010–2021) reconciled {cn8['rows']:,} rows against {cn8['parents']:,} HS6 declarations. "
        "The separate modern CN8 check covers the reconstruction from 2022 onward.",
        f"Checked {summary['directed_pair_products']:,} directed pair and product combinations.",
        f"{summary['reported']:,} declarations include {summary['reported_zero']:,} reported zeros.",
        f"{summary['reporter_absent']:,} slots lack a reporter and {summary['partner_absent']:,} lack a partner.",
        f"EU data have {len(meta['missing']):,} reporter-product months without observations.",
        f"Kept {grouped} historical Netherlands Antilles declarations separate.",
        "The national revision comparison uses the pinned earlier release. Weekly changes use the previous successful audit.",
        f"National records added {revisions['panel'].get('added', 0):,}. "
        f"Financial records absent from the candidate {revisions['financials'].get('removed', 0):,}.",
        "Retain the prior financial snapshot until missing observations are reviewed.",
        f"Company coverage includes {len(issuer_rows)} tracked issuers. "
        f"{len(financial['absent'])} have no usable values and {no_quarters} lack quarterly revenue.",
        f"Quarterly revenue has {holes} internal gaps across separate source series. "
        "These are discontinuities, not counts of missing quarters. See weekly.json for interval checks.",
        f"Disclosure rows removed {disclosures_audit['counts'].get('removed', 0):,}, "
        f"revised {disclosures_audit['counts'].get('revised', 0):,}, "
        f"retained from earlier snapshots {disclosures_audit['retained']:,}.",
        f"Taiwan history losses requiring review {disclosures_audit['history_losses']:,}.",
        f"Phison monthly revenue in the candidate is {disclosures_audit['phison_status']} "
        f"({disclosures_audit['phison_latest'] or 'no period'}).",
        "The US comparison uses archived World controls. Japan lacks verified archived World totals. The separate e-Stat step covers later years.",
        "EU World totals are unverified. The CN8 checks compare detail with bilateral HS6 declarations.",
        "", "### Weekly review signals", *[f"- {k} {v:,}" for k, v in sorted(changes.items())],
        "", "### Zero on one side and positive trade on the other",
        "Only matching classifications are compared. Each count is a route, product and month.",
        "The route view keeps the export value, including explicit zeros. Positive imports shown here are not additive.",
        "", "| HS6 | Side reporting zero | Count | Opposite declaration (USD) |", "|---|---|---:|---:|",
        *[f"| {r['hs6']} | {r['zero_side']} | {r['observations']:,} | {r['positive_usd']:,.2f} |"
          for r in summary['zero_conflicts']],
        "", "### Largest comparable gaps",
        "Check valuation, timing and partner attribution before interpreting these differences.",
        "", "| Route | HS6 | Month | Absolute difference (USD) |", "|---|---|---|---:|",
        *[f"| {a} → {b} | {hs} | {m} | {v:,.0f} |" for a, b, hs, m, v in cases],
    ]
    (output / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf8")
    (output / "weekly.json").write_text(json.dumps(dict(changes=changes, revisions=revisions,
        historical_cn8=cn8, national_vintage=national.name, jp_memory_only_months=MONTHS,
        required_companies=required, company_coverage=financial,
        missing_eu_months=meta["missing"], grouped=grouped), indent=2))


if __name__ == "__main__":
    prior = Path("previous/review_signals.parquet")
    run(Path("data"), Path("baseline"), prior if prior.exists() else None)
