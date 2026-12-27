"""Immutable raw artifact writer with SHA-256 checksums and .meta.json sidecars."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from memory_intel.ingestion.errors import RawArtifactExistsError

_SAFE_SEGMENT_RE = re.compile(r"\A[A-Za-z0-9._-]+\Z")


def _validate_segment(value: str, label: str) -> str:
    if not value or value in {".", ".."} or not _SAFE_SEGMENT_RE.match(value):
        raise ValueError(f"Invalid path segment for {label}: {value!r}")
    return value


def _format_utc_rfc3339(dt: datetime | None = None) -> str:
    value = dt if dt is not None else datetime.now(UTC)
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class RawArtifactMetadata:
    """Metadata stored in the immutable .meta.json sidecar alongside raw bytes."""

    source_id: str
    vintage: str
    artifact_id: str
    retrieved_at: str
    url: str
    params: dict[str, Any]
    http_status: int | None
    content_type: str | None
    sha256: str
    byte_length: int
    is_synthetic: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class RawArtifactRef:
    """Reference to a persisted raw artifact and its metadata sidecar."""

    data_path: Path
    meta_path: Path
    metadata: RawArtifactMetadata


class RawArtifactWriter:
    """Stores immutable raw responses under ``{base_dir}/{source_id}/{vintage}/{artifact_id}.{ext}``.

    Each artifact has a companion ``.meta.json`` sidecar recording provenance,
    SHA-256 digest, byte length, and whether the payload is synthetic. Existing
    files are never overwritten.
    """

    def __init__(self, base_dir: Path | str = Path("data/raw")) -> None:
        self.base_dir = Path(base_dir)

    def write(
        self,
        *,
        source_id: str,
        vintage: str,
        artifact_id: str,
        ext: str,
        payload: bytes,
        url: str,
        params: dict[str, Any] | None = None,
        http_status: int | None = None,
        content_type: str | None = None,
        retrieved_at: str | None = None,
        is_synthetic: bool = False,
    ) -> RawArtifactRef:
        """Persist raw bytes and an immutable ``.meta.json`` sidecar."""
        safe_source = _validate_segment(source_id, "source_id")
        safe_vintage = _validate_segment(vintage, "vintage")
        safe_artifact = _validate_segment(artifact_id, "artifact_id")
        safe_ext = _validate_segment(ext.lstrip("."), "ext")

        target_dir = self.base_dir / safe_source / safe_vintage
        data_path = target_dir / f"{safe_artifact}.{safe_ext}"
        meta_path = data_path.with_name(f"{data_path.name}.meta.json")

        if data_path.exists():
            raise RawArtifactExistsError(str(data_path))
        if meta_path.exists():
            raise RawArtifactExistsError(str(meta_path))

        digest = hashlib.sha256(payload).hexdigest()
        metadata = RawArtifactMetadata(
            source_id=safe_source,
            vintage=safe_vintage,
            artifact_id=safe_artifact,
            retrieved_at=retrieved_at or _format_utc_rfc3339(),
            url=url,
            params=dict(params or {}),
            http_status=http_status,
            content_type=content_type,
            sha256=digest,
            byte_length=len(payload),
            is_synthetic=bool(is_synthetic),
        )

        target_dir.mkdir(parents=True, exist_ok=True)
        # Use exclusive creation ('xb') so concurrent writers cannot overwrite.
        try:
            with data_path.open("xb") as fh:
                fh.write(payload)
        except FileExistsError as exc:
            raise RawArtifactExistsError(str(data_path)) from exc

        meta_bytes = (json.dumps(metadata.to_dict(), indent=2, sort_keys=True) + "\n").encode(
            "utf-8"
        )
        try:
            with meta_path.open("xb") as fh:
                fh.write(meta_bytes)
        except FileExistsError as exc:
            data_path.unlink(missing_ok=True)
            raise RawArtifactExistsError(str(meta_path)) from exc
        except Exception:
            data_path.unlink(missing_ok=True)
            raise

        return RawArtifactRef(data_path=data_path, meta_path=meta_path, metadata=metadata)

    @staticmethod
    def verify(ref: RawArtifactRef) -> bool:
        """Re-hash ``ref.data_path`` and verify SHA-256 and byte length match ``.meta.json``."""
        meta = json.loads(ref.meta_path.read_text(encoding="utf-8"))
        payload = ref.data_path.read_bytes()
        actual_sha256 = hashlib.sha256(payload).hexdigest()
        return (
            actual_sha256 == meta.get("sha256")
            and len(payload) == meta.get("byte_length")
        )
