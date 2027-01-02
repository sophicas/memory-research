"""Optional cold-start cache for the public, unfiltered route overview only."""
import gzip
import hashlib
import json
import tempfile
import zlib
from pathlib import Path

from memory_intel.orchestration.history_panel import _digest
from memory_intel.snapshots.builder import MANIFEST_FILENAME

REQUIRED_OVERVIEW_KEYS = ("kpis", "snapshot_meta")


def _safe_child(parent: Path, name: str, label: str) -> Path:
    if not name or name in (".", "..") or Path(name).name != name or "\\" in name or "/" in name:
        raise ValueError(f"Invalid {label}")
    child = parent / name
    if child.resolve().parent != parent.resolve():
        raise ValueError(f"Invalid {label}")
    return child


def _signature(root: Path, data: Path, *, strict: bool = False) -> str:
    # Bind the cached result to the actual shards, geography, snapshot manifest and implementation.
    entries: list[tuple[str, Path]] = [
        *(("root", p) for p in sorted((root / "src/memory_intel").rglob("*.py"))),
        *(("root", p) for p in sorted((root / "config").rglob("*.yaml"))),
        ("root", root / "config/geography/globe.json"),
        ("root", root / "assets/geo/ne_50m_admin_0_countries.geojson"),
    ]
    snap_pointer = data / "snapshots/last_good.pointer"
    entries.append(("data", snap_pointer))
    if snap_pointer.is_file():
        snap_id = snap_pointer.read_text(encoding="utf-8").strip()
        if strict and not snap_id:
            raise ValueError("Invalid snapshot pointer")
        if snap_id:
            snap_dir = _safe_child(snap_pointer.parent, snap_id, "snapshot pointer")
            snap_manifest = snap_dir / MANIFEST_FILENAME
            if strict and not snap_manifest.is_file():
                raise ValueError(f"Missing active snapshot manifest: {snap_id}")
            entries.append(("data", snap_manifest))
    for name in ("history", "national", "cn8"):
        pointer = data / name / "active.txt"
        entries.append(("data", pointer))
        if pointer.is_file():
            vintage = pointer.read_text(encoding="ascii").strip()
            folder = _safe_child(pointer.parent, vintage, f"{name} vintage")
            if strict and not folder.is_dir():
                raise ValueError(f"Missing active {name} vintage directory: {vintage}")
            shards = sorted(folder.glob("panel_*.parquet"))
            if strict and not shards:
                raise ValueError(f"Empty active {name} vintage directory: {vintage}")
            entries.extend(("data", p) for p in shards)
            entries.append(("data", folder / "manifest.json"))
    inputs = [
        (scope, p.relative_to(root if scope == "root" else data).as_posix(),
         _digest(p) if p.is_file() else None)
        for scope, p in entries
    ]
    return hashlib.sha256(json.dumps(inputs).encode()).hexdigest()


def _validate_gzip_payload(body: bytes) -> None:
    try:
        raw = gzip.decompress(body)
        payload = json.loads(raw)
    except (EOFError, OSError, ValueError, TypeError, zlib.error) as exc:
        raise ValueError("Corrupt overview cache payload") from exc
    if not isinstance(payload, dict) or not all(isinstance(payload.get(k), dict) for k in REQUIRED_OVERVIEW_KEYS):
        raise ValueError("Overview cache payload missing required sections")


def verify_overview(root: Path, data: Path) -> dict[str, str]:
    """Validate that the final staged overview cache exists, is intact, and matches current inputs."""
    folder = data / "history/prepared"
    if not (folder / "manifest.json").is_file():
        raise ValueError("Missing prepared history manifest")
    meta_path = folder / "overview.json"
    body_path = folder / "overview.json.gz"
    if not meta_path.is_file():
        raise ValueError("Missing overview cache metadata")
    if not body_path.is_file():
        raise ValueError("Missing overview cache payload")
    try:
        meta = json.loads(meta_path.read_bytes())
    except (OSError, ValueError, TypeError) as exc:
        raise ValueError("Corrupt overview cache metadata") from exc
    if (not isinstance(meta, dict)
            or not isinstance(meta.get("inputs"), str)
            or not isinstance(meta.get("sha256"), str)):
        raise ValueError("Invalid overview cache metadata schema")
    body = body_path.read_bytes()
    if hashlib.sha256(body).hexdigest() != meta["sha256"]:
        raise ValueError("Overview cache payload digest mismatch")
    expected = _signature(root, data, strict=True)
    if meta["inputs"] != expected:
        raise ValueError("Overview cache inputs mismatch")
    _validate_gzip_payload(body)
    return {"inputs": meta["inputs"], "sha256": meta["sha256"]}


def read_overview(root: Path, data: Path) -> bytes | None:
    folder = data / "history/prepared"
    try:
        meta = json.loads((folder / "overview.json").read_bytes())
        if (not isinstance(meta, dict)
                or not isinstance(meta.get("inputs"), str)
                or not isinstance(meta.get("sha256"), str)):
            return None
        body = (folder / "overview.json.gz").read_bytes()
        if (hashlib.sha256(body).hexdigest() == meta["sha256"]
                and meta["inputs"] == _signature(root, data, strict=True)):
            _validate_gzip_payload(body)
            return body
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def _atomic_write(target: Path, content: bytes) -> None:
    fd, tmp_name = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with open(fd, "wb") as stream:
            stream.write(content)
        tmp_path.replace(target)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def prepare_overview(root: Path, data: Path) -> dict[str, str]:
    """Called after preparing public Parquet, never on a research preview."""
    from fastapi import Request

    from memory_intel.api.app import create_app

    folder = data / "history/prepared"
    if not (folder / "manifest.json").is_file():
        raise ValueError("Prepare the public history first")
    expected_inputs = _signature(root, data, strict=True)
    # Remove any prior metadata so regeneration always recomputes and cannot reuse a stale/tampered cache.
    (folder / "overview.json").unlink(missing_ok=True)
    app = create_app(repo_root=root, data_dir=data)
    overview = next(route.endpoint for route in app.routes if route.path == "/api/overview/history")
    request = Request({"type": "http", "headers": [(b"accept-encoding", b"gzip")]})
    response = overview(request, compact=True, leaders_only=True, counting="routes",
                        hs6="", corridor="", date_from="", date_to="")
    if response.status_code != 200 or response.headers.get("content-encoding") != "gzip":
        raise ValueError("Overview cache generation returned unexpected response")
    body = response.body
    _validate_gzip_payload(body)
    if _signature(root, data, strict=True) != expected_inputs:
        raise ValueError("Overview cache inputs changed during generation")
    meta = dict(inputs=expected_inputs, sha256=hashlib.sha256(body).hexdigest())
    _atomic_write(folder / "overview.json.gz", body)
    _atomic_write(folder / "overview.json", json.dumps(meta).encode("utf8"))
    return verify_overview(root, data)
