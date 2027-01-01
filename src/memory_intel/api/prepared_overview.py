"""Optional cold-start cache for the public, unfiltered route overview only."""
import hashlib
import json
from pathlib import Path

from memory_intel.orchestration.history_panel import _digest


def _signature(root: Path, data: Path) -> str:
    # Bind the cached result to the actual shards, geography and implementation.
    paths = [*sorted((root / "src/memory_intel").rglob("*.py")),
             *sorted((root / "config").rglob("*.yaml")),
             root / "config/geography/globe.json",
             root / "assets/geo/ne_50m_admin_0_countries.geojson",
             data / "snapshots/last_good.pointer"]
    for name in ("history", "national", "cn8"):
        pointer = data / name / "active.txt"
        paths.append(pointer)
        if pointer.is_file():
            folder = pointer.parent / pointer.read_text(encoding="ascii").strip()
            if folder.resolve().parent != pointer.parent.resolve():
                raise ValueError("Invalid vintage")
            paths.extend(sorted(folder.glob("panel_*.parquet")))
            paths.append(folder / "manifest.json")
    inputs = [(p.name, _digest(p) if p.is_file() else None) for p in paths]
    return hashlib.sha256(json.dumps(inputs).encode()).hexdigest()


def read_overview(root: Path, data: Path) -> bytes | None:
    folder = data / "history/prepared"
    try:
        meta = json.loads((folder / "overview.json").read_bytes())
        body = (folder / "overview.json.gz").read_bytes()
        if (hashlib.sha256(body).hexdigest() == meta["sha256"]
                and meta["inputs"] == _signature(root, data)):
            return body
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def prepare_overview(root: Path, data: Path) -> None:
    """Called after preparing public Parquet, never on a research preview."""
    from fastapi import Request
    from memory_intel.api.app import create_app

    folder = data / "history/prepared"
    if not (folder / "manifest.json").is_file():
        raise ValueError("Prepare the public history first")
    (folder / "overview.json").unlink(missing_ok=True)
    app = create_app(repo_root=root, data_dir=data)
    overview = next(route.endpoint for route in app.routes if route.path == "/api/overview/history")
    request = Request({"type": "http", "headers": [(b"accept-encoding", b"gzip")]})
    response = overview(request, compact=True, leaders_only=True, counting="routes",
                        hs6="", corridor="", date_from="", date_to="")
    body = response.body
    (folder / "overview.json.gz").write_bytes(body)
    meta = dict(inputs=_signature(root, data), sha256=hashlib.sha256(body).hexdigest())
    (folder / "overview.json").write_text(json.dumps(meta), encoding="utf8")
