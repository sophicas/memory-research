"""Trade data source adapters (UN Comtrade, US Census, Eurostat Comext, and national stubs)."""

from __future__ import annotations

import csv
import io
import json
from typing import Any

from memory_intel.ingestion.base import BaseSourceAdapter, FetchResult, utc_now_rfc3339
from memory_intel.ingestion.errors import AdapterFetchError, BlockedSourceError


def _parse_json_bytes(source_id: str, raw_bytes: bytes) -> Any:
    try:
        return json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AdapterFetchError(source_id, f"Invalid JSON payload: {exc}") from exc


def _parse_csv_bytes(raw_bytes: bytes) -> list[dict[str, Any]]:
    text = raw_bytes.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    return [dict(row) for row in reader]


class UNComtradeAdapter(BaseSourceAdapter):
    """UN Comtrade v1 API adapter (HS 2022 baseline, optional subscription key)."""

    source_id = "trade_un_comtrade"
    default_min_interval_s = 1.0
    requires_api_key_env = "UN_COMTRADE_API_KEY"
    default_ext = "json"
    base_url = "https://comtradeapi.un.org/data/v1/get/C"
    preview_url = "https://comtradeapi.un.org/public/v1/preview/C"

    def build_request(
        self,
        *,
        freq: str = "M",
        cl_code: str = "HS",
        reporter_code: str | None = None,
        partner_code: str | None = None,
        cmd_code: str = "854232",
        flow_code: str | None = None,
        period: str | None = None,
        use_preview: bool = False,
    ) -> tuple[str, dict[str, str], dict[str, str]]:
        """Build URL, query params, and headers for UN Comtrade v1 API."""
        root = self.preview_url if use_preview else self.base_url
        url = f"{root}/{freq.upper()}/{cl_code.upper()}"
        params: dict[str, str] = {"cmdCode": cmd_code}
        if reporter_code is not None:
            params["reporterCode"] = str(reporter_code)
        if partner_code is not None:
            params["partnerCode"] = str(partner_code)
        if flow_code is not None:
            params["flowCode"] = str(flow_code)
        if period is not None:
            params["period"] = str(period)

        headers: dict[str, str] = {"Accept": "application/json"}
        api_key = self._get_env("UN_COMTRADE_API_KEY")
        if api_key:
            headers["Ocp-Apim-Subscription-Key"] = api_key
        return url, params, headers

    def fetch(
        self,
        vintage: str,
        *,
        freq: str = "M",
        cl_code: str = "HS",
        reporter_code: str | None = None,
        partner_code: str | None = None,
        cmd_code: str = "854232",
        flow_code: str | None = None,
        period: str | None = None,
        use_preview: bool = False,
        **kwargs: Any,
    ) -> FetchResult:
        url, params, headers = self.build_request(
            freq=freq,
            cl_code=cl_code,
            reporter_code=reporter_code,
            partner_code=partner_code,
            cmd_code=cmd_code,
            flow_code=flow_code,
            period=period,
            use_preview=use_preview,
        )
        if not use_preview and not self.is_mocked_or_synthetic:
            self._require_env_var(
                "UN_COMTRADE_API_KEY",
                "UN Comtrade v1 subscription endpoint requires UN_COMTRADE_API_KEY",
            )
        response = self._http_get(url, params=params, headers=headers)
        records = self.parse(response.content)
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
        payload = _parse_json_bytes(self.config.source_id, raw_bytes)
        if not isinstance(payload, dict):
            raise AdapterFetchError(self.config.source_id, "Expected JSON object response")
        if payload.get("error"):
            raise AdapterFetchError(self.config.source_id, f"API error: {payload['error']}")
        rows = payload.get("data", [])
        if not isinstance(rows, list):
            raise AdapterFetchError(self.config.source_id, "Expected 'data' array in response")
        parsed: list[dict[str, Any]] = []
        for item in rows:
            if not isinstance(item, dict):
                continue
            parsed.append(
                {
                    "source_id": self.config.source_id,
                    "period": item.get("period"),
                    "reporter_code": item.get("reporterCode"),
                    "reporter_iso": item.get("reporterISO"),
                    "partner_code": item.get("partnerCode"),
                    "partner_iso": item.get("partnerISO"),
                    "flow_code": item.get("flowCode"),
                    "cmd_code": item.get("cmdCode"),
                    "classification_code": item.get("classificationCode"),
                    "customs_code": item.get("customsCode"),
                    "primary_value": item.get("primaryValue"),
                    "cif_value": item.get("cifvalue"),
                    "fob_value": item.get("fobvalue"),
                    "net_weight_kg": item.get("netWgt"),
                    "qty": item.get("qty"),
                    "qty_unit_code": item.get("qtyUnitCode"),
                    "is_aggregate": item.get("isAggregate"),
                }
            )
        return parsed


