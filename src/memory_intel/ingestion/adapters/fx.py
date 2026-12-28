"""FX reference-rate adapters for ECB Data Portal (EXR) and BIS (WS_XRU)."""

from __future__ import annotations

import csv
import io
import json
from typing import Any

from memory_intel.ingestion.base import BaseSourceAdapter, FetchResult, utc_now_rfc3339
from memory_intel.ingestion.errors import AdapterFetchError
from memory_intel.ingestion.xml_utils import safe_parse_xml


def _local_name(tag: str) -> str:
    """Strip XML namespace prefix from an ElementTree tag."""
    if "}" in tag:
        return tag.rsplit("}", 1)[1]
    return tag


def _parse_float(value: Any) -> float | None:
    if value is None:
        return None
    raw = str(value).strip()
    if not raw or raw in {".", "NaN", "NA"}:
        return None
    try:
        return float(raw)
    except ValueError:
        return None


class ECBFxAdapter(BaseSourceAdapter):
    """ECB Data Portal Euro Foreign Exchange Reference Rates (EXR) adapter.

    Supports both SDMX-CSV and SDMX-ML GenericData XML payloads.
    """

    source_id = "fx_ecb"
    default_min_interval_s = 1.0
    requires_api_key_env = None
    default_ext = "csv"
    base_url = "https://data-api.ecb.europa.eu/service/data/EXR"

    def build_request(
        self,
        *,
        freq: str = "M",
        currencies: tuple[str, ...] = ("USD",),
        start_period: str | None = None,
        end_period: str | None = None,
        fmt: str = "csvdata",
    ) -> tuple[str, dict[str, str], dict[str, str]]:
        curr_key = "+".join(c.upper() for c in currencies)
        url = f"{self.base_url}/{freq.upper()}.{curr_key}.EUR.SP00.A"
        params: dict[str, str] = {"format": fmt}
        if start_period:
            params["startPeriod"] = start_period
        if end_period:
            params["endPeriod"] = end_period
        if fmt == "csvdata":
            accept = "text/csv"
        elif fmt == "jsondata":
            accept = "application/json"
        else:
            accept = "application/xml"
        return url, params, {"Accept": accept}

    def fetch(
        self,
        vintage: str,
        *,
        freq: str = "M",
        currencies: tuple[str, ...] = ("USD",),
        start_period: str | None = None,
        end_period: str | None = None,
        fmt: str = "csvdata",
        **kwargs: Any,
    ) -> FetchResult:
        url, params, headers = self.build_request(
            freq=freq,
            currencies=currencies,
            start_period=start_period,
            end_period=end_period,
            fmt=fmt,
        )
        response = self._http_get(url, params=params, headers=headers)
        records = self.parse(response.content, content_type=response.headers.get("Content-Type"))
        return FetchResult(
            source_id=self.config.source_id,
            vintage=vintage,
            url=url,
            params=params,
            http_status=response.status_code,
            content_type=response.headers.get("Content-Type"),
            body=response.content,
            retrieved_at=utc_now_rfc3339(),
            is_synthetic=self.is_mocked_or_synthetic,
            records=records,
        )

    def parse(self, raw_bytes: bytes, **kwargs: Any) -> list[dict[str, Any]]:
        content_type = (kwargs.get("content_type") or "").lower()
        text = raw_bytes.decode("utf-8-sig").lstrip()
        if "json" in content_type or text.startswith("{"):
            return self._parse_sdmx_json(text)
        if "xml" in content_type or text.startswith("<"):
            return self._parse_sdmx_xml(text)
        return self._parse_sdmx_csv(text)

    def _parse_sdmx_json(self, text: str) -> list[dict[str, Any]]:
        payload = json.loads(text)
        if not isinstance(payload, dict):
            raise AdapterFetchError(self.config.source_id, "Unexpected ECB SDMX JSON root")
        datasets = payload.get("dataSets") or []
        structure = payload.get("structure") or {}
        dims = structure.get("dimensions") or {}
        series_dims = dims.get("series") or []
        obs_dims = dims.get("observation") or []
        if not datasets or not obs_dims:
            return []
        obs_values_meta = obs_dims[0].get("values") or []
        series_map = datasets[0].get("series") or {}
        records: list[dict[str, Any]] = []
        for series_key, series_obj in series_map.items():
            key_indices = [int(p) for p in series_key.split(":")]
            dim_lookup: dict[str, str] = {}
            for dim_pos, idx in enumerate(key_indices):
                if dim_pos < len(series_dims):
                    dim_id = series_dims[dim_pos].get("id", "")
                    vals = series_dims[dim_pos].get("values") or []
                    if 0 <= idx < len(vals):
                        dim_lookup[dim_id] = str(vals[idx].get("id", ""))
            currency = (dim_lookup.get("CURRENCY") or "").strip().upper()
            if not currency:
                continue
            observations = series_obj.get("observations") or {}
            for obs_idx_str, obs_arr in observations.items():
                obs_idx = int(obs_idx_str)
                if not (0 <= obs_idx < len(obs_values_meta)):
                    continue
                period = str(obs_values_meta[obs_idx].get("id", "")).strip()
                if not period:
                    continue
                rate = _parse_float(obs_arr[0] if isinstance(obs_arr, list) and obs_arr else None)
                records.append(
                    {
                        "source_id": self.config.source_id,
                        "freq": (dim_lookup.get("FREQ") or "M").strip().upper(),
                        "currency": currency,
                        "base_currency": (dim_lookup.get("CURRENCY_DENOM") or "EUR").strip().upper(),
                        "period": period,
                        "rate": rate,
                        "quote_unit": "currency_per_eur",
                    }
                )
        return records

    def _parse_sdmx_csv(self, text: str) -> list[dict[str, Any]]:
        reader = csv.DictReader(io.StringIO(text))
        records: list[dict[str, Any]] = []
        for row in reader:
            currency = row.get("CURRENCY") or row.get("currency")
            period = row.get("TIME_PERIOD") or row.get("time_period")
            rate = _parse_float(row.get("OBS_VALUE") or row.get("obs_value"))
            if not currency or not period:
                continue
            records.append(
                {
                    "source_id": self.config.source_id,
                    "freq": row.get("FREQ") or row.get("freq") or "M",
                    "currency": currency.strip().upper(),
                    "base_currency": (row.get("CURRENCY_DENOM") or "EUR").strip().upper(),
                    "period": period.strip(),
                    "rate": rate,
                    "quote_unit": "currency_per_eur",
                }
            )
        return records

    def _parse_sdmx_xml(self, text: str) -> list[dict[str, Any]]:
        root = safe_parse_xml(text, source_id=self.config.source_id, context="ECB SDMX XML")

        records: list[dict[str, Any]] = []
        for elem in root.iter():
            if _local_name(elem.tag) != "Series":
                continue
            series_keys: dict[str, str] = {}
            for child in elem:
                if _local_name(child.tag) == "SeriesKey":
                    for val in child:
                        if _local_name(val.tag) == "Value" and val.attrib.get("id"):
                            series_keys[val.attrib["id"]] = val.attrib.get("value", "")
            for child in elem:
                if _local_name(child.tag) != "Obs":
                    continue
                period = None
                obs_value = None
                for obs_child in child:
                    lname = _local_name(obs_child.tag)
                    if lname == "ObsDimension":
                        period = obs_child.attrib.get("value")
                    elif lname == "ObsValue":
                        obs_value = _parse_float(obs_child.attrib.get("value"))
                currency = series_keys.get("CURRENCY")
                if not currency or not period:
                    continue
                records.append(
                    {
                        "source_id": self.config.source_id,
                        "freq": series_keys.get("FREQ", "M"),
                        "currency": currency.upper(),
                        "base_currency": series_keys.get("CURRENCY_DENOM", "EUR").upper(),
                        "period": period,
                        "rate": obs_value,
                        "quote_unit": "currency_per_eur",
                    }
                )
        return records


