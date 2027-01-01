from memory_intel.orchestration.company_coverage import company_coverage


def fact(**overrides):
    row = dict(company="Micron", source="SEC", scope="consolidated", unit="USD",
               period="2025-03-31", start="2025-01-01", basis="quarterly", metric="Revenue", value=0)
    return row | overrides


def test_no_substring_matches_and_no_placeholders():
    report = company_coverage([fact(company="Micron Technology"), fact(company="Samsung Heavy Industries"),
                               fact(company="Western Digital / Sandisk"), fact(company="Kioxia", value=None),
                               fact(company="SK hynix", value=float("nan"))])
    assert "Micron" not in report["missing_required"]
    assert set(report["missing_required"]) == {"Samsung Electronics", "SK hynix", "Western Digital", "Sandisk", "Kioxia"}
    assert len(report["unknown"]) == 2
    assert "ASML" in report["absent"]


def test_intervals_do_not_bridge_sources_or_use_ytd_as_a_quarter():
    rows = [fact(), fact(period="2025-09-30", start="2025-07-01"),
            fact(period="2025-06-30", start="2025-04-01", source="issuer"),
            fact(period="2025-06-30", basis="ytd"), fact(period="2025-06-30")]
    issuer = company_coverage(rows)["issuers"]["Micron"]
    assert issuer["invalid"] == 1
    assert issuer["no_revenue_bases"] == ["annual"]
    quarter = next(s for s in issuer["metrics"]["Revenue"] if s["source"] == "SEC" and s["basis"] == "quarterly")
    assert quarter["gaps"] == [dict(previous_end="2025-03-31", next_start="2025-07-01", days=91)]


def test_match_financial_basis_units_scope_and_closing_balance():
    rows = [fact(), fact(metric="Inventory", basis="annual", start=None),
            fact(metric="Cash", period="2025-03-30"), fact(metric="R&D", scope="segment"),
            fact(metric="Capex", unit="EUR"), fact(metric="FCF", start="2025-01-02"),
            fact(metric="Gross profit"), fact(metric="Gross profit", value=10),
            fact(metric="Noncurrent long-term debt"), fact(metric="Operating income", value=-12)]
    issuer = company_coverage(rows)["issuers"]["Micron"]
    interval, = issuer["incomplete_intervals"]
    missing = interval["missing_or_conflicting"]
    assert {"Cash", "R&D", "Capex", "FCF", "Gross profit", "Total debt"} <= set(missing)
    assert {"Revenue", "Inventory", "Operating income"}.isdisjoint(missing)
    assert issuer["metrics"]["Gross profit"][0]["conflicts"] == ["2025-03-31"]


def test_legacy_tw_and_dart_intervals_are_not_double_counted():
    legacy = dict(company="旺宏", source="filings_tw_mops", unit="TWD thousands", value=15,
                  metric="Revenue (YTD)", period="2025 Q3")
    report = company_coverage([legacy, legacy, fact(company="SK hynix", period="2025 Q4",
                              start=None, unit="KRW"), fact(company="Phison", basis="month",
                              period="2026-11-01", unit="TWD", start=None)])
    tw, = report["issuers"]["Macronix"]["metrics"]["Revenue"]
    assert (tw["basis"], tw["intervals"], tw["last_end"]) == ("ytd", 1, "2025-09-30")
    assert report["issuers"]["SK hynix"]["incomplete_intervals"][0]["start"] == "2025-10-01"
    assert report["issuers"]["Phison"]["no_revenue_bases"] == ["annual", "quarterly"]