class USCensusAdapter(BaseSourceAdapter):
    """U.S. Census Bureau International Trade API adapter (HTS / Schedule B)."""

    source_id = "trade_us_census"
    default_min_interval_s = 0.5
    requires_api_key_env = None  # optional free key
    default_ext = "json"
    base_url = "https://api.census.gov/data/timeseries/intltrade"

    def build_request(
        self,
        *,
        flow: str = "exports",
        get_fields: tuple[str, ...] | None = None,
        hs_code: str = "854232",
        time_period: str | None = None,
    ) -> tuple[str, dict[str, str], dict[str, str]]:
        flow_norm = flow.lower()
        if flow_norm not in {"exports", "imports"}:
            raise ValueError(f"Unsupported US Census flow: {flow!r}")
        if get_fields is None:
            if flow_norm == "exports":
                fields = ("E_COMMODITY", "CTY_CODE", "CTY_NAME", "ALL_VAL_MO", "QTY_1_MO", "UNIT_QY1")
            else:
                fields = (
                    "I_COMMODITY",
                    "CTY_CODE",
                    "CTY_NAME",
                    "GEN_VAL_MO",
                    "GEN_CIF_MO",
                    "GEN_QY1_MO",
                    "UNIT_QY1",
                )
        else:
            fields = get_fields

        url = f"{self.base_url}/{flow_norm}/hs"
        hs_param = "E_COMMODITY" if flow_norm == "exports" else "I_COMMODITY"
        params: dict[str, str] = {
            "get": ",".join(fields),
            hs_param: hs_code,
        }
        if time_period:
            params["time"] = time_period
        api_key = self._get_env("US_CENSUS_API_KEY")
        if api_key:
            params["key"] = api_key
        return url, params, {"Accept": "application/json"}

    def fetch(
        self,
        vintage: str,
        *,
        flow: str = "exports",
        get_fields: tuple[str, ...] | None = None,
        hs_code: str = "854232",
        time_period: str | None = None,
        **kwargs: Any,
    ) -> FetchResult:
        url, params, headers = self.build_request(
            flow=flow,
            get_fields=get_fields,
            hs_code=hs_code,
            time_period=time_period,
        )
        response = self._http_get(url, params=params, headers=headers)
        records = self.parse(response.content)
        # Never persist an API key into stored metadata params.
        safe_params = {k: v for k, v in params.items() if k != "key"}
        return FetchResult(
            source_id=self.config.source_id,
            vintage=vintage,
            url=url,
            params=safe_params,
            http_status=response.status_code,
            content_type=response.headers.get("Content-Type"),
            body=response.content,
            retrieved_at=utc_now_rfc3339(),
            is_synthetic=self.is_mocked_or_synthetic,
            records=records,
        )

    def parse(self, raw_bytes: bytes, **kwargs: Any) -> list[dict[str, Any]]:
        payload = _parse_json_bytes(self.config.source_id, raw_bytes)
        if not isinstance(payload, list) or len(payload) == 0:
            raise AdapterFetchError(self.config.source_id, "Expected non-empty JSON matrix")
        header = payload[0]
        if not isinstance(header, list):
            raise AdapterFetchError(self.config.source_id, "Expected header list as row 0")
        records: list[dict[str, Any]] = []
        for row in payload[1:]:
            if not isinstance(row, list) or len(row) != len(header):
                continue
            record = dict(zip(header, row, strict=True))
            record["source_id"] = self.config.source_id
            records.append(record)
        return records


