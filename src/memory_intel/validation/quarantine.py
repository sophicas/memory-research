"""Quarantine queue and validation issue records (docs/methodology/validation.md §3)."""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from memory_intel.storage.base import StorageBackend

VALID_SEVERITIES: frozenset[str] = frozenset({"error", "quarantine", "warning", "info"})
VALID_RESOLUTION_STATUSES: frozenset[str] = frozenset(
    {"open", "acknowledged", "resolved", "overridden"}
)


def _utc_now_rfc3339() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class ValidationIssue:
    """Single validation finding emitted by VR-01..VR-21."""

    rule_id: str
    severity: str
    message: str
    source_id: str | None = None
    observation_id: str | None = None
    target_key: str = ""
    expected_value: str | None = None
    actual_value: str | None = None
    detected_at: str = field(default_factory=_utc_now_rfc3339)
    issue_id: str = field(default_factory=lambda: f"iss_{uuid.uuid4().hex[:12]}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "issue_id": self.issue_id,
            "rule_id": self.rule_id,
            "severity": self.severity,
            "message": self.message,
            "source_id": self.source_id,
            "observation_id": self.observation_id,
            "target_key": self.target_key,
            "expected_value": self.expected_value,
            "actual_value": self.actual_value,
            "detected_at": self.detected_at,
        }


@dataclass
class QuarantineEntry:
    """Quarantined observation/issue awaiting maintainer review."""

    issue_id: str
    rule_id: str
    severity: str
    message: str
    source_id: str | None
    observation_id: str | None
    target_key: str
    expected_value: str | None
    actual_value: str | None
    detected_at: str
    resolution_status: str = "open"
    reviewer: str | None = None
    reviewed_at: str | None = None
    justification: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "issue_id": self.issue_id,
            "rule_id": self.rule_id,
            "severity": self.severity,
            "message": self.message,
            "source_id": self.source_id,
            "observation_id": self.observation_id,
            "target_key": self.target_key,
            "expected_value": self.expected_value,
            "actual_value": self.actual_value,
            "detected_at": self.detected_at,
            "resolution_status": self.resolution_status,
            "reviewer": self.reviewer,
            "reviewed_at": self.reviewed_at,
            "justification": self.justification,
        }


class QuarantineQueue:
    """In-memory quarantine queue with audited status transitions and storage persistence."""

    def __init__(self, entries: Sequence[QuarantineEntry] | None = None) -> None:
        self._entries: dict[str, QuarantineEntry] = {}
        if entries:
            for entry in entries:
                self._entries[entry.issue_id] = entry

    def enqueue(self, issue: ValidationIssue) -> QuarantineEntry:
        """Add a failing/blocking issue to the quarantine queue with status ``open``."""
        entry = QuarantineEntry(
            issue_id=issue.issue_id,
            rule_id=issue.rule_id,
            severity=issue.severity,
            message=issue.message,
            source_id=issue.source_id,
            observation_id=issue.observation_id,
            target_key=issue.target_key,
            expected_value=issue.expected_value,
            actual_value=issue.actual_value,
            detected_at=issue.detected_at,
            resolution_status="open",
        )
        self._entries[entry.issue_id] = entry
        return entry

    def resolve(
        self,
        issue_id: str,
        resolution_status: str,
        *,
        reviewer: str,
        justification: str,
    ) -> QuarantineEntry:
        """Transition a quarantined item with mandatory reviewer and written justification."""
        if issue_id not in self._entries:
            raise KeyError(f"Unknown quarantine issue_id: {issue_id}")
        if resolution_status not in VALID_RESOLUTION_STATUSES:
            raise ValueError(
                f"Invalid resolution_status {resolution_status!r}. "
                f"Allowed: {sorted(VALID_RESOLUTION_STATUSES)}"
            )
        if not reviewer or not reviewer.strip():
            raise ValueError("reviewer is required when resolving a quarantine entry")
        if not justification or not justification.strip():
            raise ValueError("justification is required when resolving a quarantine entry")

        entry = self._entries[issue_id]
        entry.resolution_status = resolution_status
        entry.reviewer = reviewer.strip()
        entry.reviewed_at = _utc_now_rfc3339()
        entry.justification = justification.strip()
        return entry

    def get(self, issue_id: str) -> QuarantineEntry | None:
        return self._entries.get(issue_id)

    def list_entries(self, *, status: str | None = None) -> list[QuarantineEntry]:
        items = list(self._entries.values())
        if status is not None:
            items = [e for e in items if e.resolution_status == status]
        return items

    def open_observation_ids(self) -> set[str]:
        """Return observation IDs currently held in open quarantine."""
        return {
            e.observation_id
            for e in self._entries.values()
            if e.resolution_status == "open" and e.observation_id
        }

    def __len__(self) -> int:
        return len(self._entries)

    def to_records(self) -> list[dict[str, Any]]:
        return [e.to_dict() for e in self._entries.values()]

    @classmethod
    def from_records(cls, records: Sequence[Mapping[str, Any]]) -> QuarantineQueue:
        entries = [
            QuarantineEntry(
                issue_id=str(r["issue_id"]),
                rule_id=str(r["rule_id"]),
                severity=str(r["severity"]),
                message=str(r.get("message") or ""),
                source_id=r.get("source_id"),
                observation_id=r.get("observation_id"),
                target_key=str(r.get("target_key") or ""),
                expected_value=r.get("expected_value"),
                actual_value=r.get("actual_value"),
                detected_at=str(r.get("detected_at") or _utc_now_rfc3339()),
                resolution_status=str(r.get("resolution_status") or "open"),
                reviewer=r.get("reviewer"),
                reviewed_at=r.get("reviewed_at"),
                justification=r.get("justification"),
            )
            for r in records
        ]
        return cls(entries)

    def save_to_storage(self, storage: StorageBackend, *, overwrite: bool = True) -> int:
        """Persist quarantine queue entries into the ``quarantine_queue`` table."""
        return storage.write_table("quarantine_queue", self.to_records(), overwrite=overwrite)
