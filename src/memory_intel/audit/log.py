"""Append-only SHA-256 hash-chained audit log, reversible overrides, and deletion log."""

from __future__ import annotations

import hashlib
import json
import os
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

GENESIS_HASH = "0" * 64


class AuditError(ValueError):
    """Raised on invalid audit, override, or deletion log operations."""


def _utc_now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def _compute_entry_hash(entry_without_hash: dict[str, Any]) -> str:
    digest = hashlib.sha256(_canonical_json(entry_without_hash).encode("utf-8"))
    return digest.hexdigest()


def _append_jsonl(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = _canonical_json(record) + "\n"
    with path.open("a", encoding="utf-8") as fh:
        fh.write(line)
        fh.flush()
        os.fsync(fh.fileno())


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    entries: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as fh:
        for line_no, raw_line in enumerate(fh, start=1):
            stripped = raw_line.strip()
            if not stripped:
                continue
            try:
                parsed = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise AuditError(f"Corrupt JSONL at {path}:{line_no}: {exc}") from exc
            if not isinstance(parsed, dict):
                raise AuditError(f"Expected JSON object at {path}:{line_no}")
            entries.append(parsed)
    return entries


class AuditLog:
    """Tamper-evident, append-only JSONL audit log with SHA-256 hash chaining."""

    def __init__(self, log_path: str | Path) -> None:
        self.log_path = Path(log_path)
        self._lock = threading.Lock()

    def _last_hash(self) -> str:
        entries = _read_jsonl(self.log_path)
        if not entries:
            return GENESIS_HASH
        return str(entries[-1].get("entry_hash", GENESIS_HASH))

    def append(
        self,
        *,
        event_type: str,
        actor: str,
        entity_id: str,
        payload: dict[str, Any] | None = None,
        timestamp: str | None = None,
    ) -> dict[str, Any]:
        """Append a new immutable, hash-chained event to the audit log."""
        if not event_type or not event_type.strip():
            raise AuditError("event_type must be non-empty")
        if not actor or not actor.strip():
            raise AuditError("actor must be non-empty")
        if not entity_id or not entity_id.strip():
            raise AuditError("entity_id must be non-empty")

        with self._lock:
            prev_hash = self._last_hash()
            body: dict[str, Any] = {
                "event_id": f"evt_{uuid.uuid4().hex[:16]}",
                "timestamp": timestamp or _utc_now_iso(),
                "event_type": event_type.strip(),
                "actor": actor.strip(),
                "entity_id": entity_id.strip(),
                "payload": payload if payload is not None else {},
                "prev_hash": prev_hash,
            }
            entry_hash = _compute_entry_hash(body)
            entry = {**body, "entry_hash": entry_hash}
            _append_jsonl(self.log_path, entry)
            return entry

    def read_events(
        self,
        *,
        event_type: str | None = None,
        entity_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Read audit events with optional filtering by event_type or entity_id."""
        events = _read_jsonl(self.log_path)
        if event_type is not None:
            events = [e for e in events if e.get("event_type") == event_type]
        if entity_id is not None:
            events = [e for e in events if e.get("entity_id") == entity_id]
        return events

    def verify_chain(self) -> tuple[bool, list[str]]:
        """Verify every link and SHA-256 digest in the hash chain.

        Returns:
            A tuple ``(is_valid, errors)``.
        """
        errors: list[str] = []
        try:
            entries = _read_jsonl(self.log_path)
        except AuditError as exc:
            return False, [str(exc)]

        expected_prev = GENESIS_HASH
        for idx, entry in enumerate(entries, start=1):
            actual_prev = entry.get("prev_hash")
            if actual_prev != expected_prev:
                errors.append(
                    f"Entry {idx} ({entry.get('event_id', '?')}): prev_hash mismatch "
                    f"(expected {expected_prev}, got {actual_prev})"
                )
            recorded_hash = entry.get("entry_hash")
            body = {k: v for k, v in entry.items() if k != "entry_hash"}
            computed_hash = _compute_entry_hash(body)
            if recorded_hash != computed_hash:
                errors.append(
                    f"Entry {idx} ({entry.get('event_id', '?')}): entry_hash mismatch "
                    f"(recorded {recorded_hash}, computed {computed_hash})"
                )
            expected_prev = str(recorded_hash or "")

        return len(errors) == 0, errors


class OverrideManager:
    """Reversible manual overrides backed by append-only JSONL + AuditLog.

    History is never deleted: reverting an override appends a revert entry
    referencing the original ``override_id`` and emits an audit event.
    """

    def __init__(
        self,
        overrides_path: str | Path,
        audit_log: AuditLog | None = None,
    ) -> None:
        self.overrides_path = Path(overrides_path)
        self.audit_log = audit_log
        self._lock = threading.Lock()

    def record_override(
        self,
        *,
        entity_id: str,
        field_name: str,
        previous_value: Any,
        new_value: Any,
        reason: str,
        actor: str,
    ) -> dict[str, Any]:
        """Record a manual override with reason and previous value."""
        if not reason or not reason.strip():
            raise AuditError("Override reason must be non-empty")
        if not actor or not actor.strip():
            raise AuditError("Override actor must be non-empty")
        if not entity_id or not entity_id.strip():
            raise AuditError("Override entity_id must be non-empty")
        if not field_name or not field_name.strip():
            raise AuditError("Override field_name must be non-empty")

        with self._lock:
            record: dict[str, Any] = {
                "override_id": f"ovr_{uuid.uuid4().hex[:12]}",
                "action": "apply",
                "timestamp": _utc_now_iso(),
                "entity_id": entity_id.strip(),
                "field_name": field_name.strip(),
                "previous_value": previous_value,
                "new_value": new_value,
                "reason": reason.strip(),
                "actor": actor.strip(),
            }
            _append_jsonl(self.overrides_path, record)

        if self.audit_log is not None:
            self.audit_log.append(
                event_type="override_applied",
                actor=record["actor"],
                entity_id=record["entity_id"],
                payload={
                    "override_id": record["override_id"],
                    "field_name": record["field_name"],
                    "previous_value": previous_value,
                    "new_value": new_value,
                    "reason": record["reason"],
                },
            )
        return record

    def revert_override(
        self,
        *,
        override_id: str,
        reason: str,
        actor: str,
    ) -> dict[str, Any]:
        """Revert an active override cleanly without deleting prior history."""
        if not reason or not reason.strip():
            raise AuditError("Revert reason must be non-empty")
        if not actor or not actor.strip():
            raise AuditError("Revert actor must be non-empty")

        with self._lock:
            entries = _read_jsonl(self.overrides_path)
            target = next(
                (e for e in entries if e.get("action") == "apply" and e.get("override_id") == override_id),
                None,
            )
            if target is None:
                raise AuditError(f"Unknown override_id: {override_id!r}")
            already_reverted = any(
                e.get("action") == "revert" and e.get("reverts_override_id") == override_id
                for e in entries
            )
            if already_reverted:
                raise AuditError(f"Override {override_id!r} has already been reverted")

            revert_record: dict[str, Any] = {
                "override_id": f"rev_{uuid.uuid4().hex[:12]}",
                "action": "revert",
                "reverts_override_id": override_id,
                "timestamp": _utc_now_iso(),
                "entity_id": target["entity_id"],
                "field_name": target["field_name"],
                "restored_value": target["previous_value"],
                "reverted_from_value": target["new_value"],
                "reason": reason.strip(),
                "actor": actor.strip(),
            }
            _append_jsonl(self.overrides_path, revert_record)

        if self.audit_log is not None:
            self.audit_log.append(
                event_type="override_reverted",
                actor=revert_record["actor"],
                entity_id=revert_record["entity_id"],
                payload={
                    "revert_id": revert_record["override_id"],
                    "reverts_override_id": override_id,
                    "field_name": revert_record["field_name"],
                    "restored_value": revert_record["restored_value"],
                    "reason": revert_record["reason"],
                },
            )
        return revert_record

    def history(self, *, entity_id: str | None = None) -> list[dict[str, Any]]:
        """Return full append-only override history."""
        entries = _read_jsonl(self.overrides_path)
        if entity_id is not None:
            entries = [e for e in entries if e.get("entity_id") == entity_id]
        return entries

    def active_overrides(self, *, entity_id: str | None = None) -> list[dict[str, Any]]:
        """Return currently active (unreverted) overrides."""
        entries = self.history(entity_id=entity_id)
        reverted_ids = {
            e.get("reverts_override_id") for e in entries if e.get("action") == "revert"
        }
        return [
            e
            for e in entries
            if e.get("action") == "apply" and e.get("override_id") not in reverted_ids
        ]


class DeletionLog:
    """Append-only log of logical and retention deletions (never silently vanish records)."""

    def __init__(
        self,
        deletions_path: str | Path,
        audit_log: AuditLog | None = None,
    ) -> None:
        self.deletions_path = Path(deletions_path)
        self.audit_log = audit_log
        self._lock = threading.Lock()

    def record_deletion(
        self,
        *,
        entity_id: str,
        entity_type: str,
        reason: str,
        policy: str,
        checksum: str,
        actor: str = "system",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Record a deletion event with reason, policy, and SHA-256 checksum."""
        if not entity_id or not entity_id.strip():
            raise AuditError("Deletion entity_id must be non-empty")
        if not reason or not reason.strip():
            raise AuditError("Deletion reason must be non-empty")
        if not policy or not policy.strip():
            raise AuditError("Deletion policy must be non-empty")

        with self._lock:
            record: dict[str, Any] = {
                "deletion_id": f"del_{uuid.uuid4().hex[:12]}",
                "timestamp": _utc_now_iso(),
                "entity_id": entity_id.strip(),
                "entity_type": entity_type.strip(),
                "reason": reason.strip(),
                "policy": policy.strip(),
                "checksum": checksum,
                "actor": actor.strip(),
                "metadata": metadata if metadata is not None else {},
            }
            _append_jsonl(self.deletions_path, record)

        if self.audit_log is not None:
            self.audit_log.append(
                event_type="deletion_recorded",
                actor=record["actor"],
                entity_id=record["entity_id"],
                payload={
                    "deletion_id": record["deletion_id"],
                    "entity_type": record["entity_type"],
                    "reason": record["reason"],
                    "policy": record["policy"],
                    "checksum": record["checksum"],
                },
            )
        return record

    def list_deletions(self, *, entity_type: str | None = None) -> list[dict[str, Any]]:
        """List all recorded deletion entries."""
        entries = _read_jsonl(self.deletions_path)
        if entity_type is not None:
            entries = [e for e in entries if e.get("entity_type") == entity_type]
        return entries