class BISFxAdapter(BaseSourceAdapter):
    """BIS Bilateral Exchange Rates (WS_XRU) adapter supporting SDMX-CSV and SDMX-JSON."""

    source_id = "fx_bis"
    default_min_interval_s = 1.0
    requires_api_key_env = None
    default_ext = "csv"
    base_url = "https://stats.bis.org/api/v1/data/WS_XRU"

    def build_request(
        self,
        *,
        freq: str = "M",
        ref_area: str = "",
        currency: str = "",
        collection: str = "A",
        start_period: str | None = None,
        end_period: str | None = None,
        fmt: str = "csv",
    ) -> tuple[str, dict[str, str], dict[str, str]]:
        key = f"{freq.upper()}.{ref_area.upper()}.{currency.upper()}.{collection.upper()}"
        url = f"{self.base_url}/{key}"
        params: dict[str, str] = {"format": fmt}
        if start_period:
            params["startPeriod"] = start_period
        if end_period:
            params["endPeriod"] = end_period
        accept = "text/csv" if fmt == "csv" else "application/json"
        return url, params, {"Accept": accept}

    def fetch(
        self,
        vintage: str,
        *,
        freq: str = "M",
        ref_area: str = "",
        currency: str = "",
        collection: str = "A",
        start_period: str | None = None,
        end_period: str | None = None,
        fmt: str = "csv",
        **kwargs: Any,
    ) -> FetchResult:
        url, params, headers = self.build_request(
            freq=freq,
            ref_area=ref_area,
            currency=currency,
            collection=collection,
            start_period=start_period,
            end_period=end_period,
            fmt=fmt,
        )
        response = self._http_get(url, params=params, headers=headers)
        records = self.parse(response.content, content_type=response.headers.get("Content-Type"))
        return FetchResult(
            source_id=self.config.source_id,
            vintage=vintage,
            url=url,
            params=params,
            http_status=response.status_code,
            content_type=response.headers.get("Content-Type"),
            body=response.content,
            retrieved_at=utc_now_rfc3339(),
            is_synthetic=self.is_mocked_or_synthetic,
            records=records,
        )

    def parse(self, raw_bytes: bytes, **kwargs: Any) -> list[dict[str, Any]]:
        content_type = (kwargs.get("content_type") or "").lower()
        text = raw_bytes.decode("utf-8-sig").lstrip()
        if "json" in content_type or text.startswith("{"):
            return self._parse_sdmx_json(text)
        return self._parse_sdmx_csv(text)

    def _parse_sdmx_csv(self, text: str) -> list[dict[str, Any]]:
        reader = csv.DictReader(io.StringIO(text))
        records: list[dict[str, Any]] = []
        for row in reader:
            currency = row.get("CURRENCY") or row.get("currency")
            period = row.get("TIME_PERIOD") or row.get("time_period")
            rate = _parse_float(row.get("OBS_VALUE") or row.get("obs_value"))
            if not currency or not period:
                continue
            records.append(
                {
                    "source_id": self.config.source_id,
                    "freq": row.get("FREQ") or "M",
                    "ref_area": (row.get("REF_AREA") or "").strip().upper(),
                    "currency": currency.strip().upper(),
                    "base_currency": "USD",
                    "period": period.strip(),
                    "rate": rate,
                    "quote_unit": "native_per_usd",
                }
            )
        return records

    def _parse_sdmx_json(self, text: str) -> list[dict[str, Any]]:
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise AdapterFetchError(self.config.source_id, f"Invalid BIS SDMX JSON: {exc}") from exc
        data_sets = payload.get("dataSets") or []
        structure = payload.get("structure") or {}
        dims = structure.get("dimensions") or {}
        series_dims = dims.get("series") or []
        obs_dims = dims.get("observation") or []
        if not data_sets or not obs_dims:
            return []

        time_values = obs_dims[0].get("values", [])
        records: list[dict[str, Any]] = []
        for ds in data_sets:
            series_map = ds.get("series") or {}
            for series_key, series_obj in series_map.items():
                key_indices = [int(x) for x in series_key.split(":")]
                meta: dict[str, str] = {}
                for pos, dim_def in enumerate(series_dims):
                    if pos < len(key_indices):
                        vals = dim_def.get("values", [])
                        idx = key_indices[pos]
                        if idx < len(vals):
                            meta[dim_def.get("id", f"dim_{pos}")] = str(vals[idx].get("id", ""))
                for obs_idx_str, obs_arr in (series_obj.get("observations") or {}).items():
                    obs_idx = int(obs_idx_str)
                    period = (
                        str(time_values[obs_idx].get("id", ""))
                        if obs_idx < len(time_values)
                        else obs_idx_str
                    )
                    rate = _parse_float(obs_arr[0]) if obs_arr else None
                    records.append(
                        {
                            "source_id": self.config.source_id,
                            "freq": meta.get("FREQ", "M"),
                            "ref_area": meta.get("REF_AREA", ""),
                            "currency": meta.get("CURRENCY", ""),
                            "base_currency": "USD",
                            "period": period,
                            "rate": rate,
                            "quote_unit": "native_per_usd",
                        }
                    )
        return records


