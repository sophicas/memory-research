"""Stage a private Japan expansion alongside a finished weekly candidate. No pointers."""
import json
import math
import shutil
import tempfile
from collections import Counter
from pathlib import Path

import pyarrow.parquet as pq
from scripts import japan_partner_extension as extension
from scripts.japan_expanded_review import review_expanded
from scripts.review_japan import change_digest
from scripts.stage_japan import MONTHS as EARLY_MONTHS
from scripts.stage_japan_partners import digest, extend, index, read_rates, unique_fields

from memory_intel.orchestration.jp_trade import release_status
from memory_intel.orchestration.national import PARTNER_VERSION, normalize, resolve_partner
from memory_intel.orchestration.national_audit import validate_world, world_totals

PANEL = ("month", "flow", "hs6", "partner")
DETAIL = ("month", "flow", "native_code", "partner")
FX = "fx_rates.parquet"


def _load(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique_fields)


def _hashes(folder):
    files = {}
    for path in folder.iterdir():
        if path.is_symlink() or not path.is_file():
            raise ValueError("Unexpected weekly file")
        files[path.name] = digest(path)
    return files


def _resolve(row):
    label, partner = extension.IDENTITIES[row["partner_native"]]
    if row["partner_name"] != label or resolve_partner(row) is not None:
        raise ValueError("Unexpected Japan partner identity")
    return partner


def _stats(panel, detail, excluded):
    return dict(panel=len(panel), detail=len(detail), excluded=len(excluded), reexports=0,
                imports=sum(r["flow"] == "import" for r in panel),
                world_checks=world_totals(panel, detail, excluded))


def _month(folder, month, stats, audit, rates, review):
    paths = [folder / f"{kind}_JP_{month}.parquet" for kind in ("panel", "detail")]
    panel, detail = (pq.read_table(p) for p in paths)
    old, children = panel.to_pylist(), detail.to_pylist()
    excluded = audit["excluded"]
    if (PARTNER_VERSION != 2 or stats["partner_version"] != 2
            or stats.get("publication") != release_status(month)
            or any(stats.get(k) != v for k, v in _stats(old, children, excluded).items())):
        raise ValueError("Stale Japan manifest")
    validate_world(stats, old)
    # Reproduce every original USD amount from the frozen month's rate.
    raw = [{k: v for k, v in r.items() if k not in ("label", "partner", "usd")} for r in children]
    original, prior, rex, lost = normalize(raw, rates)
    if rex or lost:
        raise ValueError("Invalid original Japan FX or identity")
    additions, remaining = [], []
    for row in excluded:
        if row["partner_native"] in extension.IDENTITIES:
            additions.append({k: v for k, v in row.items() if k != "reason"})
        else:
            remaining.append(row)
    parents, lines, rex, lost = normalize(additions, rates, resolver=_resolve)
    if (rex or lost or len(lines) != len(additions)
            or any(not math.isfinite(r["usd"]) for rows in (original, prior, parents, lines) for r in rows)):
        raise ValueError("Invalid Japan expansion FX")
    counts = Counter((r["month"], r["flow"], r["native_code"][:6], r["partner"]) for r in lines)
    expected = index([r for r in review["groups"] if r["month"] == month], PANEL)
    if {k: (r["native_value"], counts[k]) for k, r in index(parents, PANEL).items()} != {
        k: (r["yen"], r["rows"]) for k, r in expected.items()
    }:
        raise ValueError("Expansion differs from reviewed groups")
    panel = extend(panel, original + parents, parents, PANEL)
    detail = extend(detail, prior + lines, lines, DETAIL)
    if lines:
        for path, table in zip(paths, (panel, detail), strict=True):
            pq.write_table(table, path, compression="zstd")
            if not pq.read_table(path).equals(table, check_metadata=True):
                raise ValueError("Japan expansion round trip failed")
    rows = panel.to_pylist()
    updated = dict(stats, **_stats(rows, detail.to_pylist(), remaining), private_expansion=True)
    validate_world(updated, rows)
    bilateral, residual = Counter(), Counter()
    for row in rows:
        bilateral[row["flow"], row["hs6"]] += int(row["native_value"])
    for row in remaining:
        residual[row["flow"], row["native_code"][:6]] += int(row["amount"])
    for check in review["controls"]:
        if check["month"] == month:
            key = check["flow"], check["hs6"]
            if (bilateral[key] != check["expanded"] or residual[key] != check["residual"]
                    or bilateral[key] + residual[key] != check["world"]):
                raise ValueError("Japan expansion residual mismatch")
    appended = detail.slice(len(children)).to_pylist()
    declarations = [dict(month=month, flow=r["flow"], product=r["native_code"][:6],
                         code=r["partner_native"], partner=r["partner"],
                         native_code=r["native_code"], yen=int(r["amount"])) for r in appended]
    return updated, remaining, declarations