class EurostatComextAdapter(BaseSourceAdapter):
    """Eurostat Comext SDMX / JSON-stat 2.0 API adapter (DS-045409)."""

    source_id = "trade_eurostat_comext"
    default_min_interval_s = 1.0
    requires_api_key_env = None
    default_ext = "json"
    base_url = "https://ec.europa.eu/eurostat/api/comext/dissemination/statistics/1.0/data/ds-045409"

    def build_request(
        self,
        *,
        product: str = "854232",
        reporter: str | None = None,
        partner: str | None = None,
        flow: str | None = None,
        time_period: str | None = None,
        indicators: str = "VALUE_IN_EUROS",
    ) -> tuple[str, dict[str, str], dict[str, str]]:
        params: dict[str, str] = {
            "product": product,
            "indicators": indicators,
            "lang": "en",
        }
        if reporter:
            params["reporter"] = reporter
        if partner:
            params["partner"] = partner
        if flow:
            params["flow"] = flow
        if time_period:
            params["time"] = time_period
        return self.base_url, params, {"Accept": "application/json"}

    def fetch(
        self,
        vintage: str,
        *,
        product: str = "854232",
        reporter: str | None = None,
        partner: str | None = None,
        flow: str | None = None,
        time_period: str | None = None,
        indicators: str = "VALUE_IN_EUROS",
        **kwargs: Any,
    ) -> FetchResult:
        url, params, headers = self.build_request(
            product=product,
            reporter=reporter,
            partner=partner,
            flow=flow,
            time_period=time_period,
            indicators=indicators,
        )
        response = self._http_get(url, params=params, headers=headers)
        records = self.parse(response.content)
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
        """Parse a Eurostat JSON-stat 2.0 payload into flat observation dicts."""
        payload = _parse_json_bytes(self.config.source_id, raw_bytes)
        if not isinstance(payload, dict) or "dimension" not in payload or "id" not in payload:
            raise AdapterFetchError(self.config.source_id, "Expected JSON-stat 2.0 object")

        dim_ids: list[str] = list(payload["id"])
        dim_sizes: list[int] = list(payload.get("size", []))
        if len(dim_ids) != len(dim_sizes):
            raise AdapterFetchError(self.config.source_id, "Mismatched JSON-stat id/size arrays")

        dimensions = payload["dimension"]
        index_to_code: dict[str, dict[int, str]] = {}
        for dim_id in dim_ids:
            cat_index = dimensions[dim_id]["category"]["index"]
            if isinstance(cat_index, dict):
                index_to_code[dim_id] = {int(pos): str(code) for code, pos in cat_index.items()}
            elif isinstance(cat_index, list):
                index_to_code[dim_id] = {pos: str(code) for pos, code in enumerate(cat_index)}
            else:
                raise AdapterFetchError(
                    self.config.source_id, f"Unsupported category index for dimension {dim_id!r}"
                )

        # Precompute row-major strides for flat observation index decoding.
        strides = [1] * len(dim_sizes)
        for i in range(len(dim_sizes) - 2, -1, -1):
            strides[i] = strides[i + 1] * dim_sizes[i + 1]

        values = payload.get("value", {})
        statuses = payload.get("status", {})
        if isinstance(values, list):
            iter_items = [(str(i), v) for i, v in enumerate(values)]
        elif isinstance(values, dict):
            iter_items = list(values.items())
        else:
            raise AdapterFetchError(self.config.source_id, "Unsupported 'value' format")

        records: list[dict[str, Any]] = []
        for flat_key, value in iter_items:
            flat_idx = int(flat_key)
            record: dict[str, Any] = {
                "source_id": self.config.source_id,
                "value": value,
                "status_flag": statuses.get(flat_key) if isinstance(statuses, dict) else None,
            }
            remainder = flat_idx
            for dim_pos, dim_id in enumerate(dim_ids):
                coord = remainder // strides[dim_pos]
                remainder %= strides[dim_pos]
                record[dim_id] = index_to_code[dim_id].get(coord, str(coord))
            records.append(record)
        return records


