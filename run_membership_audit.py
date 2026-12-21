"""Run the historical-membership upgrade from the existing Phase 1 project root."""
from pathlib import Path
import sys
import argparse

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
from statarb.historical_membership import run_membership_market
from statarb.utils import write_json

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--market", choices=["india", "usa", "both"], default="both")
    p.add_argument("--prepare-only", action="store_true", help="Validate bundled membership sources without accessing price data")
    p.add_argument("--retry-failed", action="store_true", help="Retry supplemental symbols previously unavailable")
    args = p.parse_args()
    markets = ("india", "usa") if args.market == "both" else (args.market,)
    results = {}
    for market in markets:
        try:
            results[market] = run_membership_market(ROOT, market, prepare_only=args.prepare_only, retry_failed=args.retry_failed)
        except Exception as exc:
            results[market] = {"market": market, "status": "BLOCKED", "issues": [str(exc)]}
            print(f"[{market}] BLOCKED: {exc}", file=sys.stderr)
    path = ROOT / "outputs" / "phase1_membership" / ("preparation_summary.json" if args.prepare_only else "summary.json")
    write_json(path, results)
    print(f"Results: {path}")
    return int(any(x["status"] in {"BLOCKED", "MEMBERSHIP_PRICE_AUDIT_REVIEW_REQUIRED"} for x in results.values()))

if __name__ == "__main__":
    sys.exit(main())
