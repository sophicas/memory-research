"""Read-only loader for YAML governance configs, glossary, taxonomy, geography, and rules."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent


def _read_yaml(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


class CatalogReader:
    """Loads versioned governance catalogues directly from repository config/ and docs/."""

    def __init__(self, repo_root: Path | None = None) -> None:
        self.repo_root = Path(repo_root) if repo_root else REPO_ROOT

    def load_app_config(self) -> dict[str, Any]:
        return _read_yaml(self.repo_root / "config" / "app.yaml")

    def load_sources(self) -> list[dict[str, Any]]:
        sources_dir = self.repo_root / "config" / "sources"
        if not sources_dir.is_dir():
            return []
        sources: list[dict[str, Any]] = []
        for path in sorted(sources_dir.rglob("*.yaml")):
            raw = _read_yaml(path)
            if not raw or "source_id" not in raw:
                continue
            rel_path = path.relative_to(self.repo_root).as_posix()
            rights = raw.get("rights_checklist") or {}
            items = rights.get("items") or {}
            status_counts: dict[str, int] = {}
            for entry in items.values():
                if isinstance(entry, dict):
                    st = str(entry.get("status", "unknown"))
                    status_counts[st] = status_counts.get(st, 0) + 1
            sources.append(
                {
                    "source_id": raw.get("source_id"),
                    "module": raw.get("module"),
                    "authority_tier": raw.get("authority_tier"),
                    "status": raw.get("status"),
                    "source_tier": raw.get("source_tier", "official_quantitative"),
                    "access_channel": raw.get("access_channel"),
                    "tag": raw.get("tag"),
                    "publisher": raw.get("publisher"),
                    "dataset": raw.get("dataset"),
                    "url": raw.get("url"),
                    "access_method": raw.get("access_method"),
                    "reporter_coverage": raw.get("reporter_coverage"),
                    "partner_coverage": raw.get("partner_coverage"),
                    "product_coverage": raw.get("product_coverage"),
                    "classification": raw.get("classification"),
                    "frequency": raw.get("frequency"),
                    "historical_depth": raw.get("historical_depth"),
                    "publication_lag": raw.get("publication_lag"),
                    "units": raw.get("units"),
                    "valuation": raw.get("valuation"),
                    "terms": raw.get("terms"),
                    "commercial_use_rights": raw.get("commercial_use_rights"),
                    "automated_access_rights": raw.get("automated_access_rights"),
                    "local_retention_rights": raw.get("local_retention_rights"),
                    "redistribution_rights": raw.get("redistribution_rights"),
                    "api_key_requirements": raw.get("api_key_requirements"),
                    "authentication_requirements": raw.get("authentication_requirements"),
                    "rate_limits": raw.get("rate_limits"),
                    "limitations": raw.get("limitations"),
                    "last_review_date": raw.get("last_review_date"),
                    "retirement_status": raw.get("retirement_status"),
                    "schema_version": raw.get("schema_version"),
                    "expected_lag_days": raw.get("expected_lag_days"),
                    "revision_policy": raw.get("revision_policy"),
                    "attribution_requirements": raw.get("attribution_requirements"),
                    "contact": raw.get("contact"),
                    "strict_ui_isolation": bool(raw.get("strict_ui_isolation", False)),
                    "never_mix_with_numeric_totals": bool(
                        raw.get("never_mix_with_numeric_totals", False)
                    ),
                    "tos_allows_automation": raw.get("tos_allows_automation"),
                    "tos_allows_local_retention": raw.get("tos_allows_local_retention"),
                    "handles": list(raw.get("handles") or []),
                    "rights_decision": rights.get("decision_status", "pending_review"),
                    "rights_note": rights.get("source_terms_note", ""),
                    "unresolved_questions": list(rights.get("unresolved_questions") or []),
                    "rights_item_counts": status_counts,
                    "rights_items_total": len(items),
                    "rights_items": {
                        k: v for k, v in items.items() if isinstance(v, dict)
                    },
                    "rights_reviewer": rights.get("reviewer"),
                    "rights_review_date": rights.get("review_date"),
                    "rights_approval_date": rights.get("approval_date"),
                    "config_path": rel_path,
                }
            )
        return sources

    def load_qualitative_sources(self) -> list[dict[str, Any]]:
        return [s for s in self.load_sources() if s.get("module") == "qualitative"]

    def load_glossary(self) -> dict[str, Any]:
        raw = _read_yaml(self.repo_root / "docs" / "methodology" / "glossary-en-zh.yaml")
        terms = list(raw.get("terms") or [])
        status_counts: dict[str, int] = {}
        domain_counts: dict[str, int] = {}
        for term in terms:
            st = str(term.get("status", "draft"))
            dom = str(term.get("domain", "general"))
            status_counts[st] = status_counts.get(st, 0) + 1
            domain_counts[dom] = domain_counts.get(dom, 0) + 1
        return {
            "version": raw.get("version", "0.1.0-draft"),
            "status": raw.get("status", "draft"),
            "approved_by": raw.get("approved_by"),
            "note": raw.get(
                "note",
                "Draft EN/ZH-CN glossary pending maintainer approval before enabling live ZH-CN UI toggle.",
            ),
            "total_terms": len(terms),
            "status_counts": status_counts,
            "domain_counts": domain_counts,
            "terms": terms,
        }

    def load_geography(self) -> dict[str, Any]:
        raw = _read_yaml(self.repo_root / "config" / "geography" / "entities.yaml")
        groups_raw = _read_yaml(self.repo_root / "config" / "geography" / "groups.yaml")
        return {
            "geo_map_version": raw.get("geo_map_version", "1.0.0"),
            "map_join_config": raw.get("map_join_config", {}),
            "entity_categories": list(raw.get("entity_categories") or []),
            "entities": list(raw.get("entities") or []),
            "groups": list(groups_raw.get("groups") or []),
        }

    def load_taxonomy(self) -> dict[str, Any]:
        raw = _read_yaml(self.repo_root / "config" / "taxonomy" / "product_taxonomy_v1.yaml")
        return raw

    def load_deferred_modules(self) -> dict[str, Any]:
        raw = _read_yaml(self.repo_root / "config" / "modules" / "deferred_modules.yaml")
        return {
            "deferred_modules": list(raw.get("deferred_modules") or []),
            "v1_1_ux_deferrals": list(raw.get("v1_1_ux_deferrals") or []),
        }

    def load_validation_rules(self) -> list[dict[str, str]]:
        """Parse VR-01..VR-21 directly from docs/methodology/validation.md."""
        spec_path = self.repo_root / "docs" / "methodology" / "validation.md"
        if not spec_path.is_file():
            return []
        rules: list[dict[str, str]] = []
        pattern = re.compile(
            r"^\|\s*\*\*(VR-\d{2})\*\*\s*\|\s*\*\*(.+?)\*\*\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|$"
        )
        for line in spec_path.read_text(encoding="utf-8").splitlines():
            match = pattern.match(line.strip())
            if not match:
                continue
            rule_id, name, definition, severity, action = match.groups()
            rules.append(
                {
                    "rule_id": rule_id.strip(),
                    "name": name.strip(),
                    "definition": definition.replace("`", "").strip(),
                    "severity": severity.replace("`", "").strip(),
                    "automated_action": action.replace("`", "").strip(),
                }
            )
        return rules

    def load_discovery_leads(self) -> list[dict[str, Any]]:
        """Return documented unverified discovery leads parsed from docs/sources/deferred-sources.md."""
        rejected_path = self.repo_root / "docs" / "sources" / "deferred-sources.md"
        has_moneyrecipe = False
        excerpt = ""
        if rejected_path.is_file():
            text = rejected_path.read_text(encoding="utf-8")
            if "moneyrecipe" in text.lower():
                has_moneyrecipe = True
                for line in text.splitlines():
                    if "moneyrecipe" in line.lower():
                        excerpt = line.strip(" |-")
                        break
        leads: list[dict[str, Any]] = []
        if has_moneyrecipe:
            leads.append(
                {
                    "lead_id": "lead_moneyrecipe",
                    "name": "Moneyrecipe",
                    "status": "UNVERIFIED_LEAD",
                    "excluded_from_production": True,
                    "source_tier": "unverified_discovery_lead",
                    "data_label": "UNVERIFIED_LEAD",
                    "reference_doc": "docs/sources/deferred-sources.md",
                    "summary": excerpt
                    or "Logged strictly as an unverified discovery lead; excluded from production ingestion and numeric trade totals.",
                    "reason": "Unverified source provenance, licensing, and terms of service. Strictly isolated from quantitative data.",
                }
            )
        return leads

    def load_formulas(self) -> list[dict[str, str]]:
        return [
            {
                "id": "unit_value_guard",
                "name": "Implied Unit Value (USD / native unit)",
                "expression": "source_or_derived_usd_value / quantity_1",
                "guard": "Suppressed (null) whenever quantity <= 0, missing, or quantity unit differs. Never converts kg <-> pieces.",
                "status_when_invalid": "incompatible_unit",
            },
            {
                "id": "missing_fx_rule",
                "name": "FX Conversion (USD Base)",
                "expression": "native_value * usd_per_native (period-average ECB/BIS)",
                "guard": "Source-provided USD takes precedence. When FX rate is missing, NEVER carry forward — mark incompatible_currency and leave USD null.",
                "status_when_invalid": "incompatible_currency",
            },
            {
                "id": "sym_pct_diff",
                "name": "Symmetric Percentage Difference (Mirror & Reconciliation)",
                "expression": "200 * (A - B) / (|A| + |B|)",
                "guard": "Trigger mirror review at |sym_pct_diff| >= 10.0%. Trigger annual-vs-months review at |sym_pct_diff| >= 5.0% (only with all 12 complete months).",
                "status_when_invalid": "missing / null denominator",
            },
            {
                "id": "hhi",
                "name": "Herfindahl-Hirschman Index (HHI)",
                "expression": "sum((share_i * 100)^2) for i in partners/reporters",
                "guard": "Range 0–10,000. <1,500 Unconcentrated; 1,500–2,500 Moderately concentrated; >2,500 Highly concentrated. Excludes aggregates (World) & non-positive rows.",
                "status_when_invalid": "not_computable when total <= 0",
            },
            {
                "id": "net_balance",
                "name": "Trade Balance (Net Exports)",
                "expression": "Exports (USD) - Imports (USD)",
                "guard": "Excludes re-exports by default (opt-in toggle). Nominal USD with 0 decimals in tables and 1 decimal in $M KPIs.",
                "status_when_invalid": "missing",
            },
        ]
