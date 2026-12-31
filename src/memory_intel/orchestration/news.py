"""Citation-only industry news and geographically screened public hazards."""

import os
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import yaml

from memory_intel.ingestion.errors import AdapterFetchError
from memory_intel.ingestion.registry import build_default_registry

TOPICS = {
    "HBM": "hbm|high bandwidth memory",
    "DRAM": "dram",
    "NAND": "nand",
    "export_control": "export control|sanction",
    "pricing": "price|pricing",
    "inventory": "inventor",
    "outage": "outage|shutdown",
    "fab_expansion": "fab|expansion",
    "earnings": "earnings|results",
}
ENTITIES = {
    "MU": "micron",
    "SNDK": "sandisk",
    "WDC": "western digital",
    "Samsung": "samsung",
    "SK hynix": "hynix",
    "Kioxia": "kioxia",
}


def citations(articles):
    seen = set()
    for source, article in articles:
        title = (article.get("title") or article.get("headline") or "").strip()
        link = (article.get("url") or "").strip()
        parsed = urlsplit(link)
        if not title or parsed.scheme != "https" or not parsed.hostname or parsed.username:
            continue
        if any(
            os.getenv(k + "_API_KEY") and os.environ[k + "_API_KEY"] in title + link
            for k in ("FINNHUB", "GNEWS", "MARKETAUX")
        ):
            continue
        keys = {parsed.netloc + parsed.path, " ".join(title.casefold().split())}
        entities = [k for k, v in ENTITIES.items() if v in title.lower()]
        topics = [k for k, v in TOPICS.items() if re.search(v, title, re.I)]
        if keys & seen or not (entities or set(topics) & {"HBM", "DRAM", "NAND"}):
            continue
        seen.update(keys)
        stamp = article.get("published_at") or article.get("publishedAt") or ""
        if article.get("datetime"):
            stamp = datetime.fromtimestamp(article["datetime"], UTC).isoformat()
        yield dict(
            source=source, title=title, link=link, date=stamp[:10], topics=topics, entities=entities
        )


def refresh_signals(client, output):
    today = datetime.now(UTC).date()
    start = (today - timedelta(days=7)).isoformat()
    articles, hazards = [], []
    providers = [
        (
            "FINNHUB",
            "https://finnhub.io/api/v1/company-news",
            "token",
            {"symbol": "MU", "from": start, "to": today.isoformat()},
            None,
        ),
        (
            "MARKETAUX",
            "https://api.marketaux.com/v1/news/all",
            "api_token",
            {"symbols": "MU,SNDK,WDC", "language": "en"},
            "data",
        ),
        (
            "GNEWS",
            "https://gnews.io/api/v4/search",
            "apikey",
            {"q": "DRAM OR NAND OR HBM", "lang": "en"},
            "articles",
        ),
    ]
    for provider, url, key, params, field in providers:
        token = os.getenv(provider + "_API_KEY")
        if not token:
            output["unavailable"].append([provider, "missing_key"])
            continue
        try:
            payload = client.get(url, params={**params, key: token}).raise_for_status().json()
            articles.extend((provider, a) for a in (payload[field] if field else payload))
        except (httpx.HTTPError, KeyError, ValueError, TypeError):
            output["unavailable"].append([provider, "request_failed"])
    output["news"] = sorted(citations(articles), key=lambda a: a["date"], reverse=True)
    registry = build_default_registry()
    path = Path(__file__).resolve().parents[3] / "config/supply_chain/fab_clusters.yaml"
    for site in yaml.safe_load(path.read_text(encoding="utf8"))["clusters"]:
        bbox = tuple(site["bbox"][k] for k in ("min_lat", "max_lat", "min_lon", "max_lon"))
        for source, args in [
            ("policy_usgs_seismic_risk", dict(start_time=start, bbox=bbox)),
            ("policy_open_meteo_risk", dict(latitude=site["lat"], longitude=site["lon"])),
        ]:
            adapter = registry.create_adapter(source)
            if adapter.config.is_blocked:
                output["unavailable"].append([source, "blocked"])
                continue
            url, params, headers = adapter.build_request(**args)
            try:
                response = client.get(url, params=params, headers=headers, timeout=12).raise_for_status()
                for row in adapter.parse(response.content):
                    # Screening thresholds only. No inference of damage or lost production.
                    if row.get("time_ms") and (row.get("magnitude") or 0) >= 4.5:
                        hazards.append(
                            dict(
                                cluster=site["name"],
                                source=source,
                                link=row["url"],
                                date=datetime.fromtimestamp(row["time_ms"] / 1000, UTC)
                                .date()
                                .isoformat(),
                                metric="M",
                                value=row["magnitude"],
                            )
                        )
                    for field, limit, unit in [
                        ("precipitation_sum", 100, "mm"),
                        ("wind_speed_10m_max", 90, "km/h"),
                    ]:
                        if row.get(field + "_unit") == unit and (row.get(field) or 0) >= limit:
                            hazards.append(
                                dict(
                                    cluster=site["name"],
                                    source=source,
                                    link=str(response.url),
                                    date=row["date"],
                                    metric=unit,
                                    value=row[field],
                                )
                            )
            except (ValueError, KeyError, RuntimeError, AdapterFetchError, httpx.HTTPError):
                output["unavailable"].append([source, site["cluster_id"]])
    output["hazards"] = sorted(hazards, key=lambda a: a["date"], reverse=True)
