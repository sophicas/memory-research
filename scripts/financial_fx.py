"""Build a separate FX reference artifact without writing to a data vintage."""
import json
from pathlib import Path
import sys
import time
from urllib.request import urlopen
from urllib.error import URLError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from memory_intel.financial_fx import collect, URL


def fetch(code):
    for attempt in range(3):
        try:
            with urlopen(f"{URL}?id={code}", timeout=35) as response:
                return response.read().decode("utf-8-sig")
        except (URLError, TimeoutError):
            if attempt == 2:
                raise
            time.sleep(3 * (attempt + 1))


if __name__ == "__main__":
    fx = collect(fetch)
    for currency, points in fx.items():
        print(currency, min(points), max(points), len(points))
    with Path("financial_fx.json").open("x", encoding="utf8") as f:
        json.dump(fx, f, allow_nan=False)
