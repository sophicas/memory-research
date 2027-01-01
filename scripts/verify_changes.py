"""Run the release checks locally, or selected pytest targets during development."""

import argparse
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def checks(targets):
    yield "pytest", ROOT, [sys.executable, "-m", "pytest", "-q", *targets]
    if not targets:
        frontend = ROOT / "frontend"
        yield "TypeScript", frontend, [shutil.which("npx") or "npx", "tsc", "--noEmit"]
        yield "Build", frontend, [shutil.which("npm") or "npm", "run", "build"]
        yield "Whitespace", ROOT, ["git", "diff", "--check", "HEAD"]


def verify(targets, verbose=False):
    print("Targeted tests only" if targets else "Full pre-push checks", flush=True)
    for label, directory, command in checks(targets):
        start = time.monotonic()
        try:
            result = subprocess.run(
                command, cwd=directory, stdout=None if verbose else subprocess.PIPE,
                stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
            )
        except OSError as exc:
            print(f"{label} ERROR {exc.strerror}")
            return 1
        lines = (result.stdout or "").splitlines()
        state = "FAIL" if result.returncode else "PASS"
        print(f"{label} {state} ({time.monotonic() - start:.1f}s)", flush=True)
        if result.returncode:
            if not verbose:
                # Prevent dumping raw HTTP fixtures, environment values or tracebacks.
                failures = [s.split(" - ", 1)[0].split("[", 1)[0] for s in lines
                            if s.startswith(("FAILED tests/", "ERROR tests/"))]
                for failure in failures[:5]:
                    print(failure[:140])
                print("Inspect the failing step locally with --verbose before sharing any output.")
            return result.returncode
        if label == "pytest":
            summary = next((s for s in reversed(lines) if re.search(r"\d+ passed", s)), "")
            if summary:
                print(summary[:160], flush=True)
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verbose", action="store_true", help="Show full local command output")
    parser.add_argument("--tests", nargs="+", default=[], help="Only run these pytest targets")
    args = parser.parse_args()
    raise SystemExit(verify(args.tests, args.verbose))
