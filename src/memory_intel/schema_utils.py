"""Shared Draft 2020-12 JSON Schema registry and strict FormatChecker helpers."""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SCHEMAS_DIR = REPO_ROOT / "schemas"

# Use \Z rather than $ so strings with a trailing newline are rejected.
_RFC3339_DATETIME_RE = re.compile(
    r"\A\d{4}-\d{2}-\d{2}[Tt]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[Zz]|[+-]\d{2}:\d{2})\Z"
)


def build_format_checker() -> FormatChecker:
    """Return a FormatChecker with strict RFC 3339 date-time validation enabled."""
    checker = FormatChecker()

    @checker.checks("date-time", ValueError)
    def _check_date_time(instance: object) -> bool:
        if not isinstance(instance, str):
            return True
        if not _RFC3339_DATETIME_RE.match(instance):
            return False
        # Parse calendar date/time and timezone offset strictly.
        normalized = instance.replace("t", "T").replace("z", "Z")
        dt = datetime.fromisoformat(normalized)
        return dt.tzinfo is not None

    return checker


def build_schema_registry(schemas_dir: Path = SCHEMAS_DIR) -> Registry:
    """Load all local schemas/*.schema.json files into a referencing.Registry by $id."""
    resources: list[tuple[str, Resource]] = []
    for path in sorted(schemas_dir.glob("*.schema.json")):
        contents = json.loads(path.read_text(encoding="utf-8"))
        resource = Resource.from_contents(contents)
        uri = contents.get("$id")
        if uri:
            resources.append((uri, resource))
        resources.append((path.name, resource))
    return Registry().with_resources(resources)


def load_schema(name: str, schemas_dir: Path = SCHEMAS_DIR) -> dict:
    """Load a single schema dict from schemas/<name>."""
    path = schemas_dir / name
    if not path.is_file():
        raise FileNotFoundError(f"Missing schema file: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def build_validator(name: str, schemas_dir: Path = SCHEMAS_DIR) -> Draft202012Validator:
    """Build a Draft 2020-12 validator with local $ref registry and format checker."""
    schema = load_schema(name, schemas_dir=schemas_dir)
    return Draft202012Validator(
        schema,
        registry=build_schema_registry(schemas_dir),
        format_checker=build_format_checker(),
    )
