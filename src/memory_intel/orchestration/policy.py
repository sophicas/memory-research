"""Official export-control and semiconductor-policy timeline.

The live refresh is deliberately opt-in.  It accepts only successful HTTP 200
responses from the named official endpoints and writes immutable raw responses
under ``data/raw``.  The normalized timeline is a small, auditable JSON file in
``data/policy``.  Missing or blocked sources are reported explicitly instead of
being replaced with inferred events.
"""
from __future__ import annotations

import json
import re
import tempfile
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from memory_intel.ingestion.raw_writer import RawArtifactWriter

EU_SPARQL_URL = "https://publications.europa.eu/webapi/rdf/sparql"
EU_CELEX_URL = "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:{code}"
NL_SRU_URL = "https://repository.overheid.nl/sru"
NL_DOCUMENT_URL = "https://zoek.officielebekendmakingen.nl/{document_id}.html"
FR_URL = "https://www.federalregister.gov/api/v1/documents.json"
SOURCE_NAMES = {
    "policy_eu_eurlex_trade": "EU Publications Office / EUR-Lex",
    "policy_nl_koop": "Netherlands official gazette (KOOP)",
    "policy_kr_motir": "Republic of Korea Ministry of Trade, Industry and Resources",
    "policy_us_bis_export_controls": "US Federal Register / Bureau of Industry and Security",
}

# These are deliberately narrow, high-signal legal acts.  The UI title is a
# normalized descriptor.  The CELEX link remains the authoritative text.
EU_ACTS: dict[str, dict[str, Any]] = {
    "32021R0821": {
        "title": "EU dual-use export-control recast (Regulation (EU) 2021/821)",
        "event_type": "dual_use_recast",
        "tags": ["dual-use", "export-controls", "EU"],
    },
    "32023R0066": {
        "title": "EU dual-use control-list amendment (Regulation (EU) 2023/66)",
        "event_type": "dual_use_annex_amendment",
        "tags": ["dual-use", "export-controls", "EU"],
    },
    "32023R0996": {
        "title": "EU dual-use control-list amendment (Regulation (EU) 2023/996)",
        "event_type": "dual_use_annex_amendment",
        "tags": ["dual-use", "export-controls", "EU"],
    },
    "32023R1781": {
        "title": "European Chips Act (Regulation (EU) 2023/1781)",
        "event_type": "semiconductor_policy",
        "tags": ["semiconductors", "industrial-policy", "EU"],
    },
    "32024R2547": {
        "title": "EU dual-use control-list amendment (Regulation (EU) 2024/2547)",
        "event_type": "dual_use_annex_amendment",
        "tags": ["dual-use", "export-controls", "EU"],
    },
    "32025R2003": {
        "title": "EU dual-use control-list amendment (Regulation (EU) 2025/2003)",
        "event_type": "dual_use_annex_amendment",
        "tags": ["dual-use", "export-controls", "EU"],
    },
}

# Dutch official gazette records specifically naming advanced semiconductor
# manufacturing equipment.  Other SRU hits are parliamentary questions or
# research grants and are intentionally excluded from the controls timeline.
NL_DOCUMENTS = {
    "stcrt-2023-18212",
    "stcrt-2024-29008",
    "stcrt-2025-1894",
    "stcrt-2025-38653",
}

# Korean Ministry of Trade, Industry and Resources releases are contextual
# official events.  They report cooperation or coordination and do not, by
# themselves, establish a new legal restriction.
KOREA_RELEASES = (
    "https://english.motir.go.kr/eng/article/EATCLdfa319ada/1707/view",
    "https://english.motir.go.kr/eng/article/EATCLdfa319ada/1482/view",
    "https://english.motir.go.kr/eng/article/EATCLdfa319ada/1688/view",
)

_EMPTY_SCOPE = (
    "This timeline contains selected official publications relevant to semiconductor "
    "policy or export controls. Publication is evidence that an official document was "
    "issued, not that a specific firm, product, destination, or shipment was affected. "
    "Legal effect, effective dates, thresholds, exceptions, and national implementation "
    "must be checked in the linked text. It is not legal advice."
)


def _empty(*, unavailable: list[dict[str, str]] | None = None) -> dict[str, Any]:
    return {
        "vintage": None,
        "data_label": "UNAVAILABLE",
        "is_synthetic": False,
        "policy": [],
        "unavailable": unavailable or [],
        "scope_note": _EMPTY_SCOPE,
    }


def _retrieved() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _http_error(source: str, exc: BaseException) -> dict[str, str]:
    return {"source": source, "reason": f"{type(exc).__name__}: {str(exc)[:180]}"}


