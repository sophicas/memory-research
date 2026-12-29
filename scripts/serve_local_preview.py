"""Run the restricted research view only on the loopback interface."""
import argparse
import sys
from pathlib import Path

import uvicorn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

if __name__ == "__main__":
    from memory_intel.api.app import create_app

    parser = argparse.ArgumentParser()
    parser.add_argument("--vintage", required=True)
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    app = create_app(local_preview=args.vintage)
    uvicorn.run(app, host="127.0.0.1", port=args.port, proxy_headers=False)
