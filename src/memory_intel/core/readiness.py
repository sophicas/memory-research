"""Shared frontend distribution readiness check for setup, startup, CLI, and /api/health (A06)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

_ASSET_REF_RE = re.compile(
    r"""<(?:script[^>]+src|link[^>]+rel=["']stylesheet["'][^>]+href)=["']([^"']+)["']""",
    re.IGNORECASE,
)


def check_frontend_bundle(dist_dir: Path) -> dict[str, Any]:
    """Verify ``index.html`` and every local JS/CSS asset it references exist and are non-empty."""
    index_path = dist_dir / "index.html"
    if not index_path.exists():
        return {
            "ready": False,
            "reason": f"Missing entrypoint: {index_path}",
            "missing_or_empty": [str(index_path)],
            "checked_assets": [],
        }
    if index_path.stat().st_size == 0:
        return {
            "ready": False,
            "reason": f"Empty entrypoint: {index_path}",
            "missing_or_empty": [str(index_path)],
            "checked_assets": [],
        }

    html = index_path.read_text(encoding="utf-8", errors="replace")
    refs = _ASSET_REF_RE.findall(html)
    checked: list[str] = []
    bad: list[str] = []
    root_resolved = dist_dir.resolve()

    for raw_ref in refs:
        ref = raw_ref.strip()
        if not ref or ref.startswith(("http://", "https://", "data:", "//")):
            continue
        clean = ref.split("?", 1)[0].split("#", 1)[0].lstrip("/")
        candidate = (root_resolved / clean).resolve()
        try:
            candidate.relative_to(root_resolved)
        except ValueError:
            bad.append(f"{ref} (escapes dist root)")
            continue
        checked.append(clean)
        if not candidate.exists() or not candidate.is_file():
            bad.append(f"{clean} (missing)")
        elif candidate.stat().st_size == 0:
            bad.append(f"{clean} (empty)")

    if not checked:
        return {
            "ready": False,
            "reason": "index.html does not reference any local JS/CSS bundle assets.",
            "missing_or_empty": ["index.html (no local asset refs)"],
            "checked_assets": [],
        }
    if bad:
        return {
            "ready": False,
            "reason": "Referenced frontend assets missing or empty: " + ", ".join(bad),
            "missing_or_empty": bad,
            "checked_assets": checked,
        }
    return {
        "ready": True,
        "reason": "ok",
        "missing_or_empty": [],
        "checked_assets": checked,
    }
