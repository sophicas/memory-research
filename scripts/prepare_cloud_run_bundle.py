"""Build a safe Cloud Run source bundle from code plus promoted local data.

The bundle is disposable and must never be committed. Only promoted snapshot,
history, context, policy, and disclosure data are copied. Raw artifacts,
backups, credentials, and local tooling are rejected or excluded.
"""
from __future__ import annotations

import argparse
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


def prepare_bundle(source: Path, output: Path, *, precompute=False) -> Path:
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
    import re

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
        if child.name in EXCLUDED_ROOTS or child.name.startswith(".env") or "handoff" in child.name.lower():
            continue
        target = output / child.name
        if child.is_dir():
            shutil.copytree(child, target, ignore=COPY_IGNORE)
        else:
            shutil.copy2(child, target)
    bundle_data = output / "data"
    bundle_data.mkdir()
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


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=Path.cwd())
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--prepare-history", action="store_true",
                        help="Precompute public trade history and route selection for cold starts")
    args = parser.parse_args()
    if args.prepare_history:
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    bundle = prepare_bundle(args.source, args.output, precompute=args.prepare_history)
    if args.prepare_history:
        from memory_intel.api.prepared_overview import prepare_overview
        prepare_overview(bundle, bundle / "data")
        verify_public_paths(bundle)
    print(bundle)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
