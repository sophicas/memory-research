"""Research-only SEC coverage. A role is not a supplier link or a segment revenue label."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Candidate:
    cik: str
    legal_name: str
    ticker: str
    role: str
    form: str
    start: str
    end: str
    reference: str

    @property
    def accession(self):
        digits = self.reference.split("/")[-2]
        return f"{digits[:10]}-{digits[10:12]}-{digits[12:]}"


CANDIDATES = {
    "NVIDIA": Candidate(
        "0001045810", "NVIDIA Corporation", "NVDA", "accelerators",
        "10-K", "2025-01-27", "2026-01-25",
        "https://www.sec.gov/Archives/edgar/data/1045810/000104581026000021/nvda-20260125.htm"),
    "Amkor": Candidate(
        "0001047127", "Amkor Technology, Inc.", "AMKR", "packaging_test",
        "10-K", "2025-01-01", "2025-12-31",
        "https://www.sec.gov/Archives/edgar/data/1047127/000104712726000014/amkr-20251231.htm"),
    "Oracle": Candidate(
        "0001341439", "Oracle Corporation", "ORCL", "cloud_infrastructure",
        "10-K", "2025-06-01", "2026-05-31",
        "https://www.sec.gov/Archives/edgar/data/1341439/000119312526277521/orcl-20260531.htm"),
    "CoreWeave": Candidate(
        "0001769628", "CoreWeave, Inc.", "CRWV", "gpu_cloud",
        "10-K", "2025-01-01", "2025-12-31",
        "https://www.sec.gov/Archives/edgar/data/1769628/000176962826000104/crwv-20251231.htm"),
    "Silicon Motion": Candidate(
        "0001329394", "Silicon Motion Technology Corporation", "SIMO", "storage_controllers",
        "20-F", "2025-01-01", "2025-12-31",
        "https://www.sec.gov/Archives/edgar/data/1329394/000119312526197184/d17718d20f.htm"),
    "Nebius": Candidate(
        "0001513845", "Nebius Group N.V.", "NBIS", "gpu_cloud",
        "20-F", "2025-01-01", "2025-12-31",
        "https://www.sec.gov/Archives/edgar/data/1513845/000110465926052948/nbis-20251231x20f.htm"),
}


def annual_form(company):
    if company in CANDIDATES:
        return CANDIDATES[company].form
    return "20-F" if company == "ASML" else "10-K"


def review_summary(candidate, facts):
    """Index a reviewed revenue interval. Value checks remain separate from filing identity."""
    control = f"annual|{candidate.end}|{candidate.start}|Revenue|USD"
    status = "missing"
    if control in facts:
        status = "same_filing" if facts[control][1] == candidate.accession else "different_filing"
    periods = sorted(key.split("|")[1] for key in facts if "|Revenue|" in key)
    return dict(cik=candidate.cik, legal_name=candidate.legal_name, role=candidate.role,
                ticker=candidate.ticker, annual_form=candidate.form, reference=candidate.reference,
                first_revenue_end=periods[0] if periods else None, control_interval=control,
                filing_check=status, publication="held_for_review")
