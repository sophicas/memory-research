"""Validate config/company/company_master.yaml structure and completeness."""

from __future__ import annotations

from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
COMPANY_MASTER_PATH = REPO_ROOT / "config" / "company" / "company_master.yaml"

EXPECTED_COMPANIES = {
    "samsung_electronics",
    "sk_hynix",
    "micron",
    "kioxia",
    "sandisk",
    "western_digital",
    "nanya_technology",
    "winbond_electronics",
    "cxmt",
    "ymtc",
}

REQUIRED_FIELDS = (
    "company_id",
    "canonical_name",
    "legal_entity",
    "parent_entity",
    "country",
    "ownership_notes",
    "jv_notes",
    "product_roles",
    "dram_exposure",
    "nand_exposure",
    "hbm_exposure",
    "source_url",
    "source_note",
    "confidence",
)


def test_company_master_contains_all_required_manufacturers_and_fields() -> None:
    assert COMPANY_MASTER_PATH.is_file(), f"Missing {COMPANY_MASTER_PATH}"
    data = yaml.safe_load(COMPANY_MASTER_PATH.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    assert data.get("schema_version") == "1.0.0"

    companies = data.get("companies")
    assert isinstance(companies, list)
    ids = [c.get("company_id") for c in companies]
    assert len(ids) == len(set(ids)), "Duplicate company_id entries found"
    assert EXPECTED_COMPANIES.issubset(set(ids))

    for company in companies:
        for field in REQUIRED_FIELDS:
            assert field in company, f"Company {company.get('company_id')} missing {field}"
        assert isinstance(company["product_roles"], list) and company["product_roles"]
        assert isinstance(company["dram_exposure"], bool)
        assert isinstance(company["nand_exposure"], bool)
        assert isinstance(company["hbm_exposure"], bool)
        assert str(company["source_url"]).startswith("https://")
        assert str(company["source_note"]).strip()
        assert company["confidence"] in {"high", "medium", "low"}


def test_flash_separation_matches_sec_issuer_registry():
    from memory_intel.orchestration.context import SEC_ISSUERS

    issuers = dict(SEC_ISSUERS)
    rows = yaml.safe_load(COMPANY_MASTER_PATH.read_text(encoding="utf-8"))["companies"]
    companies = {r["company_id"]: r for r in rows}
    assert "sandisk_wdc" not in companies
    flash = companies["sandisk"]
    hdd = companies[flash["former_parent_company_id"]]
    assert flash["separation_date"] == "2025-02-21"
    assert flash["nand_exposure"] and not hdd["nand_exposure"]
    for row, ticker in [(flash, "SNDK"), (hdd, "WDC")]:
        assert row["ticker"] == ticker
        assert issuers[row["sec_cik"]] == row["canonical_name"]
