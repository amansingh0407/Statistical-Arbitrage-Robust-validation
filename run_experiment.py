"""Phase 1 entry point. No strategy results are computed."""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from statarb.pipeline import run_market
from statarb.utils import write_json


def main():
    parser = argparse.ArgumentParser(description="StatArb Phase 1: fetch, validate and audit both markets")
    parser.add_argument("--market", choices=["india", "usa", "both"], default="both")
    parser.add_argument("--smoke", action="store_true", help="Run a short connectivity and price schema check")
    parser.add_argument("--intervals", action="store_true", help="Use documented membership CSV(s) instead of current snapshots")
    args = parser.parse_args()
    if args.smoke and args.intervals:
        parser.error("--smoke and --intervals are mutually exclusive")
    markets = ["india", "usa"] if args.market == "both" else [args.market]
    results = {}
    for market in markets:
        try:
            results[market] = run_market(ROOT, market, args.smoke, args.intervals)
        except Exception as exc:
            results[market] = {"market": market, "status": "BLOCKED", "issues": [str(exc)]}
            print(f"[{market}] BLOCKED: {exc}", file=sys.stderr, flush=True)
    folder = ROOT / "outputs" / ("smoke" if args.smoke else "phase1")
    write_json(folder / "summary.json", results)
    print(f"\nResults: {folder / 'summary.json'}")
    return int(any(r["status"] == "BLOCKED" for r in results.values()))


if __name__ == "__main__":
    sys.exit(main())
