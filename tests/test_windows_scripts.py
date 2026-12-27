"""Tests for Windows user-scoped packaging and launcher scripts (scripts/windows/)."""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
WIN_DIR = REPO_ROOT / "scripts" / "windows"
SETUP_PS1 = WIN_DIR / "setup.ps1"
START_PS1 = WIN_DIR / "start.ps1"
RUN_BAT = WIN_DIR / "run.bat"


def test_windows_scripts_exist_and_non_empty() -> None:
    for path in (SETUP_PS1, START_PS1, RUN_BAT):
        assert path.is_file(), f"Missing Windows script: {path}"
        assert path.read_text(encoding="utf-8").strip(), f"Empty Windows script: {path}"


def test_start_ps1_binds_strictly_to_localhost() -> None:
    content = START_PS1.read_text(encoding="utf-8")
    assert "uvicorn memory_intel.api.app:app" in content
    assert "--app-dir src" in content
    assert "--host 127.0.0.1" in content
    assert "--port 8000" in content
    assert "Start-Process" in content
    assert "http://${BindHost}:${BindPort}" in content or "http://127.0.0.1:8000" in content
    assert "Activate.ps1" in content


def test_setup_ps1_is_zero_admin_py312_and_preserves_env() -> None:
    content = SETUP_PS1.read_text(encoding="utf-8")
    assert "py -3.12" in content
    assert "requirements.txt" in content
    assert "frontend\\dist\\index.html" in content
    assert "build-demo-snapshot" in content
    assert 'data\\snapshots\\last_good.pointer' in content
    assert 'data\\snapshots\\current.pointer' not in content
    # Must guard .env creation so existing .env is never overwritten
    assert re.search(r"if\s*\(\s*-not\s*\(\s*Test-Path[^\n]*\$EnvTarget", content)
    assert "-Force:$false" in content


def test_run_bat_invokes_start_ps1_without_admin() -> None:
    content = RUN_BAT.read_text(encoding="utf-8")
    assert "powershell" in content.lower()
    assert "-ExecutionPolicy Bypass" in content
    assert '"%~dp0start.ps1"' in content


def test_windows_scripts_have_no_node_no_public_bind_no_secrets_no_elevation() -> None:
    forbidden_patterns = [
        (r"\b0\.0\.0\.0\b", "non-localhost bind 0.0.0.0"),
        (r"--host\s+::", "wildcard IPv6 bind"),
        (r"(?im)^\s*(?:&\s*)?(?:node|npm|npx|pnpm)(?:\.exe|\.cmd)?\s+", "Node/npm invocation at runtime"),
        (r"(?i)-Verb\s+RunAs", "administrator elevation prompt"),
        (r"(?i)(?:sk-[a-z0-9]{16,}|ghp_[a-z0-9]{20,}|bearer\s+[a-z0-9._-]{20,})", "hardcoded secret"),
    ]
    for path in (SETUP_PS1, START_PS1, RUN_BAT):
        text = path.read_text(encoding="utf-8")
        for pattern, label in forbidden_patterns:
            assert not re.search(pattern, text), f"Forbidden {label} found in {path.name}"
