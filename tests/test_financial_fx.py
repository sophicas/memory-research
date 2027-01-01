from datetime import date, timedelta
import pytest
from memory_intel.financial_fx import apply_financial_fx, parse_rates, window


def test_quotes_and_foreign_currency_direction():
    assert parse_rates("KRW","observation_date,DEXKOUS\n2025-10-01,1000\n2025-10-02,.") == {"2025-10-01": .001}
    assert parse_rates("EUR","DATE,DEXUSEU\n2026-01-02,1.1") == {"2026-01-02": 1.1}
    for raw in ("0", "-1", "inf", "nan", "10\n2025-10-01,20"):
        with pytest.raises(ValueError):
            parse_rates("TWD", "DATE,DEXTAUS\n2025-10-01," + raw)
    with pytest.raises(ValueError):
        parse_rates("JPY", "DATE,DEXKOUS\n2025-10-01,10")


@pytest.mark.parametrize("unit,label,basis,start,end", [
    ("KRW", "2025 Q3", "quarterly", "2025-07-01", "2025-09-30"),
    ("KRW", "2025 Q3", "ytd", "2025-01-01", "2025-09-30"),
    ("KRW", "2024", "annual", "2024-01-01", "2024-12-31"),
    ("JPY", "2026-03-31", "cash_flow_investing", "2025-04-01", "2026-03-31"),
    ("JPY", "2024-03-31", "annual", "2023-04-01", "2024-03-31"),
    ("TWD", "2024-02-01", "month", "2024-02-01", "2024-02-29"),
])
def test_fx_period(unit, label, basis, start, end):
    a,b,method = window(dict(metric="Revenue",period=label,basis=basis,unit=unit))
    assert (a.isoformat(),b.isoformat(),method) == (start,end,"average")


def test_fx_preserves_native_facts_and_refuses_gaps():
    points = {(date(2025,1,1)+timedelta(days=i)).isoformat(): .01 for i in range(90)}
    points["2025-03-31"] = .02
    def convert(series):
        rows = [dict(metric=m,period="2025 Q1",unit="KRW",value=900,basis="quarterly")
                for m in ("Revenue","Inventory")]
        rows += [dict(rows[0],unit="%"),dict(rows[0],unit="USD"),dict(rows[0],value=0)]
        payload = apply_financial_fx(dict(financial_fx={"KRW":series},financials=rows))
        assert "financial_fx" not in payload
        assert rows[0]["value"]==900 and "usd" not in rows[2] and "usd" not in rows[3]
        assert rows[4]["usd"] == 0
        return rows
    rows = convert(points)
    assert rows[0]["usd"] == pytest.approx(9.1)
    assert rows[1]["usd"] == 18
    assert rows[1]["fx"]["last"] == "2025-03-31"
    assert "usd" not in convert({k:v for k,v in points.items() if not k.startswith("2025-02")})[0]
    assert "usd" not in convert({"2025-02-28":.03})[1]
