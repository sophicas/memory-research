"""Security, secrets, gitignore, and repository-boundary tests."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

# Build patterns carefully so this test module never matches its own literals.
SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("github_classic_token", re.compile(r"\bgh" + r"p_[A-Za-z0-9]{20,}\b")),
    ("github_oauth_token", re.compile(r"\bgh" + r"o_[A-Za-z0-9]{20,}\b")),
    ("github_fine_grained_token", re.compile(r"\bgithub_" + r"pat_[A-Za-z0-9_]{22,}\b")),
    ("openai_api_key", re.compile(r"\bsk" + r"-(?:proj-)?[A-Za-z0-9_-]{20,}\b")),
    ("aws_access_key", re.compile(r"\bAK" + r"IA[0-9A-Z]{16}\b")),
    ("aws_temp_access_key", re.compile(r"\bAS" + r"IA[0-9A-Z]{16}\b")),
    ("google_api_key", re.compile(r"\bAI" + r"za[0-9A-Za-z_-]{35}\b")),
    (
        "private_key_header",
        re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE" + r" KEY-----"),
    ),
    (
        "bearer_token_literal",
        re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-+/=]{24,}"),
    ),
)

FORBIDDEN_FILENAMES: tuple[str, ...] = (
    "memory-industry-intelligence-instruction.md",
    "SKILL.md",
)

NON_SECRET_ENV_KEYS: frozenset[str] = frozenset({"APP_HOST", "APP_PORT"})


def scan_text_for_secrets(text: str) -> list[str]:
    """Return names of any secret patterns detected in ``text``."""
    hits: list[str] = []
    for name, pattern in SECRET_PATTERNS:
        if pattern.search(text):
            hits.append(name)
    return hits


def parse_env_example_violations(content: str) -> list[str]:
    """Return lines in an ``.env.example`` template that assign non-empty secrets."""
    violations: list[str] = []
    for line_no, raw_line in enumerate(content.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            violations.append(f"line {line_no}: malformed entry {raw_line!r}")
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if key not in NON_SECRET_ENV_KEYS and value != "":
            violations.append(f"line {line_no}: non-empty value for secret key {key}")
    return violations


def _git_tracked_files() -> list[Path]:
    result = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=REPO_ROOT,
        capture_output=True,
        check=True,
    )
    rel_paths = [p.decode("utf-8") for p in result.stdout.split(b"\0") if p]
    return [REPO_ROOT / p for p in rel_paths]


def _git_check_ignore(rel_path: str) -> bool:
    result = subprocess.run(
        ["git", "check-ignore", "-q", "--no-index", rel_path],
        cwd=REPO_ROOT,
        capture_output=True,
    )
    return result.returncode == 0


def test_no_secrets_in_tracked_files() -> None:
    """No git-tracked file may contain tokens, API keys, or private keys."""
    findings: list[str] = []
    for path in _git_tracked_files():
        if not path.is_file():
            continue
        try:
            content = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        hits = scan_text_for_secrets(content)
        if hits:
            rel = path.relative_to(REPO_ROOT)
            findings.append(f"{rel}: {', '.join(hits)}")
    assert not findings, "Potential secrets detected:\n" + "\n".join(findings)


def test_env_example_contains_placeholders_only() -> None:
    """`.env.example` must exist and keep all secret variables empty."""
    env_example = REPO_ROOT / ".env.example"
    assert env_example.is_file(), ".env.example is missing"
    violations = parse_env_example_violations(env_example.read_text(encoding="utf-8"))
    assert not violations, "`.env.example` contains non-placeholder values:\n" + "\n".join(
        violations
    )


def test_env_is_ignored_and_not_tracked() -> None:
    """`.env` must be gitignored and never tracked in git."""
    tracked = {p.relative_to(REPO_ROOT).as_posix() for p in _git_tracked_files()}
    assert ".env" not in tracked, ".env must never be tracked in git"
    assert _git_check_ignore(".env"), ".env must be ignored by .gitignore"
    assert _git_check_ignore(".env.local"), ".env.local must be ignored by .gitignore"
    assert not _git_check_ignore(".env.example"), ".env.example must NOT be ignored"


def test_forbidden_instruction_and_skill_files_absent() -> None:
    """Controlling instruction .md and local SKILL.md must never be copied into the repo."""
    # 1. Check all git-tracked paths unconditionally.
    tracked_bad = [
        p.relative_to(REPO_ROOT).as_posix()
        for p in _git_tracked_files()
        if p.name in FORBIDDEN_FILENAMES
    ]
    assert not tracked_bad, "Forbidden files tracked in git:\n" + "\n".join(tracked_bad)

    # 2. Check working-tree paths, excluding only verified gitignored .venv/ (third-party packages
    #    such as FastAPI may bundle their own SKILL.md inside site-packages).
    skip_venv = _git_check_ignore(".venv")
    # Playwright ships three CLI reference files in its ignored npm package.
    # Keep the unconditional tracked-path check above and check all project files.
    playwright_docs = {
        f"frontend/node_modules/playwright-core/lib/tools/skills/{name}/SKILL.md"
        for name in ("playwright-cli", "playwright-component-testing", "playwright-trace")
    }
    present: list[str] = []
    for path in REPO_ROOT.rglob("*"):
        rel_parts = path.relative_to(REPO_ROOT).parts
        if ".git" in rel_parts:
            continue
        if skip_venv and ".venv" in rel_parts:
            continue
        if path.name in FORBIDDEN_FILENAMES:
            relative = path.relative_to(REPO_ROOT).as_posix()
            if relative in playwright_docs and _git_check_ignore(relative):
                continue
            present.append(relative)
    assert not present, "Forbidden files found in repository:\n" + "\n".join(present)


def test_gitignore_data_backups_and_frontend_dist_rules() -> None:
    """`data/` and `backups/` must be ignored; `frontend/dist/` must remain committable."""
    assert _git_check_ignore("data/raw/sample.json"), "data/ must be ignored"
    assert _git_check_ignore("backups/archive.zip"), "backups/ must be ignored"
    assert not _git_check_ignore("frontend/dist/"), "frontend/dist/ must NOT be ignored"
    assert not _git_check_ignore(
        "frontend/dist/index.html"
    ), "frontend/dist/index.html must NOT be ignored"


def test_scanner_detects_synthetic_secrets() -> None:
    """Scanner helpers must catch synthetic secret strings constructed at runtime."""
    fake_gh = "gh" + "p_" + "A" * 36
    fake_gho = "gh" + "o_" + "D" * 36
    fake_pat = "github_" + "pat_" + "1234567890_" + "B" * 20
    fake_sk = "sk" + "-proj-" + "C" * 32
    fake_aws = "AK" + "IA" + "0123456789ABCDEF"
    fake_aws_temp = "AS" + "IA" + "0123456789ABCDEF"
    fake_google = "AI" + "za" + "E" * 35
    fake_pem = "-----BEGIN RSA PRIVATE" + " KEY-----"
    fake_enc_pem = "-----BEGIN ENCRYPTED PRIVATE" + " KEY-----"
    fake_bearer = "Bearer " + "d" * 30

    assert "github_classic_token" in scan_text_for_secrets(fake_gh)
    assert "github_oauth_token" in scan_text_for_secrets(fake_gho)
    assert "github_fine_grained_token" in scan_text_for_secrets(fake_pat)
    assert "openai_api_key" in scan_text_for_secrets(fake_sk)
    assert "aws_access_key" in scan_text_for_secrets(fake_aws)
    assert "aws_temp_access_key" in scan_text_for_secrets(fake_aws_temp)
    assert "google_api_key" in scan_text_for_secrets(fake_google)
    assert "private_key_header" in scan_text_for_secrets(fake_pem)
    assert "private_key_header" in scan_text_for_secrets(fake_enc_pem)
    assert "bearer_token_literal" in scan_text_for_secrets(fake_bearer)
    assert scan_text_for_secrets("clean research note without credentials") == []
    assert parse_env_example_violations("UN_COMTRADE_API_KEY=\nAPP_PORT=8000\n") == []
    assert parse_env_example_violations("X_BEARER_TOKEN=not-empty\n") != []


def test_cloud_run_bundle_excludes_raw_and_credentials(tmp_path):
    from scripts.prepare_cloud_run_bundle import prepare_bundle

    source = tmp_path / "source"
    (source / "data" / "snapshots").mkdir(parents=True)
    (source / "data" / "history").mkdir(parents=True)
    (source / "data" / "raw").mkdir(parents=True)
    (source / "data" / "snapshots" / "last_good.pointer").write_text("snap-x")
    (source / "data" / "history" / "active.txt").write_text("v-x")
    (source / "data" / "raw" / "secret.json").write_text("raw")
    (source / ".env").write_text("TOKEN=hidden")
    (source / "README.md").write_text("ok")
    bundle = prepare_bundle(source, tmp_path / "bundle")
    assert (bundle / "README.md").is_file()
    assert (bundle / "Procfile").is_file()
    assert not (bundle / ".env").exists()
    assert not (bundle / "data" / "raw").exists()
