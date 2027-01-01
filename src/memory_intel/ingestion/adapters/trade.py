"""Trade data source adapters (UN Comtrade, US Census, Eurostat Comext, and national stubs)."""

from __future__ import annotations

import csv
import io
import json
import re
from typing import Any

from memory_intel.ingestion.base import BaseSourceAdapter, FetchResult, utc_now_rfc3339
from memory_intel.ingestion.errors import AdapterFetchError, BlockedSourceError
from memory_intel.ingestion.xml_utils import safe_parse_xml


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
    """U.S. Census Bureau International Trade API adapter (HTS / Schedule B).

    Requires a registered free ``US_CENSUS_API_KEY`` for all queries per the
    Census API Terms of Service (2026-04-14).
    """

    source_id = "trade_us_census"
    default_min_interval_s = 0.5
    requires_api_key_env = "US_CENSUS_API_KEY"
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
        if not api_key:
            raise BlockedSourceError(
                self.config.source_id,
                "Missing required US_CENSUS_API_KEY in local environment/.env.",
            )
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
        safe_params = {k: ("***REDACTED***" if k == "key" else v) for k, v in params.items()}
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


def _parse_yymm(value: str, field_name: str) -> tuple[int, int]:
    s = str(value).strip()
    if len(s) != 6 or not s.isdigit():
        raise ValueError(f"{field_name} must be YYYYMM format, got {value!r}")
    year, month = int(s[:4]), int(s[4:])
    if not 1 <= month <= 12:
        raise ValueError(f"{field_name} month must be 01..12, got {value!r}")
    return year, month


def _parse_optional_number(raw: Any) -> float | None:
    if raw is None:
        return None
    text = str(raw).strip()
    if not text or text.lower() in {"-", "--", "...", "x", "na", "n.a.", "nil", "null"}:
        return None
    try:
        return float(text.replace(",", ""))
    except ValueError:
        return None


class KoreaCustomsAdapter(BaseSourceAdapter):
    """Korea Customs Service / data.go.kr dataset 15100475 OpenAPI adapter.

    Endpoint: ``https://apis.data.go.kr/1220000/nitemtrade/getNitemtradeList``
    Requires free ``DATA_GO_KR_SERVICE_KEY`` in local ``.env``.

    CRITICAL: Monetary values (``expDlr``, ``impDlr``, ``balPayments``) are
    **EXACT USD** (달러), NOT thousand USD. Do NOT multiply by 1,000.
    """

    source_id = "trade_kr_customs"
    base_url = "https://apis.data.go.kr/1220000/nitemtrade/getNitemtradeList"
    default_ext = "xml"

    def build_request(
        self,
        *,
        strt_yymm: str,
        end_yymm: str,
        hs_sgmt: str | None = None,
        cnty_cd: str | None = None,
    ) -> tuple[str, dict[str, str], dict[str, str]]:
        y1, m1 = _parse_yymm(strt_yymm, "strt_yymm")
        y2, m2 = _parse_yymm(end_yymm, "end_yymm")
        months = (y2 - y1) * 12 + (m2 - m1) + 1
        if months < 1:
            raise ValueError(f"end_yymm ({end_yymm}) must be >= strt_yymm ({strt_yymm})")
        if months > 12:
            raise ValueError(
                f"data.go.kr dataset 15100475 limits queries to max 12 months per call (got {months})."
            )
        service_key = self._get_env("DATA_GO_KR_SERVICE_KEY")
        if not service_key:
            raise BlockedSourceError(
                self.config.source_id,
                "Missing required DATA_GO_KR_SERVICE_KEY in local environment/.env.",
            )
        params: dict[str, str] = {
            "serviceKey": service_key,
            "strtYymm": strt_yymm,
            "endYymm": end_yymm,
        }
        if hs_sgmt:
            params["hsSgn"] = hs_sgmt.strip()
        if cnty_cd:
            params["cntyCd"] = cnty_cd.strip().upper()
        return self.base_url, params, {"Accept": "application/xml"}

    def fetch(
        self,
        vintage: str,
        *,
        strt_yymm: str,
        end_yymm: str,
        hs_sgmt: str | None = None,
        cnty_cd: str | None = None,
        **kwargs: Any,
    ) -> FetchResult:
        url, params, headers = self.build_request(
            strt_yymm=strt_yymm,
            end_yymm=end_yymm,
            hs_sgmt=hs_sgmt,
            cnty_cd=cnty_cd,
        )
        response = self._http_get(url, params=params, headers=headers)
        records = self.parse(response.content)
        return FetchResult(
            source_id=self.config.source_id,
            vintage=vintage,
            url=url,
            params={k: ("***REDACTED***" if k == "serviceKey" else v) for k, v in params.items()},
            http_status=response.status_code,
            content_type=response.headers.get("Content-Type"),
            body=response.content,
            retrieved_at=utc_now_rfc3339(),
            is_synthetic=self.is_mocked_or_synthetic,
            records=records,
        )

    def parse(self, raw_bytes: bytes, **kwargs: Any) -> list[dict[str, Any]]:
        text = raw_bytes.decode("utf-8-sig").lstrip()
        root = safe_parse_xml(text, source_id=self.config.source_id, context="Korea Customs XML")

        header = root.find(".//header")
        if header is not None:
            result_code = (header.findtext("resultCode") or "").strip()
            result_msg = (header.findtext("resultMsg") or "").strip()
            if result_code and result_code not in {"00", "000"}:
                raise AdapterFetchError(
                    self.config.source_id,
                    f"data.go.kr error {result_code}: {result_msg}",
                )

        records: list[dict[str, Any]] = []
        for item in root.findall(".//item"):
            records.append(
                {
                    "source_id": self.config.source_id,
                    "reporter": "KOR",
                    "period_native": (item.findtext("year") or "").strip(),
                    "hs_code": (item.findtext("hsCd") or "").strip(),
                    "product_desc_native": (item.findtext("statKor") or "").strip(),
                    "partner_code_native": (item.findtext("statCd") or "").strip(),
                    "partner_name_native": (item.findtext("statCdCntnKor1") or "").strip(),
                    "exp_usd": _parse_optional_number(item.findtext("expDlr")),
                    "exp_wgt_kg": _parse_optional_number(item.findtext("expWgt")),
                    "imp_usd": _parse_optional_number(item.findtext("impDlr")),
                    "imp_wgt_kg": _parse_optional_number(item.findtext("impWgt")),
                    "bal_payments_usd": _parse_optional_number(item.findtext("balPayments")),
                    "currency": "USD",
                    "value_unit": "exact_usd",
                    "weight_unit": "kg",
                }
            )
        return records