class _PendingTradeAdapterStub(BaseSourceAdapter):
    """Base stub for national trade adapters pending API implementation/key/approval."""

    auth_status_note: str = "UNRESOLVED"
    format_status_note: str = "UNRESOLVED"

    def fetch(self, vintage: str, **kwargs: Any) -> FetchResult:
        self.enforce_live_guards()
        if self.requires_api_key_env and not (self.is_mocked_or_synthetic or self.synthetic_mode):
            self._require_env_var(
                self.requires_api_key_env,
                f"{self.config.source_id} requires {self.requires_api_key_env} ({self.auth_status_note})",
            )
        raise NotImplementedError(
            f"{self.config.source_id} live adapter is not yet implemented. "
            f"Auth: {self.auth_status_note}. Format: {self.format_status_note}."
        )

    def parse(self, raw_bytes: bytes, **kwargs: Any) -> list[dict[str, Any]]:
        """Parse simple offline CSV/JSON fixtures for smoke testing."""
        fmt = kwargs.get("fmt", self.default_ext).lower()
        if fmt == "csv":
            rows = _parse_csv_bytes(raw_bytes)
            for row in rows:
                row.setdefault("source_id", self.config.source_id)
            return rows
        payload = _parse_json_bytes(self.config.source_id, raw_bytes)
        if isinstance(payload, list):
            return [dict(r, source_id=self.config.source_id) for r in payload if isinstance(r, dict)]
        if isinstance(payload, dict) and isinstance(payload.get("data"), list):
            return [
                dict(r, source_id=self.config.source_id)
                for r in payload["data"]
                if isinstance(r, dict)
            ]
        raise AdapterFetchError(self.config.source_id, "Unsupported fixture payload structure")


class KoreaCustomsAdapter(_PendingTradeAdapterStub):
    """Korea Customs / data.go.kr dataset 15100475 (requires free DATA_GO_KR_SERVICE_KEY; EXACT USD)."""

    source_id = "trade_kr_customs"
    requires_api_key_env = "DATA_GO_KR_SERVICE_KEY"
    default_ext = "xml"
    auth_status_note = "Required free service key (env var: DATA_GO_KR_SERVICE_KEY)"
    format_status_note = "OpenAPI XML (dataset 15100475 getNitemtradeList; HSK 10-digit; EXACT USD, NOT thousand USD)"


class JapanEStatAdapter(_PendingTradeAdapterStub):
    """Japan e-Stat / Trade Statistics stub (requires free JAPAN_ESTAT_APP_ID)."""

    source_id = "trade_jp_estat"
    requires_api_key_env = "JAPAN_ESTAT_APP_ID"
    default_ext = "json"
    auth_status_note = "Required free appId (env var: JAPAN_ESTAT_APP_ID)"
    format_status_note = "e-Stat REST JSON API"


class TaiwanCustomsAdapter(_PendingTradeAdapterStub):
    """Taiwan Customs Administration stub (API key status UNRESOLVED)."""

    source_id = "trade_tw_customs"
    requires_api_key_env = None
    default_ext = "csv"
    auth_status_note = "None known for manual portal; API key status UNRESOLVED"
    format_status_note = "Manual CSV/Excel export (CCC 11-digit)"


class ChinaGACCAdapter(_PendingTradeAdapterStub):
    """China GACC stub (no official public API key program; manual portal)."""

    source_id = "trade_cn_gacc"
    requires_api_key_env = None
    default_ext = "csv"
    auth_status_note = "None known (no official public API key program)"
    format_status_note = "Manual portal CSV/XLSX download only — do not scrape"

    def fetch(self, vintage: str, **kwargs: Any) -> FetchResult:
        raise BlockedSourceError(
            self.config.source_id,
            "No official public API; manual portal downloads only (no automated scraping).",
        )


class HongKongCensusAdapter(_PendingTradeAdapterStub):
    """Hong Kong Census & Statistics Dept (C&SD) stub."""

    source_id = "trade_hk_csd"
    requires_api_key_env = None
    default_ext = "json"
    auth_status_note = "None (public open data portal)"
    format_status_note = "DATA.GOV.HK JSON/CSV — re-exports kept strictly separate"


