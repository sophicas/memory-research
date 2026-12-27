"""Generic RSS 2.0 and Atom XML feed adapter using stdlib xml.etree.ElementTree."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from typing import Any

from memory_intel.ingestion.base import BaseSourceAdapter, FetchResult, utc_now_rfc3339
from memory_intel.ingestion.errors import AdapterFetchError
from memory_intel.ingestion.xml_utils import safe_parse_xml


def _local_name(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[1]
    return tag


def _child_text(parent: ET.Element, *names: str) -> str | None:
    target = set(names)
    for child in parent:
        if _local_name(child.tag) in target:
            text = (child.text or "").strip()
            if text:
                return text
    return None


def _atom_link(entry: ET.Element) -> str | None:
    first_href: str | None = None
    for child in entry:
        if _local_name(child.tag) != "link":
            continue
        href = (child.attrib.get("href") or "").strip()
        if not href:
            text = (child.text or "").strip()
            if text:
                return text
            continue
        rel = (child.attrib.get("rel") or "alternate").lower()
        if rel == "alternate":
            return href
        if first_href is None:
            first_href = href
    return first_href


class RSSFeedAdapter(BaseSourceAdapter):
    """Read-only RSS 2.0 / Atom XML feed adapter.

    Extracts headline metadata (title, link, published_at, summary, guid)
    without executing remote scripts or fetching linked pages. All entries are
    tagged as qualitative leads isolated from numeric trade totals.
    """

    source_id = "rss_generic"
    default_min_interval_s = 2.0
    requires_api_key_env = None
    default_ext = "xml"

    def fetch(self, vintage: str, *, feed_url: str | None = None, **kwargs: Any) -> FetchResult:
        url = feed_url or self.config.url
        if not url:
            raise AdapterFetchError(self.config.source_id, "No feed URL configured")
        response = self._http_get(
            url,
            headers={"Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml"},
        )
        records = self.parse(response.content)
        return FetchResult(
            source_id=self.config.source_id,
            vintage=vintage,
            url=url,
            params={},
            http_status=response.status_code,
            content_type=response.headers.get("Content-Type"),
            body=response.content,
            retrieved_at=utc_now_rfc3339(),
            is_synthetic=self.is_mocked_or_synthetic,
            records=records,
        )

    def parse(self, raw_bytes: bytes, **kwargs: Any) -> list[dict[str, Any]]:
        """Parse RSS 2.0 or Atom XML bytes into qualitative lead item dicts."""
        try:
            text = raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise AdapterFetchError(self.config.source_id, f"Invalid RSS/Atom XML: {exc}") from exc
        root = safe_parse_xml(text, source_id=self.config.source_id, context="RSS/Atom XML")

        root_name = _local_name(root.tag).lower()
        if root_name == "feed":
            return self._parse_atom(root)
        return self._parse_rss2(root)

    def _base_record(
        self,
        *,
        title: str | None,
        link: str | None,
        published_at: str | None,
        summary: str | None,
        guid: str | None,
        feed_format: str,
    ) -> dict[str, Any]:
        return {
            "source_id": self.config.source_id,
            "source_tier": "qualitative_lead",
            "tag": str(self.config.raw.get("tag", "INTERPRETATION")),
            "feed_format": feed_format,
            "title": title,
            "link": link,
            "published_at": published_at,
            "summary": summary,
            "guid": guid,
        }

    def _parse_rss2(self, root: ET.Element) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for elem in root.iter():
            if _local_name(elem.tag) != "item":
                continue
            title = _child_text(elem, "title")
            link = _child_text(elem, "link")
            published_at = _child_text(elem, "pubDate", "date")
            summary = _child_text(elem, "description", "summary")
            guid = _child_text(elem, "guid") or link
            items.append(
                self._base_record(
                    title=title,
                    link=link,
                    published_at=published_at,
                    summary=summary,
                    guid=guid,
                    feed_format="rss2",
                )
            )
        return items

    def _parse_atom(self, root: ET.Element) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for elem in root:
            if _local_name(elem.tag) != "entry":
                continue
            title = _child_text(elem, "title")
            link = _atom_link(elem)
            published_at = _child_text(elem, "published", "updated")
            summary = _child_text(elem, "summary", "content")
            guid = _child_text(elem, "id") or link
            items.append(
                self._base_record(
                    title=title,
                    link=link,
                    published_at=published_at,
                    summary=summary,
                    guid=guid,
                    feed_format="atom",
                )
            )
        return items


class OECDSemiRSSAdapter(RSSFeedAdapter):
    source_id = "qual_oecd_semi"


class SEMIRSSAdapter(RSSFeedAdapter):
    source_id = "qual_semi"


class SIARSSAdapter(RSSFeedAdapter):
    source_id = "qual_sia"


class WSTRSSAdapter(RSSFeedAdapter):
    source_id = "qual_wsts"