def stage(root, target):
    """Return a JSON-ready summary. Keep both directories in private storage."""
    root, target = Path(root).resolve(strict=True), Path(target)
    if target.is_symlink() or target.exists() or target.resolve().is_relative_to(root):
        raise ValueError("Expected new separate private destination")
    review = review_expanded(root)
    saved = root / "expanded-review.json"
    if saved.is_symlink() or (saved.exists() and _load(saved) != review):
        raise ValueError("Stale expanded review")
    verification = root / "verification.json"
    report = _load(verification)
    source = root / "national" / review["candidate"]
    if (source.resolve() != source or verification.is_symlink()
            or digest(verification) != review["verification_sha256"]
            or _hashes(source) != report["files"]):
        raise ValueError("Changed weekly inputs")
    manifest = _load(source / "manifest.json")
    months = {m: a for year in report["years"].values() for m, a in year["months"].items()}
    expected = {FX, "manifest.json"}
    for key in manifest:
        reporter, date = key.split("_")
        if reporter not in ("US", "JP") or len(date) != 6 or not date.isdigit():
            raise ValueError("Invalid weekly manifest key")
        expected.update(f"{kind}_{reporter}_{date[:4]}-{date[4:]}.parquet" for kind in ("panel", "detail"))
    # The weekly vintage includes the pinned 2007–2016 memory-only history.
    # Only the later, seven-product months are eligible for expansion.
    early = set(EARLY_MONTHS)
    if (early.intersection(months) or expected != report["files"].keys()
            or {k for k in manifest if k.startswith("JP_")}
            != {"JP_" + m.replace("-", "") for m in early.union(months)}):
        raise ValueError("Unexpected weekly inventory")
    writable = {f"{kind}_JP_{r['month']}.parquet" for r in review["groups"] for kind in ("panel", "detail")}
    writable.add("manifest.json")

    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        output = Path(temp) / "private"
        folder = output / "national" / source.name
        shutil.copytree(source, folder)
        if _hashes(folder) != report["files"]:
            raise ValueError("Weekly copy differs")
        rates = read_rates(folder / FX)
        remaining, declarations = [], []
        for month, audit in sorted(months.items()):
            key = "JP_" + month.replace("-", "")
            manifest[key], excluded, added = _month(folder, month, manifest[key], audit, rates, review)
            remaining.extend(excluded)
            declarations.extend(added)
        residual_digest = change_digest([
            (r["month"], r["flow"], r["native_code"], r["partner_native"], int(r["amount"]))
            for r in remaining])
        if (len(remaining) != review["remaining"] or residual_digest != review["remaining_yen_digest"]
                or change_digest([sorted(r.items()) for r in declarations]) != extension.CSV_NEXT):
            raise ValueError("Staged declarations or remaining exclusions differ from review")
        path = folder / "manifest.json"
        path.write_text(json.dumps(manifest, sort_keys=True, allow_nan=False))
        hashes = _hashes(folder)
        if (_load(path) != manifest or hashes.keys() != expected
                or any(hashes[k] != v for k, v in report["files"].items()
                       if k not in writable)
                or _hashes(source) != report["files"] or digest(verification) != review["verification_sha256"]):
            raise ValueError("Unexpected weekly or staged file changes")
        evidence = dict(review, files=hashes, excluded=remaining, private_only=True,
                        additional_digest=extension.ADDITIONAL_DIGEST, first_digest=extension.CSV_FIRST)
        (output / "expanded-verification.json").write_text(json.dumps(evidence, sort_keys=True, allow_nan=False))
        if target.exists() or target.is_symlink():
            raise FileExistsError(target)
        output.rename(target)
    return dict(output=str(target.resolve()), panel_added=len(review["groups"]), detail_added=review["rows"],
                positive=review["positive"], zero=review["zero"], excluded=len(remaining),
                controls=len(review["controls"]), exact=sum(c["exact"] for c in review["controls"]))


if __name__ == "__main__":
    import sys

    weekly, destination = sys.argv[1:]
    print(json.dumps(stage(weekly, destination), sort_keys=True))