def _event(*, date: str, title: str, link: str, source: str, url: str,
           retrieved: str, vintage: str, jurisdiction: str, document_id: str,
           event_type: str, tags: list[str], publication_date_type: str = "publication") -> dict[str, Any]:
    # Dates are kept as ISO strings, validated by the individual parsers.
    datetime.fromisoformat(date)
    return {
        "date": date,
        "publication_date": date,
        "publication_date_type": publication_date_type,
        "title": title,
        "link": link,
        "source": source,
        "source_name": SOURCE_NAMES.get(source, source),
        "url": url,
        "retrieved": retrieved,
        "vintage": vintage,
        "jurisdiction": jurisdiction,
        "document_id": document_id,
        "event_type": event_type,
        "tags": list(tags),
        "is_synthetic": False,
    }


def _parse_eu(payload: bytes, *, retrieved: str, vintage: str, source_url: str) -> list[dict[str, Any]]:
    """Parse the EU Publications Office SPARQL JSON result."""
    data = json.loads(payload.decode("utf-8"))
    events: list[dict[str, Any]] = []
    for binding in data.get("results", {}).get("bindings", []):
        code = str(binding.get("celex", {}).get("value", ""))
        cfg = EU_ACTS.get(code)
        if cfg is None:
            continue
        # The publication date is taken from the linked Official Journal issue.
        date = str(binding.get("published", {}).get("value", ""))
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
            continue
        events.append(_event(
            date=date, title=cfg["title"], link=EU_CELEX_URL.format(code=code),
            source="policy_eu_eurlex_trade", url=source_url, retrieved=retrieved,
            vintage=vintage, jurisdiction="EU", document_id=code,
            event_type=cfg["event_type"], tags=list(cfg["tags"]),
        ))
    return events


def _field(record: ET.Element, name: str) -> str:
    for node in record.iter():
        if node.tag.rsplit("}", 1)[-1] == name and node.text and node.text.strip():
            return node.text.strip()
    return ""


def _parse_nl(payload: bytes, *, retrieved: str, vintage: str, source_url: str) -> list[dict[str, Any]]:
    root = ET.fromstring(payload)
    events: list[dict[str, Any]] = []
    for record in root.findall(".//{*}recordData"):
        document_id = _field(record, "identifier")
        title = _field(record, "title")
        date = _field(record, "date")
        if document_id not in NL_DOCUMENTS or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
            continue
        if "geavanceerde productieapparatuur voor halfgeleiders" not in title.lower():
            continue
        events.append(_event(
            date=date,
            title=title,
            link=NL_DOCUMENT_URL.format(document_id=document_id),
            source="policy_nl_koop", url=source_url, retrieved=retrieved,
            vintage=vintage, jurisdiction="NL", document_id=document_id,
            event_type="national_export_control", tags=["semiconductors", "export-controls", "NL"],
        ))
    return events


def _html_title(html: str) -> str:
    match = re.search(r"<title[^>]*>(.*?)</title>", html, flags=re.I | re.S)
    if not match:
        return ""
    value = re.sub(r"\s+", " ", match.group(1))
    value = re.sub(r"&(?:amp|lt|gt);", lambda m: {"&amp;": "&", "&lt;": "<", "&gt;": ">"}[m.group(0)], value)
    return value.strip().split("<", 1)[0].strip()


def _parse_korea(payload: bytes, *, retrieved: str, vintage: str, link: str) -> list[dict[str, Any]]:
    html = payload.decode("utf-8", errors="replace")
    title = _html_title(html)
    registration = re.search(r"Registration\s+date.*?(20\d{2}-\d{2}-\d{2})", html, flags=re.I | re.S)
    dates = re.findall(r"20\d{2}-\d{2}-\d{2}", html)
    date = registration.group(1) if registration else (dates[0] if dates else "")
    if not title or not date:
        return []
    lowered = title.lower()
    if not any(term in lowered for term in ("chip", "export control", "industrial security")):
        return []
    event_type = "semiconductor_policy_context" if "chip" in lowered else "export_control_coordination"
    return [_event(
        date=date, title=title, link=link, source="policy_kr_motir", url=link,
        retrieved=retrieved, vintage=vintage, jurisdiction="KR", document_id=link.rstrip("/").split("/")[-2],
        event_type=event_type, tags=["semiconductors", "export-controls", "KR", "context-only"],
        publication_date_type="official_release",
    )]


