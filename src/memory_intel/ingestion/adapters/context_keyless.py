"""Read-only adapters for the 8 keyless candidate context/FX/macro/policy/filings sources.

All adapters inherit from ``BaseSourceAdapter`` so Gate-1 guards fail closed on
live network requests while ``config/app.yaml`` keeps ``gate_1_approved: false``
and ``live_ingestion_enabled: false``. Offline tests pass ``httpx.MockTransport``
or call ``parse`` / ``parse_response`` directly.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from memory_intel.ingestion.base import BaseSourceAdapter, FetchResult, utc_now_rfc3339
from memory_intel.ingestion.errors import AdapterFetchError


def _load_json(raw_bytes: bytes, source_id: str) -> Any:
    try:
        return json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AdapterFetchError(source_id, f"Invalid JSON payload: {exc}") from exc


def _to_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text or text in {"-", ".", "NA", "N/A", "NaN", "null"}:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _build_fetch_result(
    adapter: BaseSourceAdapter,
    *,
    vintage: str,
    url: str,
    params: dict[str, Any],
    response: Any,
    records: list[dict[str, Any]],
) -> FetchResult:
    return FetchResult(
        source_id=adapter.source_id,
        vintage=vintage,
        url=url,
        params=params,
        http_status=response.status_code,
        content_type=response.headers.get("content-type"),
        body=response.content,
        retrieved_at=utc_now_rfc3339(),
        is_synthetic=adapter.is_mocked_or_synthetic,
        records=records,
    )


class BOJFxAdapter(BaseSourceAdapter):
    """Bank of Japan Time-Series Data Search API v1 (keyless JSON)."""

    source_id = "fx_boj"
    default_min_interval_s = 1.0
    requires_api_key_env = None
    default_ext = "json"
    base_url = "https://www.stat-search.boj.or.jp/api/v1/getDataCode"

    def build_request(
        self,
        *,
        db: str = "FM08",
        code: str = "FXERM07",
        start_date: str | None = None,
        end_date: str | None = None,
        lang: str = "en",
    ) -> tuple[str, dict[str, Any], dict[str, str]]:
        params: dict[str, Any] = {
            "format": "json",
            "lang": lang,
            "db": db,
            "code": code,
        }
        if start_date:
            params["startDate"] = start_date
        if end_date:
            params["endDate"] = end_date
        return self.base_url, params, {"Accept": "application/json"}

    def parse_response(self, payload: Any, **kwargs: Any) -> list[dict[str, Any]]:
        if not isinstance(payload, Mapping):
            return []
        result_set = payload.get("RESULTSET")
        if not isinstance(result_set, list):
            return []
        records: list[dict[str, Any]] = []
        for series in result_set:
            if not isinstance(series, Mapping):
                continue
            series_code = str(series.get("SERIES_CODE") or "").strip()
            name = series.get("NAME_OF_TIME_SERIES_J") or series.get("NAME_OF_TIME_SERIES") or series.get("NAME_OF_TIME_SERIES_E")
            unit = series.get("UNIT_E") or series.get("UNIT")
            freq = series.get("FREQUENCY")
            values_block = series.get("VALUES")
            if not isinstance(values_block, Mapping):
                continue
            dates = values_block.get("SURVEY_DATES") or []
            values = values_block.get("VALUES") or []
            for dt, raw_val in zip(dates, values, strict=False):
                records.append(
                    {
                        "source_id": self.source_id,
                        "series_code": series_code,
                        "series_name": name,
                        "period": str(dt),
                        "frequency": freq,
                        "unit": unit,
                        "value": _to_float(raw_val),
                        "raw_value": raw_val,
                    }
                )
        return records

    def parse(self, raw_bytes: bytes, **kwargs: Any) -> list[dict[str, Any]]:
        return self.parse_response(_load_json(raw_bytes, self.source_id), **kwargs)

    def fetch(
        self,
        vintage: str,
        *,
        db: str = "FM08",
        code: str = "FXERM07",
        start_date: str | None = None,
        end_date: str | None = None,
        lang: str = "en",
        **kwargs: Any,
    ) -> FetchResult:
        url, params, headers = self.build_request(
            db=db, code=code, start_date=start_date, end_date=end_date, lang=lang
        )
        response = self._http_get(url, params=params, headers=headers)
        records = self.parse(response.content)
        return _build_fetch_result(self, vintage=vintage, url=url, params=params, response=response, records=records)


class OpenDOSMMacroAdapter(BaseSourceAdapter):
    """Department of Statistics Malaysia (DOSM) OpenDOSM Data Catalogue API (keyless)."""

    source_id = "macro_my_opendosm"
    default_min_interval_s = 1.0
    requires_api_key_env = None
    default_ext = "json"
    base_url = "https://api.data.gov.my/data-catalogue"

    def build_request(
        self,
        *,
        dataset_id: str = "ipi",
        limit: int | None = None,
    ) -> tuple[str, dict[str, Any], dict[str, str]]:
        params: dict[str, Any] = {"id": dataset_id}
        if limit is not None:
            params["limit"] = int(limit)
        return self.base_url, params, {"Accept": "application/json"}

    def parse_response(self, payload: Any, *, dataset_id: str = "ipi", **kwargs: Any) -> list[dict[str, Any]]:
        rows: list[Any]
        if isinstance(payload, list):
            rows = payload
        elif isinstance(payload, Mapping) and isinstance(payload.get("data"), list):
            rows = payload["data"]
        else:
            return []
        records: list[dict[str, Any]] = []
        for row in rows:
            if not isinstance(row, Mapping):
                continue
            item = dict(row)
            item["source_id"] = self.source_id
            item["dataset_id"] = dataset_id
            if "index" in item:
                item["index_value"] = _to_float(item.get("index"))
            if "period" not in item and item.get("date") is not None:
                item["period"] = str(item["date"])
            records.append(item)
        return records

    def parse(self, raw_bytes: bytes, **kwargs: Any) -> list[dict[str, Any]]:
        return self.parse_response(_load_json(raw_bytes, self.source_id), **kwargs)

    def fetch(
        self,
        vintage: str,
        *,
        dataset_id: str = "ipi",
        limit: int | None = None,
        **kwargs: Any,
    ) -> FetchResult:
        url, params, headers = self.build_request(dataset_id=dataset_id, limit=limit)
        response = self._http_get(url, params=params, headers=headers)
        records = self.parse(response.content, dataset_id=dataset_id)
        return _build_fetch_result(self, vintage=vintage, url=url, params=params, response=response, records=records)


class CBSStatLineAdapter(BaseSourceAdapter):
    """Statistics Netherlands (CBS) StatLine Open Data OData API (keyless)."""

    source_id = "macro_nl_cbs"
    default_min_interval_s = 1.0
    requires_api_key_env = None
    default_ext = "json"
    catalog_url = "https://opendata.cbs.nl/ODataCatalog/Tables"
    odata_base_url = "https://opendata.cbs.nl/ODataApi/odata"

    def build_request(
        self,
        *,
        table_id: str | None = None,
        entity_set: str = "TypedDataSet",
        top: int | None = None,
    ) -> tuple[str, dict[str, Any], dict[str, str]]:
        if table_id:
            url = f"{self.odata_base_url}/{table_id}/{entity_set}"
        else:
            url = self.catalog_url
        params: dict[str, Any] = {"$format": "json"}
        if top is not None:
            params["$top"] = int(top)
        return url, params, {"Accept": "application/json"}

    def parse_response(self, payload: Any, *, table_id: str | None = None, **kwargs: Any) -> list[dict[str, Any]]:
        if not isinstance(payload, Mapping):
            return []
        values = payload.get("value")
        if not isinstance(values, list):
            return []
        records: list[dict[str, Any]] = []
        for entry in values:
            if not isinstance(entry, Mapping):
                continue
            item = dict(entry)
            item["source_id"] = self.source_id
            if table_id:
                item["table_id"] = table_id
            elif entry.get("Identifier"):
                item["table_id"] = str(entry["Identifier"])
            records.append(item)
        return records

    def parse(self, raw_bytes: bytes, **kwargs: Any) -> list[dict[str, Any]]:
        return self.parse_response(_load_json(raw_bytes, self.source_id), **kwargs)

    def fetch(
        self,
        vintage: str,
        *,
        table_id: str | None = None,
        entity_set: str = "TypedDataSet",
        top: int | None = None,
        **kwargs: Any,
    ) -> FetchResult:
        url, params, headers = self.build_request(table_id=table_id, entity_set=entity_set, top=top)
        response = self._http_get(url, params=params, headers=headers)
        records = self.parse(response.content, table_id=table_id)
        return _build_fetch_result(self, vintage=vintage, url=url, params=params, response=response, records=records)


class UKHMRCTariffAdapter(BaseSourceAdapter):
    """UK HMRC Integrated Online Tariff API v2 (keyless JSON:API)."""

    source_id = "policy_uk_hmrc_tariff"
    default_min_interval_s = 1.0
    requires_api_key_env = None
    default_ext = "json"
    base_url = "https://www.trade-tariff.service.gov.uk/api/v2"

    def build_request(
        self,
        *,
        heading: str = "8542",
    ) -> tuple[str, dict[str, Any], dict[str, str]]:
        cleaned = str(heading).strip()
        if not cleaned.isdigit() or len(cleaned) < 4:
            raise ValueError(f"Invalid UK tariff heading: {heading!r}")
        url = f"{self.base_url}/headings/{cleaned}"
        return url, {}, {"Accept": "application/json"}

    def parse_response(self, payload: Any, **kwargs: Any) -> list[dict[str, Any]]:
        if not isinstance(payload, Mapping):
            return []
        data = payload.get("data")
        heading_id = None
        if isinstance(data, Mapping):
            attrs = data.get("attributes") or {}
            heading_id = attrs.get("goods_nomenclature_item_id") or data.get("id")
        included = payload.get("included")
        if not isinstance(included, list):
            return []
        records: list[dict[str, Any]] = []
        for entry in included:
            if not isinstance(entry, Mapping):
                continue
            entry_type = entry.get("type")
            if entry_type not in {"commodity", "subheading", "measure"}:
                continue
            attrs = entry.get("attributes") if isinstance(entry.get("attributes"), Mapping) else {}
            records.append(
                {
                    "source_id": self.source_id,
                    "record_type": entry_type,
                    "record_id": entry.get("id"),
                    "heading": heading_id,
                    "goods_nomenclature_item_id": attrs.get("goods_nomenclature_item_id"),
                    "description": attrs.get("formatted_description") or attrs.get("description"),
                    "declarable": attrs.get("declarable"),
                    "validity_start_date": attrs.get("validity_start_date") or attrs.get("effective_start_date"),
                    "validity_end_date": attrs.get("validity_end_date") or attrs.get("effective_end_date"),
                    "duty_expression": attrs.get("duty_expression"),
                }
            )
        return records

    def parse(self, raw_bytes: bytes, **kwargs: Any) -> list[dict[str, Any]]:
        return self.parse_response(_load_json(raw_bytes, self.source_id), **kwargs)

    def fetch(
        self,
        vintage: str,
        *,
        heading: str = "8542",
        **kwargs: Any,
    ) -> FetchResult:
        url, params, headers = self.build_request(heading=heading)
        response = self._http_get(url, params=params, headers=headers)
        records = self.parse(response.content)
        return _build_fetch_result(self, vintage=vintage, url=url, params=params, response=response, records=records)


class StatCanMacroAdapter(BaseSourceAdapter):
    """Statistics Canada Web Data Service (WDS) REST API (keyless JSON)."""

    source_id = "macro_ca_statcan"
    default_min_interval_s = 1.0
    requires_api_key_env = None
    default_ext = "json"
    base_url = "https://www150.statcan.gc.ca/t1/wds/rest"

    def build_request(
        self,
        *,
        endpoint: str = "getAllCubesListLite",
    ) -> tuple[str, dict[str, Any], dict[str, str]]:
        cleaned = endpoint.strip().lstrip("/")
        if ".." in cleaned:
            raise ValueError(f"Invalid StatCan endpoint: {endpoint!r}")
        url = f"{self.base_url}/{cleaned}"
        return url, {}, {"Accept": "application/json"}

    def parse_response(self, payload: Any, **kwargs: Any) -> list[dict[str, Any]]:
        if not isinstance(payload, list):
            return []
        records: list[dict[str, Any]] = []
        for entry in payload:
            if not isinstance(entry, Mapping):
                continue
            # Vector data response format: {"status": "SUCCESS", "object": {"vectorId": ..., "vectorDataPoint": [...]}}
            obj = entry.get("object")
            if isinstance(obj, Mapping) and isinstance(obj.get("vectorDataPoint"), list):
                vector_id = obj.get("vectorId")
                product_id = obj.get("productId")
                for pt in obj["vectorDataPoint"]:
                    if not isinstance(pt, Mapping):
                        continue
                    records.append(
                        {
                            "source_id": self.source_id,
                            "product_id": product_id,
                            "vector_id": vector_id,
                            "period": pt.get("refPer"),
                            "value": _to_float(pt.get("value")),
                            "release_time": pt.get("releaseTime"),
                            "decimals": pt.get("decimals"),
                        }
                    )
            else:
                records.append(
                    {
                        "source_id": self.source_id,
                        "product_id": entry.get("productId"),
                        "cansim_id": entry.get("cansimId"),
                        "title_en": entry.get("cubeTitleEn"),
                        "title_fr": entry.get("cubeTitleFr"),
                        "start_date": entry.get("cubeStartDate"),
                        "end_date": entry.get("cubeEndDate"),
                        "release_time": entry.get("releaseTime"),
                    }
                )
        return records

    def parse(self, raw_bytes: bytes, **kwargs: Any) -> list[dict[str, Any]]:
        return self.parse_response(_load_json(raw_bytes, self.source_id), **kwargs)

    def fetch(
        self,
        vintage: str,
        *,
        endpoint: str = "getAllCubesListLite",
        **kwargs: Any,
    ) -> FetchResult:
        url, params, headers = self.build_request(endpoint=endpoint)
        response = self._http_get(url, params=params, headers=headers)
        records = self.parse(response.content)
        return _build_fetch_result(self, vintage=vintage, url=url, params=params, response=response, records=records)


class USGSSeismicRiskAdapter(BaseSourceAdapter):
    """USGS Earthquake Hazards Program FDSNWS Event API (GeoJSON, keyless)."""

    source_id = "policy_usgs_seismic_risk"
    default_min_interval_s = 1.0
    requires_api_key_env = None
    default_ext = "json"
    base_url = "https://earthquake.usgs.gov/fdsnws/event/1/query"

    def build_request(
        self,
        *,
        start_time: str | None = None,
        end_time: str | None = None,
        min_magnitude: float | None = 4.5,
        bbox: tuple[float, float, float, float] | None = None,
        limit: int | None = 100,
    ) -> tuple[str, dict[str, Any], dict[str, str]]:
        params: dict[str, Any] = {"format": "geojson"}
        if start_time:
            params["starttime"] = start_time
        if end_time:
            params["endtime"] = end_time
        if min_magnitude is not None:
            params["minmagnitude"] = float(min_magnitude)
        if bbox is not None:
            min_lat, max_lat, min_lon, max_lon = bbox
            params.update(
                {
                    "minlatitude": min_lat,
                    "maxlatitude": max_lat,
                    "minlongitude": min_lon,
                    "maxlongitude": max_lon,
                }
            )
        if limit is not None:
            params["limit"] = int(limit)
        return self.base_url, params, {"Accept": "application/json"}

    def parse_response(self, payload: Any, **kwargs: Any) -> list[dict[str, Any]]:
        if not isinstance(payload, Mapping):
            return []
        features = payload.get("features")
        if not isinstance(features, list):
            return []
        records: list[dict[str, Any]] = []
        for feat in features:
            if not isinstance(feat, Mapping):
                continue
            props = feat.get("properties") if isinstance(feat.get("properties"), Mapping) else {}
            geom = feat.get("geometry") if isinstance(feat.get("geometry"), Mapping) else {}
            coords = geom.get("coordinates") if isinstance(geom.get("coordinates"), list) else []
            lon = _to_float(coords[0]) if len(coords) >= 1 else None
            lat = _to_float(coords[1]) if len(coords) >= 2 else None
            depth_km = _to_float(coords[2]) if len(coords) >= 3 else None
            records.append(
                {
                    "source_id": self.source_id,
                    "event_id": feat.get("id"),
                    "magnitude": _to_float(props.get("mag")),
                    "mag_type": props.get("magType"),
                    "place": props.get("place"),
                    "time_ms": props.get("time"),
                    "updated_ms": props.get("updated"),
                    "longitude": lon,
                    "latitude": lat,
                    "depth_km": depth_km,
                    "alert": props.get("alert"),
                    "tsunami": props.get("tsunami"),
                    "url": props.get("url"),
                }
            )
        return records

    def parse(self, raw_bytes: bytes, **kwargs: Any) -> list[dict[str, Any]]:
        return self.parse_response(_load_json(raw_bytes, self.source_id), **kwargs)

    def fetch(
        self,
        vintage: str,
        *,
        start_time: str | None = None,
        end_time: str | None = None,
        min_magnitude: float | None = 4.5,
        bbox: tuple[float, float, float, float] | None = None,
        limit: int | None = 100,
        **kwargs: Any,
    ) -> FetchResult:
        url, params, headers = self.build_request(
            start_time=start_time,
            end_time=end_time,
            min_magnitude=min_magnitude,
            bbox=bbox,
            limit=limit,
        )
        response = self._http_get(url, params=params, headers=headers)
        records = self.parse(response.content)
        return _build_fetch_result(self, vintage=vintage, url=url, params=params, response=response, records=records)


class GLEIFLeiAdapter(BaseSourceAdapter):
    """GLEIF Global LEI Index API v1 (CC0, keyless JSON:API)."""

    source_id = "filings_gleif_lei"
    default_min_interval_s = 1.0
    requires_api_key_env = None
    default_ext = "json"
    base_url = "https://api.gleif.org/api/v1/lei-records"

    def build_request(
        self,
        *,
        lei: str | None = None,
        name_query: str | None = None,
        page_size: int | None = 20,
    ) -> tuple[str, dict[str, Any], dict[str, str]]:
        params: dict[str, Any] = {}
        if lei:
            cleaned = lei.strip().upper()
            url = f"{self.base_url}/{cleaned}"
        else:
            url = self.base_url
            if name_query:
                params["filter[entity.legalName]"] = name_query
            if page_size is not None:
                params["page[size]"] = int(page_size)
        return url, params, {"Accept": "application/vnd.api+json"}

    def parse_response(self, payload: Any, **kwargs: Any) -> list[dict[str, Any]]:
        if not isinstance(payload, Mapping):
            return []
        data = payload.get("data")
        items: list[Any]
        if isinstance(data, list):
            items = data
        elif isinstance(data, Mapping):
            items = [data]
        else:
            return []
        records: list[dict[str, Any]] = []
        for item in items:
            if not isinstance(item, Mapping):
                continue
            attrs = item.get("attributes") if isinstance(item.get("attributes"), Mapping) else {}
            entity = attrs.get("entity") if isinstance(attrs.get("entity"), Mapping) else {}
            legal_name_obj = entity.get("legalName") if isinstance(entity.get("legalName"), Mapping) else {}
            legal_addr = entity.get("legalAddress") if isinstance(entity.get("legalAddress"), Mapping) else {}
            registration = attrs.get("registration") if isinstance(attrs.get("registration"), Mapping) else {}
            rels = item.get("relationships") if isinstance(item.get("relationships"), Mapping) else {}
            direct_parent = rels.get("direct-parent", {}).get("links", {}).get("related") if isinstance(rels.get("direct-parent"), Mapping) else None
            ultimate_parent = rels.get("ultimate-parent", {}).get("links", {}).get("related") if isinstance(rels.get("ultimate-parent"), Mapping) else None
            records.append(
                {
                    "source_id": self.source_id,
                    "lei": attrs.get("lei") or item.get("id"),
                    "legal_name": legal_name_obj.get("name"),
                    "jurisdiction": entity.get("jurisdiction"),
                    "entity_status": entity.get("status"),
                    "registration_status": registration.get("status"),
                    "country": legal_addr.get("country"),
                    "city": legal_addr.get("city"),
                    "bic": attrs.get("bic"),
                    "direct_parent_url": direct_parent,
                    "ultimate_parent_url": ultimate_parent,
                }
            )
        return records

    def parse(self, raw_bytes: bytes, **kwargs: Any) -> list[dict[str, Any]]:
        return self.parse_response(_load_json(raw_bytes, self.source_id), **kwargs)

    def fetch(
        self,
        vintage: str,
        *,
        lei: str | None = None,
        name_query: str | None = None,
        page_size: int | None = 20,
        **kwargs: Any,
    ) -> FetchResult:
        url, params, headers = self.build_request(lei=lei, name_query=name_query, page_size=page_size)
        response = self._http_get(url, params=params, headers=headers)
        records = self.parse(response.content)
        return _build_fetch_result(self, vintage=vintage, url=url, params=params, response=response, records=records)


class OpenMeteoRiskAdapter(BaseSourceAdapter):
    """Open-Meteo Weather & Historical Climate API (non-commercial, keyless)."""

    source_id = "policy_open_meteo_risk"
    default_min_interval_s = 1.0
    requires_api_key_env = None
    default_ext = "json"
    forecast_url = "https://api.open-meteo.com/v1/forecast"
    archive_url = "https://archive-api.open-meteo.com/v1/archive"

    def build_request(
        self,
        *,
        latitude: float = 24.78,
        longitude: float = 121.00,
        daily: tuple[str, ...] = (
            "temperature_2m_max",
            "temperature_2m_min",
            "precipitation_sum",
            "wind_speed_10m_max",
        ),
        start_date: str | None = None,
        end_date: str | None = None,
        archive: bool = False,
        timezone: str = "UTC",
    ) -> tuple[str, dict[str, Any], dict[str, str]]:
        url = self.archive_url if archive else self.forecast_url
        params: dict[str, Any] = {
            "latitude": latitude,
            "longitude": longitude,
            "daily": ",".join(daily),
            "timezone": timezone,
        }
        if start_date:
            params["start_date"] = start_date
        if end_date:
            params["end_date"] = end_date
        return url, params, {"Accept": "application/json"}

    def parse_response(self, payload: Any, **kwargs: Any) -> list[dict[str, Any]]:
        if not isinstance(payload, Mapping):
            return []
        daily = payload.get("daily")
        if not isinstance(daily, Mapping):
            return []
        times = daily.get("time")
        if not isinstance(times, list):
            return []
        units = payload.get("daily_units") if isinstance(payload.get("daily_units"), Mapping) else {}
        metric_keys = [k for k in daily if k != "time" and isinstance(daily[k], list)]
        lat = _to_float(payload.get("latitude"))
        lon = _to_float(payload.get("longitude"))
        tz = payload.get("timezone")
        records: list[dict[str, Any]] = []
        for idx, day in enumerate(times):
            row: dict[str, Any] = {
                "source_id": self.source_id,
                "latitude": lat,
                "longitude": lon,
                "timezone": tz,
                "date": str(day),
            }
            for key in metric_keys:
                series = daily[key]
                raw_val = series[idx] if idx < len(series) else None
                row[key] = _to_float(raw_val)
                if key in units:
                    row[f"{key}_unit"] = units[key]
            records.append(row)
        return records

    def parse(self, raw_bytes: bytes, **kwargs: Any) -> list[dict[str, Any]]:
        return self.parse_response(_load_json(raw_bytes, self.source_id), **kwargs)

    def fetch(
        self,
        vintage: str,
        *,
        latitude: float = 24.78,
        longitude: float = 121.00,
        daily: tuple[str, ...] = (
            "temperature_2m_max",
            "temperature_2m_min",
            "precipitation_sum",
            "wind_speed_10m_max",
        ),
        start_date: str | None = None,
        end_date: str | None = None,
        archive: bool = False,
        timezone: str = "UTC",
        **kwargs: Any,
    ) -> FetchResult:
        url, params, headers = self.build_request(
            latitude=latitude,
            longitude=longitude,
            daily=daily,
            start_date=start_date,
            end_date=end_date,
            archive=archive,
            timezone=timezone,
        )
        response = self._http_get(url, params=params, headers=headers)
        records = self.parse(response.content)
        return _build_fetch_result(self, vintage=vintage, url=url, params=params, response=response, records=records)