class JapanEStatAdapter(BaseSourceAdapter):
    """Japan e-Stat REST API v3.0 adapter.

    Requires free ``JAPAN_ESTAT_APP_ID`` in local ``.env``. Supports
    ``startPosition`` / ``NEXT_KEY`` pagination up to 100,000 rows per call.
    Note: 9-digit 品別国別表 trade tables are e-Stat CSV file downloads linked
    from ``https://www.customs.go.jp/toukei/info/tsdl.htm``.
    """

    source_id = "trade_jp_estat"
    base_url = "https://api.e-stat.go.jp/rest/3.0/app/json/getStatsData"
    default_ext = "json"

    def build_request(
        self,
        *,
        stats_data_id: str,
        start_position: int = 1,
        limit: int = 100000,
        cd_time: str | None = None,
        cd_cat01: str | None = None,
        dimensions: dict[str, str] | None = None,
    ) -> tuple[str, dict[str, Any], dict[str, str]]:
        if not 1 <= limit <= 100000:
            raise ValueError("e-Stat API limit must be between 1 and 100000.")
        if start_position < 1:
            raise ValueError("e-Stat start_position must be >= 1.")
        app_id = self._get_env("JAPAN_ESTAT_APP_ID")
        if not app_id:
            raise BlockedSourceError(
                self.config.source_id,
                "Missing required JAPAN_ESTAT_APP_ID in local environment/.env.",
            )
        params: dict[str, Any] = {
            "appId": app_id,
            "statsDataId": stats_data_id.strip(),
            "startPosition": start_position,
            "limit": limit,
        }
        if cd_time:
            params["cdTime"] = cd_time.strip()
        if cd_cat01:
            params["cdCat01"] = cd_cat01.strip()
        for axis, codes in (dimensions or {}).items():
            if not re.fullmatch(r"time|tab|area|cat[0-9]{2}", axis) or not re.fullmatch(r"[0-9]+(,[0-9]+)*", codes):
                raise ValueError("Invalid e-Stat filter")
            field = "cd" + axis.capitalize()
            if field in params:
                raise ValueError("Duplicate e-Stat filter")
            params[field] = codes
        return self.base_url, params, {"Accept": "application/json"}

    def fetch(
        self,
        vintage: str,
        *,
        stats_data_id: str,
        start_position: int = 1,
        limit: int = 100000,
        cd_time: str | None = None,
        cd_cat01: str | None = None,
        dimensions: dict[str, str] | None = None,
        **kwargs: Any,
    ) -> FetchResult:
        url, params, headers = self.build_request(
            stats_data_id=stats_data_id,
            start_position=start_position,
            limit=limit,
            cd_time=cd_time,
            cd_cat01=cd_cat01,
            dimensions=dimensions,
        )
        response = self._http_get(url, params=params, headers=headers)
        records = self.parse(response.content)
        payload = _parse_json_bytes(self.config.source_id, response.content)
        data = (payload.get("GET_STATS_DATA") or {}).get("STATISTICAL_DATA") or {}
        token = (data.get("RESULT_INF") or {}).get("NEXT_KEY")
        next_pos = None
        if token is not None and str(token).strip():
            position = str(token).strip()
            if not position.isascii() or not position.isdecimal() or int(position) <= start_position:
                raise AdapterFetchError(self.config.source_id, "Invalid or non-advancing e-Stat NEXT_KEY")
            next_pos = int(position)
        return FetchResult(
            source_id=self.config.source_id,
            vintage=vintage,
            url=url,
            params={k: ("***REDACTED***" if k == "appId" else v) for k, v in params.items()},
            http_status=response.status_code,
            content_type=response.headers.get("Content-Type"),
            body=response.content,
            retrieved_at=utc_now_rfc3339(),
            is_synthetic=self.is_mocked_or_synthetic,
            records=records,
            next_position=next_pos,
            has_more=next_pos is not None,
        )

    def parse(self, raw_bytes: bytes, **kwargs: Any) -> list[dict[str, Any]]:
        payload = _parse_json_bytes(self.config.source_id, raw_bytes)
        root = payload.get("GET_STATS_DATA") if isinstance(payload, dict) else None
        if not isinstance(root, dict):
            raise AdapterFetchError(
                self.config.source_id,
                "Unexpected e-Stat JSON envelope (missing GET_STATS_DATA).",
            )
        result = root.get("RESULT") or {}
        status = result.get("STATUS")
        if status == 2:
            return []
        if status not in (0, 1, "0", "1"):
            raise AdapterFetchError(
                self.config.source_id,
                f"e-Stat error {status}: {result.get('ERROR_MSG', '')}",
            )
        stat_data = root.get("STATISTICAL_DATA") or {}
        result_inf = stat_data.get("RESULT_INF") or {}
        next_key = result_inf.get("NEXT_KEY")
        table_id = (stat_data.get("TABLE_INF") or {}).get("@id", "")
        raw_values = (stat_data.get("DATA_INF") or {}).get("VALUE") or []
        if isinstance(raw_values, dict):
            raw_values = [raw_values]

        records: list[dict[str, Any]] = []
        for entry in raw_values:
            if not isinstance(entry, dict):
                continue
            raw_text = str(entry.get("$", "")).strip()
            num_val = _parse_optional_number(raw_text)
            status_marker = None if num_val is not None else (raw_text or None)
            records.append(
                {
                    "source_id": self.config.source_id,
                    "stats_data_id": table_id,
                    "reporter": "JPN",
                    "dimensions": {k[1:]: v for k, v in entry.items() if k.startswith("@")},
                    "cat01": entry.get("@cat01"),
                    "area": entry.get("@area"),
                    "period_code": entry.get("@time"),
                    "unit": entry.get("@unit"),
                    "value": num_val,
                    "status_marker": status_marker,
                    "next_key": next_key,
                }
            )
        return records