def _write_json_atomic(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = (json.dumps(value, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    with tempfile.NamedTemporaryFile("wb", delete=False, dir=path.parent, prefix=".policy-") as handle:
        handle.write(payload)
        temp = Path(handle.name)
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def load_policy(root: Path) -> dict[str, Any]:
    """Load the active normalized policy timeline from a data directory.

    Missing, malformed, or incomplete local files return an empty fail-closed
    contract.  No network request is made by this function.
    """
    base = Path(root) / "policy"
    pointer = base / "active.txt"
    candidate: Path | None = None
    try:
        if pointer.is_file():
            name = pointer.read_text(encoding="utf-8").strip()
            if re.fullmatch(r"p\d{8}_\d{6}_\d{6}\.json", name):
                candidate = base / name
        if candidate is None or not candidate.is_file():
            files = sorted(base.glob("p*.json"))
            candidate = files[-1] if files else None
        if candidate is None or not candidate.is_file():
            return _empty()
        value = json.loads(candidate.read_text(encoding="utf-8"))
        if not isinstance(value, dict) or not isinstance(value.get("policy"), list):
            return _empty(unavailable=[{"source": "policy", "reason": "invalid local contract"}])
        value.setdefault("unavailable", [])
        value.setdefault("scope_note", _EMPTY_SCOPE)
        value["is_synthetic"] = False
        return value
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return _empty(unavailable=[{"source": "policy", "reason": f"local read failed: {type(exc).__name__}"}])


POLICY_SOURCES = {"policy_eu_eurlex_trade", "policy_nl_koop", "policy_kr_motir",
                  "policy_us_bis_export_controls"}


def policy_baseline(root: Path) -> dict[str, Any]:
    """Only restore an explicitly promoted, non-synthetic policy vintage."""
    base = root / "policy"
    name = (base / "active.txt").read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"p\d{8}_\d{6}_\d{6}\.json", name):
        raise ValueError("Invalid policy pointer")
    data = json.loads((base / name).read_text(encoding="utf-8"))
    if (data.get("vintage") != name[:-5] or data.get("is_synthetic") is not False
            or not isinstance(data.get("policy"), list)):
        raise ValueError("Invalid policy baseline")
    for row in data["policy"]:
        if (row.get("source") not in POLICY_SOURCES or row.get("is_synthetic") is not False
                or not all(row.get(k) for k in ("document_id", "date", "retrieved", "vintage"))):
            raise ValueError("Invalid policy event")
    return data


def retain_policy_history(output, previous):
    """Keep original evidence dates for absent documents. Fresh corrections win."""
    current = {(r["source"], r["document_id"]) for r in output["policy"]}
    retained = [r for r in previous["policy"] if (r["source"], r["document_id"]) not in current]
    if not retained:
        return
    counts = {}
    for row in retained:
        source = row["source"]
        counts[source] = counts.get(source, 0) + 1
    output["retained"] = {"baseline": previous["vintage"], "counts": counts}
    output["policy"] = sorted(output["policy"] + retained,
                              key=lambda row: (row["date"], row["source"], row["document_id"]))
    failed = {r["source"] for r in output["unavailable"]}
    for source in sorted(counts.keys() - failed):
        output["unavailable"].append({"source": source,
            "reason": "Earlier documents absent from latest response. Original retrieval dates retained."})


def refresh_policy(data_dir: Path | str, *, allow_live: bool = False,
                   client: httpx.Client | None = None, baseline: Path | None = None) -> dict[str, Any]:
    """Fetch selected official feeds and persist a new policy vintage.

    ``allow_live`` is required even when a client is injected.  An injected
    client is intended for deterministic tests and does not change the output
    label: tests should inspect parser helpers and never commit their files.
    """
    if not allow_live:
        raise ValueError("Pass --allow-live explicitly for official policy sources")
    root = Path(data_dir)
    previous = None
    if baseline is not None or (root / "policy/active.txt").is_file():
        previous = policy_baseline(baseline or root)
    vintage = datetime.now(UTC).strftime("p%Y%m%d_%H%M%S_%f")
    writer = RawArtifactWriter(root / "raw")
    own_client = client is None
    http = client or httpx.Client(timeout=45, follow_redirects=True)
    output = _empty()
    output.update(vintage=vintage, data_label="REAL_PARTIAL", is_synthetic=False)
    unavailable: list[dict[str, str]] = []
    events: list[dict[str, Any]] = []

    def fetch(source: str, artifact_id: str, url: str, *, params: dict[str, Any] | None = None,
              ext: str = "json") -> tuple[bytes, str, str]:
        response = http.get(url, params=params)
        if response.status_code != 200:
            raise ValueError(f"HTTP {response.status_code}")
        stamp = _retrieved()
        writer.write(source_id=source, vintage=vintage, artifact_id=artifact_id, ext=ext,
                     payload=response.content, url=url, params=params or {}, http_status=200,
                     content_type=response.headers.get("content-type"), retrieved_at=stamp,
                     is_synthetic=False)
        return response.content, stamp, str(response.url)

    try:
        query = (
            "PREFIX cdm: <http://publications.europa.eu/ontology/cdm#> "
            "SELECT DISTINCT ?celex ?published WHERE { "
            "?work cdm:resource_legal_id_celex ?celex . "
            "?work cdm:resource_legal_published_in_official-journal ?oj . "
            "?oj cdm:publication_general_date_publication ?published . "
            f"FILTER(STR(?celex) IN ({','.join(repr(c) for c in EU_ACTS)})) }}"
        )
        raw, stamp, request_url = fetch("policy_eu_eurlex_trade", "eurlex_sparql", EU_SPARQL_URL,
                                        params={"query": query, "format": "application/sparql-results+json"})
        parsed = _parse_eu(raw, retrieved=stamp, vintage=vintage, source_url=request_url)
        if not parsed:
            raise ValueError("no selected EU acts with official-journal dates")
        events.extend(parsed)
    except (httpx.HTTPError, ValueError, json.JSONDecodeError) as exc:
        unavailable.append(_http_error("policy_eu_eurlex_trade", exc))

    try:
        params = {"operation": "searchRetrieve", "version": "1.2", "query": 'c.product-area=officielepublicaties AND dt.title any "halfgeleiders"', "maximumRecords": 50}
        raw, stamp, request_url = fetch("policy_nl_koop", "koop_halfgeleiders", NL_SRU_URL, params=params, ext="xml")
        parsed = _parse_nl(raw, retrieved=stamp, vintage=vintage, source_url=request_url)
        if not parsed:
            raise ValueError("no selected Dutch Gazette records")
        events.extend(parsed)
    except (httpx.HTTPError, ValueError, ET.ParseError) as exc:
        unavailable.append(_http_error("policy_nl_koop", exc))

    for index, url in enumerate(KOREA_RELEASES, start=1):
        try:
            raw, stamp, request_url = fetch("policy_kr_motir", f"motir_{index}", url, ext="html")
            parsed = _parse_korea(raw, retrieved=stamp, vintage=vintage, link=request_url)
            if not parsed:
                raise ValueError("release did not contain a dated relevant title")
            events.extend(parsed)
        except (httpx.HTTPError, ValueError) as exc:
            unavailable.append(_http_error("policy_kr_motir", exc))

    # The Federal Register/BIS endpoint is attempted and reported when the
    # environment cannot establish the official TLS connection.  No mirrored
    # or search-result data is substituted.
    try:
        raw, stamp, request_url = fetch(
            "policy_us_bis_export_controls", "bis_semiconductor", FR_URL,
            params={"conditions[agencies][]": "industry-and-security-bureau",
                    "conditions[term]": "semiconductor", "conditions[type][]": "RULE",
                    "order": "newest", "per_page": 50},
        )
        payload = json.loads(raw.decode("utf-8"))
        for row in payload.get("results", []):
            date = str(row.get("publication_date", ""))
            link = str(row.get("html_url", ""))
            title = str(row.get("title", ""))
            if (re.fullmatch(r"\d{4}-\d{2}-\d{2}", date) and link.startswith("https://www.federalregister.gov/")
                    and any(term in title.lower() for term in ("semiconductor", "chip", "advanced computing", "export"))):
                document_id = str(row.get("document_number", ""))
                events.append(_event(date=date, title=title, link=link, source="policy_us_bis_export_controls",
                                     url=request_url, retrieved=stamp, vintage=vintage, jurisdiction="US",
                                     document_id=document_id, event_type="federal_export_control",
                                     tags=["semiconductors", "export-controls", "US"]))
    except (httpx.HTTPError, ValueError, json.JSONDecodeError) as exc:
        unavailable.append(_http_error("policy_us_bis_export_controls", exc))

    # Stable de-duplication by source document and publication date.
    deduped: dict[tuple[str, str, str], dict[str, Any]] = {}
    for event in events:
        key = (event["source"], event["document_id"], event["date"])
        deduped[key] = event
    output["policy"] = sorted(deduped.values(), key=lambda row: (row["date"], row["source"], row["document_id"]))
    output["unavailable"] = unavailable
    output["scope_note"] = _EMPTY_SCOPE
    if not output["policy"]:
        output["data_label"] = "UNAVAILABLE"
        if previous and previous["policy"]:
            # No current evidence. Leave the local pointer intact and let the caller retry.
            if own_client:
                http.close()
            return output
    if previous:
        retain_policy_history(output, previous)
    target = root / "policy" / f"{vintage}.json"
    _write_json_atomic(target, output)
    _write_json_atomic(root / "policy" / "manifest.json", {
        "vintage": vintage, "data_label": output["data_label"], "is_synthetic": False,
        "event_count": len(output["policy"]), "unavailable": unavailable,
    })
    pointer = root / "policy" / "active.txt"
    pointer.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False, dir=pointer.parent, prefix=".policy-pointer-") as handle:
        handle.write(target.name + "\n")
        pointer_temp = Path(handle.name)
    try:
        pointer_temp.replace(pointer)
    finally:
        pointer_temp.unlink(missing_ok=True)
    if own_client:
        http.close()
    return output