class SingaporeStatAdapter(BaseSourceAdapter):
    """Singapore Department of Statistics (SingStat) Table Builder REST adapter.

    Supports Detailed Merchandise Trade tables:
      - ``T010001``: Value (Thousand SGD, confirmed from live ``unitMeasurement``)
      - ``T010002``: Quantity

    Keeps ``DOMESTIC EXPORTS`` and ``RE-EXPORTS`` strictly separate and supports
    cursor pagination (``isMore`` / ``nextCursor``, max 5,000 rows/call, 100 calls/min/IP).
    """

    source_id = "trade_sg_singstat"
    base_url = "https://tablebuilder.singstat.gov.sg/api/table/tabledata"
    default_ext = "json"
    default_resource_id = "T010001"

    def build_request(
        self,
        *,
        resource_id: str | None = None,
        time_filter: str = "2025 Nov",
        limit: int = 5000,
        cursor: str | None = None,
    ) -> tuple[str, dict[str, Any], dict[str, str]]:
        if not 1 <= limit <= 5000:
            raise ValueError("SingStat Table Builder limit must be between 1 and 5000.")
        table_id = (resource_id or self.default_resource_id).strip()
        url = f"{self.base_url}/{table_id}"
        params: dict[str, Any] = {
            "timeFilter": time_filter,
            "limit": limit,
        }
        if cursor:
            params["cursor"] = cursor
        return url, params, {"Accept": "application/json"}

    def fetch(
        self,
        vintage: str,
        *,
        resource_id: str | None = None,
        time_filter: str = "2025 Nov",
        limit: int = 5000,
        cursor: str | None = None,
        hs_prefixes: tuple[str, ...] | None = None,
        **kwargs: Any,
    ) -> FetchResult:
        url, params, headers = self.build_request(
            resource_id=resource_id,
            time_filter=time_filter,
            limit=limit,
            cursor=cursor,
        )
        response = self._http_get(url, params=params, headers=headers)
        records = self.parse(response.content, hs_prefixes=hs_prefixes)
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

    @staticmethod
    def _extract_hs_code(raw: Any) -> str:
        text = str(raw or "").strip()
        if not text:
            return ""
        return text.split("-", 1)[0].strip().replace(" ", "")

    @staticmethod
    def _parse_value(raw: Any) -> float | None:
        if raw is None:
            return None
        text = str(raw).strip()
        if not text or text.lower() in {"na", "n.a.", "-", "--", "nil", "null"}:
            return None
        try:
            return float(text.replace(",", ""))
        except ValueError:
            return None

    def parse(
        self,
        raw_bytes: bytes,
        *,
        hs_prefixes: tuple[str, ...] | None = None,
        **kwargs: Any,
    ) -> list[dict[str, Any]]:
        payload = json.loads(raw_bytes.decode("utf-8-sig"))
        if not isinstance(payload, dict) or not isinstance(payload.get("Data"), dict):
            raise AdapterFetchError(
                self.config.source_id,
                "Unexpected SingStat Table Builder JSON envelope (missing 'Data' object).",
            )
        data = payload["Data"]
        unit_measurement = str(data.get("unitMeasurement") or "").strip()
        table_id = str(data.get("id") or "").strip()
        is_more = bool(data.get("isMore", False))
        next_cursor = data.get("nextCursor")
        rows = data.get("rows") or []
        if not isinstance(rows, list):
            raise AdapterFetchError(
                self.config.source_id,
                "Unexpected SingStat Table Builder payload ('Data.rows' is not a list).",
            )

        prefixes = tuple(p.strip().replace(" ", "") for p in hs_prefixes) if hs_prefixes else None
        records: list[dict[str, Any]] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            hs8 = self._extract_hs_code(row.get("hs8Products"))
            hs6 = self._extract_hs_code(row.get("hs6Products"))
            hs4 = self._extract_hs_code(row.get("hs4Products"))
            hs2 = self._extract_hs_code(row.get("hs2Products"))
            product_code = hs8 or hs6 or hs4 or hs2
            if prefixes and not any(product_code.startswith(p) for p in prefixes):
                continue

            trade_type = str(row.get("tradeType") or "").strip().upper()
            is_re_export = "RE-EXPORT" in trade_type or "REEXPORT" in trade_type
            records.append(
                {
                    "source_id": self.config.source_id,
                    "table_id": table_id,
                    "reporter": "SGP",
                    "partner_name_native": str(row.get("market") or "").strip(),
                    "trade_type_native": trade_type,
                    "re_export_indicator": is_re_export,
                    "product_code_native": product_code,
                    "hs8_native": str(row.get("hs8Products") or "").strip(),
                    "hs6_native": str(row.get("hs6Products") or "").strip(),
                    "period_native": str(row.get("period") or "").strip(),
                    "value": self._parse_value(row.get("value")),
                    "unit_measurement": unit_measurement,
                    "currency": "SGD" if table_id.upper() == "T010001" else None,
                    "is_more": is_more,
                    "next_cursor": next_cursor,
                }
            )
        return records
