"""Regression tests for A06 (frontend bundle readiness check)."""

from __future__ import annotations

from pathlib import Path

from memory_intel.core.readiness import check_frontend_bundle


def test_a06_detects_missing_and_empty_js_and_missing_css(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    assets = dist / "assets"
    assets.mkdir(parents=True)
    (dist / "index.html").write_text(
        '<!doctype html><html><head>'
        '<link rel="stylesheet" href="/assets/app.css">'
        '<script type="module" src="/assets/app.js"></script>'
        "</head><body></body></html>",
        encoding="utf-8",
    )

    # Missing both CSS and JS
    res = check_frontend_bundle(dist)
    assert res["ready"] is False
    assert any("app.js" in str(m) for m in res["missing_or_empty"])
    assert any("app.css" in str(m) for m in res["missing_or_empty"])

    # Empty JS, missing CSS
    (assets / "app.js").write_text("", encoding="utf-8")
    res2 = check_frontend_bundle(dist)
    assert res2["ready"] is False

    # Valid JS, missing CSS
    (assets / "app.js").write_text("console.log('ok');", encoding="utf-8")
    res3 = check_frontend_bundle(dist)
    assert res3["ready"] is False
    assert any("app.css" in str(m) for m in res3["missing_or_empty"])

    # Intact bundle
    (assets / "app.css").write_text("body { margin: 0; }", encoding="utf-8")
    res4 = check_frontend_bundle(dist)
    assert res4["ready"] is True
    assert res4["missing_or_empty"] == []