class TaiwanCustomsAdapter(_PendingTradeAdapterStub):
    """Taiwan manual files. Reference datasets never enter bilateral ingestion."""

    source_id = "trade_tw_customs"
    requires_api_key_env = None
    default_ext = "csv"
    auth_status_note = "None known for manual portal; API key status UNRESOLVED"
    format_status_note = "Manual CSV/Excel export (CCC 11-digit)"

    def parse(self, raw_bytes: bytes, **kwargs: Any) -> list[dict[str, Any]]:
        if self.synthetic_mode:
            return super().parse(raw_bytes, **kwargs)
        raise AdapterFetchError(
            self.source_id,
            "No verified bilateral Taiwan schema. Use scripts/audit_taiwan.py for reference files.",
        )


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


_HK_SUPPRESSION_TOKENS = frozenset({"", "-", "--", "...", "*", "**", "c", "n.a.", "na", "nil", "null", "§"})


class HongKongCensusAdapter(BaseSourceAdapter):
    """Hong Kong C&SD Trade-IDDS JSON API adapter (hardened for A07).

    Trade-IDDS documents trade types separately:
      - ``1``: imports
      - ``2``: domestic exports (direct_only)
      - ``3``: re-exports (re_export_only)
      - ``4``: total exports (includes_re_export — aggregate, exclude from component sums)
      - ``5``: total trade (aggregate only — exclude from additive bilateral totals)

    Validates response header, status code, ``dataSet`` type (must be an actual list),
    optional ``header.count.noOfRecords`` against raw list length BEFORE filtering, and
    required per-row fields. Preserves suppression codes as ``None`` (never ``0``).
    """

    source_id = "trade_hk_csd"
    base_url = "https://tradeidds.censtatd.gov.hk/api/get"
    default_ext = "json"

    def build_request(
        self,
        *,
        period_start: str,
        period_end: str,
        trade_type: str | int,
        statistic: str = "VCm",
        frequency: str = "M",
        codeclass: str | None = "HKHS6",
        code: str | None = None,
        partner_class: str | None = None,
        partner: str | None = None,
    ) -> tuple[str, dict[str, str], dict[str, str]]:
        freq = frequency.strip().upper()
        if freq not in {"M", "A"}:
            raise ValueError("Trade-IDDS frequency must be M or A.")
        if freq == "M":
            _parse_yymm(period_start, "period_start")
            _parse_yymm(period_end, "period_end")
        elif any(
            len(str(v).strip()) != 4 or not str(v).strip().isdigit()
            for v in (period_start, period_end)
        ):
            raise ValueError("Annual Trade-IDDS periods must use YYYY format.")
        start, end = str(period_start).strip(), str(period_end).strip()
        if start > end:
            raise ValueError("period_end must be >= period_start.")
        stat = statistic.strip()
        if stat not in {"VCm", "QCm", "VCy", "QCy"}:
            raise ValueError("Trade-IDDS statistic must be VCm, QCm, VCy, or QCy.")
        if freq == "M" and stat[-1].lower() != "m":
            raise ValueError("Monthly Trade-IDDS requests require a monthly statistic.")
        if freq == "A" and stat[-1].lower() != "y":
            raise ValueError("Annual Trade-IDDS requests require an annual statistic.")
        ttype = str(trade_type).strip().upper()
        if ttype not in {"1", "2", "3", "4", "5", "ALL"}:
            raise ValueError("Trade-IDDS trade_type must be 1, 2, 3, 4, 5, or ALL.")
        params = {
            "lang": "EN",
            "sv": stat,
            "freq": freq,
            "period": f"{start},{end}",
            "ttype": ttype,
        }
        if codeclass:
            params["codeclass"] = codeclass.strip().upper()
        if code:
            params["code"] = code.strip()
        if partner_class:
            if partner_class.strip().upper() not in {"R", "C"}:
                raise ValueError("Trade-IDDS partner class must be R or C.")
            params["ccclass"] = partner_class.strip().upper()
        if partner:
            params["cc"] = partner.strip().upper()
        return self.base_url, params, {"Accept": "application/json"}

    def fetch(
        self,
        vintage: str,
        *,
        period_start: str,
        period_end: str,
        trade_type: str | int,
        statistic: str = "VCm",
        frequency: str = "M",
        codeclass: str | None = "HKHS6",
        code: str | None = None,
        partner_class: str | None = None,
        partner: str | None = None,
        **kwargs: Any,
    ) -> FetchResult:
        url, params, headers = self.build_request(
            period_start=period_start,
            period_end=period_end,
            trade_type=trade_type,
            statistic=statistic,
            frequency=frequency,
            codeclass=codeclass,
            code=code,
            partner_class=partner_class,
            partner=partner,
        )
        response = self._http_get(url, params=params, headers=headers, session_home="https://tradeidds.censtatd.gov.hk/")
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

    @staticmethod
    def _parse_figure(raw: Any, *, idx: int, source_id: str) -> tuple[float | None, str | None]:
        if raw is None:
            return None, "missing"
        if isinstance(raw, bool):
            raise AdapterFetchError(source_id, f"Row {idx} field 'figure' cannot be boolean")
        text = str(raw).strip()
        if text.lower() in _HK_SUPPRESSION_TOKENS:
            token = text or "blank"
            return None, token
        try:
            return float(text.replace(",", "")), None
        except ValueError as exc:
            raise AdapterFetchError(
                source_id,
                f"Row {idx} field 'figure' is non-numeric and not a known suppression code: {raw!r}",
            ) from exc

    def parse(self, raw_bytes: bytes, **kwargs: Any) -> list[dict[str, Any]]:
        payload = _parse_json_bytes(self.config.source_id, raw_bytes)
        if not isinstance(payload, dict):
            raise AdapterFetchError(self.config.source_id, "Trade-IDDS payload must be a JSON object.")

        header = payload.get("header")
        if not isinstance(header, dict):
            raise AdapterFetchError(self.config.source_id, "Trade-IDDS response missing valid 'header' object.")

        status = header.get("status")
        if not isinstance(status, dict) or "code" not in status:
            raise AdapterFetchError(self.config.source_id, "Trade-IDDS response missing valid 'header.status.code'.")
        raw_code = status.get("code")
        if isinstance(raw_code, bool) or str(raw_code).strip() != "0":
            raise AdapterFetchError(
                self.config.source_id,
                f"Trade-IDDS error status {raw_code!r}: {status.get('description', '')}",
            )

        if "dataSet" not in payload:
            raise AdapterFetchError(self.config.source_id, "Trade-IDDS response missing 'dataSet' key.")
        dataset = payload["dataSet"]
        if not isinstance(dataset, list):
            raise AdapterFetchError(
                self.config.source_id,
                f"Trade-IDDS 'dataSet' must be a list, got {type(dataset).__name__}.",
            )

        count_obj = header.get("count")
        if count_obj is not None:
            if not isinstance(count_obj, dict) or "noOfRecords" not in count_obj:
                raise AdapterFetchError(
                    self.config.source_id,
                    "Trade-IDDS 'header.count' is malformed (missing 'noOfRecords').",
                )
            declared_raw = count_obj["noOfRecords"]
            if isinstance(declared_raw, bool):
                raise AdapterFetchError(
                    self.config.source_id,
                    "Trade-IDDS 'header.count.noOfRecords' cannot be boolean.",
                )
            try:
                declared = int(declared_raw)
            except (TypeError, ValueError) as exc:
                raise AdapterFetchError(
                    self.config.source_id,
                    f"Trade-IDDS 'header.count.noOfRecords' is not an integer: {declared_raw!r}",
                ) from exc
            if declared != len(dataset):
                raise AdapterFetchError(
                    self.config.source_id,
                    f"Trade-IDDS count mismatch: header.count.noOfRecords={declared} != len(dataSet)={len(dataset)}.",
                )

        world_only = kwargs.get("world_only", False)
        axis = kwargs.get("partner_axis", "cc")
        if axis not in ("cc", "co"):
            raise ValueError("Expected consignment or origin")
        required_fields = ("period", "freq", "ttype", "sv", "unitEN") + (() if world_only else (axis,))
        records: list[dict[str, Any]] = []
        for idx, item in enumerate(dataset):
            if not isinstance(item, dict):
                raise AdapterFetchError(
                    self.config.source_id,
                    f"Trade-IDDS dataSet[{idx}] must be an object, got {type(item).__name__}.",
                )
            for fname in required_fields:
                if fname not in item or item[fname] is None or str(item[fname]).strip() == "":
                    if fname == "unitEN" and kwargs.get("allow_unitless_missing", False):
                        if self._parse_figure(item.get("figure"), idx=idx, source_id=self.source_id)[0] is None:
                            continue
                    raise AdapterFetchError(
                        self.config.source_id,
                        f"Trade-IDDS dataSet[{idx}] missing required field '{fname}'.",
                    )

            if world_only and any(str(item.get(k) or "").strip() not in {"", "W00", "WORLD"}
                                  for k in ("cc", "co")):
                raise AdapterFetchError(self.config.source_id, "Partner returned for World-only request")
            unit = str(item.get("unitEN") or "").strip()
            value, suppression_code = self._parse_figure(
                item.get("figure"), idx=idx, source_id=self.config.source_id
            )
            ttype_str = str(item["ttype"]).strip()
            unit_norm = unit.upper().replace(" ", "")
            is_hkd = "HK$" in unit_norm or "HKD" in unit_norm
            is_thousand = "'000" in unit_norm or "THOUSAND" in unit_norm
            records.append(
                {
                    "source_id": self.config.source_id,
                    "reporter": "HKG",
                    "period_native": str(item["period"]).strip(),
                    "frequency": str(item["freq"]).strip().upper(),
                    "trade_type_native": item["ttype"],
                    "trade_type_desc_native": item.get("ttypeDescEN"),
                    "partner_code_native": "W00" if world_only else str(item[axis]).strip(),
                    "partner_name_native": item.get(axis + "DescEN"),
                    "product_code_native": item.get("code"),
                    "statistic_native": str(item["sv"]).strip(),
                    "statistic_desc_native": item.get("svDescEN"),
                    "value": value,
                    "suppression_code": suppression_code,
                    "currency": "HKD" if is_hkd else None,
                    "value_unit": unit,
                    "value_scale": 1000 if is_thousand else 1,
                    "re_export_indicator": (
                        "re_export_only"
                        if ttype_str == "3"
                        else "direct_only"
                        if ttype_str == "2"
                        else "includes_re_export"
                        if ttype_str == "4"
                        else "aggregate_only"
                        if ttype_str == "5"
                        else "unspecified"
                    ),
                }
            )
        return records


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
        search_hs6: str | None = None,
    ) -> tuple[str, dict[str, Any], dict[str, str]]:
        if not 1 <= limit <= 5000:
            raise ValueError("SingStat Table Builder limit must be between 1 and 5000.")
        table_id = (resource_id or self.default_resource_id).strip()
        url = f"{self.base_url}/{table_id}"
        params: dict[str, Any] = {
            "timeFilter": time_filter,
            "limit": limit,
        }
        if search_hs6 is not None:
            if not re.fullmatch(r"[0-9]{6}", search_hs6):
                raise ValueError("Expected one six-digit SingStat product")
            params.update(search=search_hs6, searchoption="begins with")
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
        search_hs6: str | None = None,
        hs_prefixes: tuple[str, ...] | None = None,
        **kwargs: Any,
    ) -> FetchResult:
        url, params, headers = self.build_request(
            resource_id=resource_id,
            time_filter=time_filter,
            limit=limit,
            cursor=cursor,
            search_hs6=search_hs6,
        )
        # Reuse only within this vintage and adapter, across HS filters.
        if getattr(self, "_page_vintage", None) != vintage:
            self._page_vintage = vintage
            self._pages = {}
        key = (url, time_filter, limit, cursor, search_hs6)
        if key not in self._pages:
            response = self._http_get(url, params=params, headers=headers)
            if response.status_code != 200:
                raise AdapterFetchError(self.source_id, "Expected HTTP 200")
            if len(self._pages) >= 12:
                self._pages.pop(next(iter(self._pages)))
            self._pages[key] = (response, utc_now_rfc3339())
        response, retrieved = self._pages[key]
        records = self.parse(response.content, hs_prefixes=hs_prefixes)
        is_more = False
        next_cursor: str | None = None
        try:
            data_obj = (json.loads(response.content.decode("utf-8-sig")) or {}).get("Data") or {}
            is_more = bool(data_obj.get("isMore", False))
            raw_cur = data_obj.get("nextCursor")
            if raw_cur is not None and str(raw_cur).strip():
                next_cursor = str(raw_cur).strip()
        except Exception:
            is_more = False
            next_cursor = None
        return FetchResult(
            source_id=self.config.source_id,
            vintage=vintage,
            url=url,
            params=params,
            http_status=response.status_code,
            content_type=response.headers.get("Content-Type"),
            body=response.content,
            retrieved_at=retrieved,
            is_synthetic=self.is_mocked_or_synthetic,
            records=records,
            next_cursor=next_cursor,
            has_more=is_more,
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
