"""Safe stdlib XML parsing helpers rejecting DTD and entity declarations."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from xml.parsers import expat

from memory_intel.ingestion.errors import AdapterFetchError

_DTD_OR_ENTITY_RE = re.compile(r"<!\s*(DOCTYPE|ENTITY)\b", re.IGNORECASE)


def safe_parse_xml(
    text: str,
    *,
    source_id: str,
    context: str = "XML",
) -> ET.Element:
    """Parse XML strictly while rejecting DTD declarations and entity declarations.

    Prevents XXE and internal entity expansion (e.g. Billion Laughs) using stdlib
    ``xml.parsers.expat`` handlers plus a strict pre-check before delegating to
    ``xml.etree.ElementTree.fromstring``.
    """
    if _DTD_OR_ENTITY_RE.search(text):
        raise AdapterFetchError(
            source_id,
            f"Rejected unsafe {context}: DTD/ENTITY declarations are forbidden",
        )

    parser = expat.ParserCreate()

    def _reject_doctype(*_args: object) -> None:
        raise AdapterFetchError(
            source_id,
            f"Rejected unsafe {context}: DOCTYPE declaration is forbidden",
        )

    def _reject_entity(*_args: object) -> None:
        raise AdapterFetchError(
            source_id,
            f"Rejected unsafe {context}: ENTITY declaration is forbidden",
        )

    def _reject_unparsed_entity(*_args: object) -> None:
        raise AdapterFetchError(
            source_id,
            f"Rejected unsafe {context}: unparsed entity declaration is forbidden",
        )

    def _reject_notation(*_args: object) -> None:
        raise AdapterFetchError(
            source_id,
            f"Rejected unsafe {context}: NOTATION declaration is forbidden",
        )

    def _reject_external_entity(*_args: object) -> int:
        raise AdapterFetchError(
            source_id,
            f"Rejected unsafe {context}: external entity reference is forbidden",
        )

    parser.StartDoctypeDeclHandler = _reject_doctype
    parser.EntityDeclHandler = _reject_entity
    parser.UnparsedEntityDeclHandler = _reject_unparsed_entity
    parser.NotationDeclHandler = _reject_notation
    parser.ExternalEntityRefHandler = _reject_external_entity

    try:
        parser.Parse(text, True)
    except AdapterFetchError:
        raise
    except expat.ExpatError as exc:
        raise AdapterFetchError(source_id, f"Invalid {context}: {exc}") from exc

    try:
        return ET.fromstring(text)
    except ET.ParseError as exc:
        raise AdapterFetchError(source_id, f"Invalid {context}: {exc}") from exc
