"""Build a safe Cloud Run source bundle from code plus promoted local data.

The bundle is disposable and must never be committed. Only promoted snapshot,
history, context, policy, and disclosure data are copied. Raw artifacts,
backups, credentials, and local tooling are rejected or excluded.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import os
import shutil
import stat
from pathlib import Path

EXCLUDED_ROOTS = {".git", ".venv", "venv", "node_modules", ".pytest_cache", ".agents", ".codex", "data", "backups"}
ALLOWED_DATA = {"snapshots", "history", "context", "policy", "disclosures"}
PROCFILE = "web: python3 -m uvicorn memory_intel.api.app:app --app-dir src --host 0.0.0.0 --port 8080\n"
COPY_IGNORE = shutil.ignore_patterns("node_modules", "__pycache__", ".pytest_cache", ".ruff_cache")
GCLOUDIGNORE = """.git/
.env*
.venv/
venv/
node_modules/
/backups/
/raw/
/data/raw/
/data/backups/
/data/asia/
__pycache__/
.ruff_cache/
.pytest_cache/
*.pyc
"""


def _normalize_permissions(root: Path) -> None:
    """Ensure copied data directories are 0755 and files are 0644 for non-root Cloud Run users."""
    dir_mode = stat.S_IRWXU | stat.S_IRGRP | stat.S_IXGRP | stat.S_IROTH | stat.S_IXOTH  # 0755
    file_mode = stat.S_IRUSR | stat.S_IWUSR | stat.S_IRGRP | stat.S_IROTH  # 0644
    os.chmod(root, dir_mode)
    for current, dirs, files in os.walk(root):
        base = Path(current)
        for dirname in dirs:
            os.chmod(base / dirname, dir_mode)
        for filename in files:
            os.chmod(base / filename, file_mode)


# Validated financial-fx artifact from run 53169513428, quoted through 2026-12-24.
FX_SHA256 = "9e28ec19aee083694fed037edc568e1e106da6fee23adb88c35d9e703ea12fac"


def financial_reference(data: Path, reference: Path | None) -> bytes | None:
    """Check the same merged facts used by /api/context before publishing."""
    pointer = data / "context/active.txt"
    if not pointer.is_file() and not (data / "disclosures/active.json").is_file():
        return None
    from memory_intel.financial_fx import apply_financial_fx
    from memory_intel.orchestration.disclosures import load_disclosures, merge_financials

    context = {}
    if pointer.is_file():
        version = pointer.read_text(encoding="ascii").strip()
        if not re.fullmatch(r"v[0-9]{8}_[0-9]{6}", version):
            raise ValueError("Invalid active financial context")
        context = json.loads((pointer.parent / (version + ".json")).read_text(encoding="utf8"))
    records = load_disclosures(data)["records"]
    manifest = data / "disclosures/active.json"
    if manifest.is_file():
        original = json.loads(manifest.read_text(encoding="utf8"))
        if not isinstance(original.get("records"), list) or len(original["records"]) != len(records):
            raise ValueError("Disclosure records were lost before USD verification")
    facts = merge_financials(context.get("financials", []), records)
    monetary = [r for r in facts if r.get("value") is not None and r.get("unit") not in ("USD", "%", "days")]
    if not monetary:
        return None
    rates = context.get("financial_fx")
    raw = None
    if not rates:
        path = reference or data / "financial_fx.json"
        if path.is_file():
            raw = path.read_bytes()
            if hashlib.sha256(raw).hexdigest() != FX_SHA256:
                raise ValueError("Unapproved financial FX reference")
            rates = json.loads(raw)
    # A previously computed amount is not evidence of a reproducible conversion.
    for row in monetary:
        row.pop("usd", None)
        row.pop("fx", None)
    apply_financial_fx(dict(financials=monetary, financial_fx=rates or {}))
    missing = [r for r in monetary if not math.isfinite(r.get("usd", math.nan))]
    if missing:
        raise ValueError(f"Missing USD conversions for {len(missing)} financial observations. "
                         "Check the active period coverage or supply --financial-fx for legacy context.")
    return raw


def prepare_bundle(source: Path, output: Path, *, precompute=False, financial_fx=None) -> Path:
    source = source.resolve()
    output = output.resolve()
    if output == source or source in output.parents:
        raise ValueError("Output bundle must be outside the source tree")
    if output.exists():
        raise FileExistsError(output)
    data = source / "data"
    required = [data / "snapshots" / "last_good.pointer", data / "history" / "active.txt"]
    missing = [str(path) for path in required if not path.is_file()]
    if missing:
        raise ValueError("Missing required promoted data: " + ", ".join(missing))
    reference = financial_reference(data, financial_fx)

    # Only include promoted CN8 files. Never package a local subscription panel.
    if any((data / "history").rglob("panel_comtrade*.parquet")):
        raise ValueError("Local Comtrade panels cannot enter a public bundle")
    pointer = data / "cn8" / "active.txt"
    cn8_files = []
    if pointer.is_file():
        version = pointer.read_text(encoding="ascii").strip()
        if not re.fullmatch(r"v[0-9]{8}_[0-9]{6}_cn", version):
            raise ValueError("Invalid CN8 vintage")
        src = pointer.parent / version
        cn8_files = list(src.glob("panel_????-??.parquet"))
        if not (src / "manifest.json").is_file() or not cn8_files:
            raise ValueError("Incomplete CN8 vintage")
    public_panels = [path for name in ALLOWED_DATA for path in (data / name).rglob("*.parquet")]
    public_panels.extend(cn8_files)
    national_files = []
    national = data / "national" / "active.txt"
    if national.is_file():
        nv = national.read_text(encoding="ascii").strip()
        if not re.fullmatch(r"v[0-9]{8}_[0-9]{6}", nv):
            raise ValueError("Invalid national vintage")
        nsrc = national.parent / nv
        national_files = [p for p in nsrc.glob("*.parquet")
                          if re.fullmatch(r"(panel|detail)_(US|JP|SG|HK)_[0-9]{4}-[0-9]{2}\.parquet", p.name)]
        if not national_files or not (nsrc / "manifest.json").is_file():
            raise ValueError("Incomplete national vintage")
        public_panels.extend(national_files)
    # Filenames alone cannot establish whether mixed history contains local data.
    if public_panels:
        import pyarrow.parquet as pq
        for path in public_panels:
            if "comtrade" in path.name.lower():
                raise ValueError("Local Comtrade files cannot enter a public bundle")
            if "source_id" in pq.read_schema(path).names:
                for batch in pq.ParquetFile(path).iter_batches(columns=["source_id"]):
                    if "trade_un_comtrade" in batch.column(0).unique().to_pylist():
                        raise ValueError("Comtrade rows cannot enter a public bundle")
    output.mkdir(parents=True)
    for child in source.iterdir():
        if child.name == "financial_fx.json" or child.name in EXCLUDED_ROOTS or child.name.startswith(".env") or "handoff" in child.name.lower():
            continue
        target = output / child.name
        if child.is_dir():
            shutil.copytree(child, target, ignore=COPY_IGNORE)
        else:
            shutil.copy2(child, target)
    bundle_data = output / "data"
    bundle_data.mkdir()
    if reference is not None:
        (bundle_data / "financial_fx.json").write_bytes(reference)
    for name in sorted(ALLOWED_DATA):
        src = data / name
        if src.is_dir():
            # Rebuild only from this bundle's validated source files.
            ignore = shutil.ignore_patterns("prepared") if name == "history" else None
            shutil.copytree(src, bundle_data / name, ignore=ignore)
    if pointer.is_file():
        dest = bundle_data / "cn8" / version
        dest.mkdir(parents=True)
        shutil.copy2(pointer, dest.parent)
        src = pointer.parent / version
        for path in [src / "manifest.json", *cn8_files]:
            shutil.copy2(path, dest)
    if national_files:
        dest = bundle_data / "national" / nv
        dest.mkdir(parents=True)
        shutil.copy2(national, dest.parent)
        for path in [nsrc / "manifest.json", *national_files]:
            shutil.copy2(path, dest)
    if precompute:
        from memory_intel.orchestration.history_panel import prepare_history
        prepare_history(bundle_data)
    _normalize_permissions(bundle_data)
    (output / "Procfile").write_text(PROCFILE, encoding="utf-8")
    (output / ".gcloudignore").write_text(GCLOUDIGNORE, encoding="utf-8")
    verify_public_paths(output)
    return output


def verify_public_paths(output: Path) -> None:
    """Check the prepared tree, including any subsequently staged extensions."""
    for path in output.rglob("*"):
        parts = path.relative_to(output).parts
        if (path.name.startswith(".env") or path.name == ".git" or path.name.endswith(".gpg")
                or parts[0] == "backups"
                or (parts[0] == "data" and {"raw", "backups", "asia"}.intersection(parts))):
            raise RuntimeError(f"Forbidden files in bundle: {path}")


def verify_prepared_history(bundle: Path, data: Path) -> dict:
    """Verify the materialized history Parquet cache matches current active shards and builder."""
    from memory_intel.orchestration.history_panel import _digest, _inputs

    prepared = data / "history/prepared"
    manifest_path = prepared / "manifest.json"
    resolved_path = prepared / "resolved.parquet"
    if not manifest_path.is_file() or not resolved_path.is_file():
        raise ValueError("Missing prepared history artifacts")
    meta = json.loads(manifest_path.read_text(encoding="utf8"))
    if not isinstance(meta, dict):
        raise ValueError("Invalid prepared history manifest")
    builder_path = bundle / "src/memory_intel/orchestration/history_panel.py"
    if not builder_path.is_file():
        raise ValueError("Missing history_panel builder in bundle")
    if meta.get("builder") != _digest(builder_path):
        raise ValueError("Prepared history builder digest mismatch")
    files = []
    for name in ("history", "national"):
        pointer = data / name / "active.txt"
        if pointer.is_file():
            vintage = pointer.read_text(encoding="ascii").strip()
            folder = pointer.parent / vintage
            if not vintage or folder.resolve().parent != pointer.parent.resolve() or not folder.is_dir():
                raise ValueError(f"Invalid active {name} vintage")
            shards = sorted(map(str, folder.glob("panel_*.parquet")))
            if not shards:
                raise ValueError(f"Empty active {name} vintage directory: {vintage}")
            files.extend(shards)
    if meta.get("inputs") != _inputs(files):
        raise ValueError("Prepared history inputs mismatch")
    if meta.get("sha256") != _digest(resolved_path):
        raise ValueError("Prepared history parquet digest mismatch")
    return meta


def refresh_bundle_overview(bundle: Path) -> dict[str, str]:
    """Rebuild, normalize permissions for, and verify the bundle's overview cache."""
    from memory_intel.api.prepared_overview import prepare_overview

    data = bundle / "data"
    meta = prepare_overview(bundle, data)
    _normalize_permissions(data)
    return meta


def verify_staged_bundle(output: Path, *, require_overview: bool = False) -> dict[str, str] | None:
    """Run path hygiene plus prepared history and overview cache validity checks."""
    verify_public_paths(output)
    data = output / "data"
    prepared = data / "history/prepared"
    has_overview = (prepared / "overview.json").exists() or (prepared / "overview.json.gz").exists()
    if require_overview or has_overview:
        from memory_intel.api.prepared_overview import verify_overview

        verify_prepared_history(output, data)
        return verify_overview(output, data)
    return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=Path.cwd())
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--prepare-history", action="store_true",
                        help="Precompute public trade history and route selection for cold starts")
    parser.add_argument("--financial-fx", type=Path, default=os.getenv("MEMORY_FINANCIAL_FX"),
                        help="Pinned financial_fx.json for snapshots without embedded rates")
    args = parser.parse_args()
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    bundle = prepare_bundle(args.source, args.output, precompute=args.prepare_history,
                            financial_fx=args.financial_fx)
    if args.prepare_history:
        refresh_bundle_overview(bundle)
        verify_staged_bundle(bundle, require_overview=True)
    print(bundle)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