class CBCFxAdapter(BaseSourceAdapter):
    """Taiwan CBC monthly exchange rates, never the stale English file."""
    source_id = "fx_cbc_twd"
    base_url = "https://cpx.cbc.gov.tw/API/DataAPI/Get"
    default_ext = "json"
    default_min_interval_s = 1.0

    def fetch(self, vintage: str, **kwargs: Any) -> FetchResult:
        params = {"FileName": "BP01M01"}
        response = self._http_get(self.base_url, params=params)
        if response.status_code != 200:
            raise AdapterFetchError(self.source_id, "Expected HTTP 200")
        return FetchResult(self.source_id, vintage, self.base_url, params, 200,
                           response.headers.get("content-type"), response.content, utc_now_rfc3339(),
                           self.is_mocked_or_synthetic, self.parse(response.content, vintage=vintage))

    def parse(self, raw_bytes: bytes, **kwargs: Any) -> list[dict[str, Any]]:
        import math
        import re

        def arrays(obj):
            if isinstance(obj, dict):
                for value in obj.values():
                    yield from arrays(value)
            elif isinstance(obj, list):
                if len(obj) >= 15 and re.fullmatch(r"[0-9]{4}M(0[1-9]|1[0-2])", str(obj[0])):
                    yield obj
                else:
                    for value in obj:
                        yield from arrays(value)

        rates = []
        for row in arrays(json.loads(raw_bytes.decode("utf-8-sig"))):
            for idx, currency in {1:"TWD", 2:"JPY", 3:"SGD", 4:"HKD", 5:"KRW", 8:"CNY", 14:"EUR"}.items():
                value = _parse_float(row[idx])
                if value and math.isfinite(value) and value > 0:
                    rates.append(dict(currency=currency, period_key=row[0].replace("M", "-"), frequency="M",
                                      usd_per_native=value if idx == 14 else 1 / value,
                                      fx_source="CBC_TW", publication_date=None, vintage_id=kwargs.get("vintage"),
                                      is_synthetic=self.is_mocked_or_synthetic, notes="CBC BP01M01 monthly average"))
        if not rates:
            raise AdapterFetchError(self.source_id, "Unrecognized CBC BP01M01 payload")
        return rates
