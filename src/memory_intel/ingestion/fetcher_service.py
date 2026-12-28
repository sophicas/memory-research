"""Shared paginated source-fetcher factory for CLI and API refresh entrypoints (A04 & A05)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import yaml

from memory_intel.ingestion.base import BaseSourceAdapter, FetchResult, enforce_source_access
from memory_intel.ingestion.errors import AdapterFetchError
from memory_intel.ingestion.raw_writer import RawArtifactRef, RawArtifactWriter
from memory_intel.ingestion.registry import AdapterRegistry, build_default_registry
from memory_intel.normalization.source_mappers import map_source_records


def fetch_all_pages(
    adapter: BaseSourceAdapter,
    vintage: str,
    *,
    raw_writer: RawArtifactWriter | None = None,
    artifact_prefix: str | None = None,
    max_pages: int = 100,
    **kwargs: Any,
) -> tuple[list[FetchResult], list[RawArtifactRef]]:
    """Fetch every page using response-level continuation tokens even when filtered rows are empty (A05).

    Detects repeated cursors, non-advancing Japanese ``startPosition`` values, and enforces
    a hard ``max_pages`` safety cap. Persists each raw page under a unique artifact ID.
    """
    if max_pages < 1:
        raise ValueError("max_pages must be >= 1")

    results: list[FetchResult] = []
    artifacts: list[RawArtifactRef] = []
    seen_cursors: set[str] = set()
    seen_positions: set[int] = set()
    call_kwargs = dict(kwargs)
    prefix = artifact_prefix or f"{adapter.config.source_id}_{vintage}"

    for page_idx in range(1, max_pages + 1):
        res = adapter.fetch(vintage, **call_kwargs)
        results.append(res)

        if raw_writer is not None:
            ref = raw_writer.write(
                source_id=res.source_id,
                vintage=res.vintage,
                artifact_id=f"{prefix}_p{page_idx:04d}",
                ext=adapter.default_ext,
                payload=res.body,
                url=res.url,
                params=res.params,
                http_status=res.http_status,
                content_type=res.content_type,
                retrieved_at=res.retrieved_at,
                is_synthetic=res.is_synthetic,
            )
            artifacts.append(ref)

        if not res.has_more:
            return results, artifacts

        # Cursor-based continuation (e.g., SingStat nextCursor)
        if res.next_cursor is not None:
            cursor = res.next_cursor.strip()
            if not cursor or cursor in seen_cursors:
                raise AdapterFetchError(
                    adapter.config.source_id,
                    f"Pagination aborted: repeated or empty cursor {cursor!r} on page {page_idx}.",
                )
            seen_cursors.add(cursor)
            call_kwargs["cursor"] = cursor
            continue

        # Position-based continuation (e.g., Japan e-Stat NEXT_KEY)
        if res.next_position is not None:
            current_pos = int(call_kwargs.get("start_position", 1))
            next_pos = int(res.next_position)
            if next_pos <= current_pos or next_pos in seen_positions:
                raise AdapterFetchError(
                    adapter.config.source_id,
                    f"Pagination aborted: non-advancing start_position ({current_pos} -> {next_pos}) on page {page_idx}.",
                )
            seen_positions.add(next_pos)
            call_kwargs["start_position"] = next_pos
            continue

        raise AdapterFetchError(
            adapter.config.source_id,
            f"Pagination incomplete: has_more=True without continuation token on page {page_idx}.",
        )

    raise AdapterFetchError(
        adapter.config.source_id,
        f"Pagination exceeded max_pages={max_pages}; refusing to return partial dataset as complete.",
    )


def build_source_fetcher(
    *,
    config_path: Path = Path("config/app.yaml"),
    sources_dir: Path = Path("config/sources"),
    raw_dir: Path = Path("data/raw"),
    vintage_id: str | None = None,
    transport_map: dict[str, httpx.BaseTransport] | None = None,
    fetch_params_by_source: dict[str, dict[str, Any]] | None = None,
    registry: AdapterRegistry | None = None,
    max_pages: int = 100,
) -> Callable[[str], dict[str, Any]]:
    """Create a single shared ``source_fetcher(source_id)`` callback for CLI and API refresh (A04)."""
    app_cfg: dict[str, Any] = {}
    if config_path.exists():
        loaded = yaml.safe_load(config_path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            app_cfg = loaded
    reg = registry or build_default_registry(sources_dir=sources_dir, app_yaml_path=config_path)
    writer = RawArtifactWriter(raw_dir)
    params_map = fetch_params_by_source or {}
    t_map = transport_map or {}

    def _fetch_one(source_id: str) -> dict[str, Any]:
        if not vintage_id or not vintage_id.strip():
            raise AdapterFetchError(
                source_id,
                "Explicit vintage_id is required for refresh (refusing to fabricate run date).",
            )
        cfg = reg.get_source_config(source_id)
        transport = t_map.get(source_id)
        # Single authoritative A02 check before instantiating/calling network.
        enforce_source_access(
            cfg,
            app_cfg,
            operation="automated_access",
            synthetic_mode=False,
            transport=transport,
        )
        adapter = reg.create_adapter(
            source_id,
            app_config=app_cfg,
            transport=transport,
            raw_writer=writer,
        )
        pages, _artifacts = fetch_all_pages(
            adapter,
            vintage_id.strip(),
            raw_writer=writer,
            max_pages=max_pages,
            **params_map.get(source_id, {}),
        )
        if cfg.module == "fx":
            return {
                "observations": [],
                "fx_rates": [record for page in pages for record in page.records],
                "vintage_id": vintage_id.strip(),
            }
        mapped = []
        for page, artifact in zip(pages, _artifacts, strict=True):
            records = map_source_records(
                source_id,
                page.records,
                vintage_id=vintage_id.strip(),
                retrieved_at=page.retrieved_at,
                source_url=page.url or None,
            )
            for record in records:
                mapped.append({**record, "raw_artifact_id": artifact.metadata.artifact_id})
        return {
            "observations": mapped,
            "fx_rates": [],
            "vintage_id": vintage_id.strip(),
        }

    return _fetch_one
