"""Phase 2: execute development experiments only. Holdout remains locked."""
import argparse
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/"src"))
from statarb.phase2.data import load_settings
from statarb.phase2.runner import run_one
from statarb.utils import write_json


def main():
    p=argparse.ArgumentParser(description="Phase 2 development-only strategy and backtest")
    p.add_argument("--market",choices=["india","usa","both"],default="both")
    p.add_argument("--smoke",action="store_true",help="Two development folds with reduced candidate budget; integration only")
    args=p.parse_args()
    cfg=load_settings(ROOT)
    results={}
    for market in ("india","usa") if args.market=="both" else (args.market,):
        try:
            results[market]=run_one(ROOT,market,cfg,args.smoke)
        except Exception as e:
            results[market]={"market":market,"status":"BLOCKED","issues":[str(e)]}
            print(f"[{market}] BLOCKED: {e}",file=sys.stderr,flush=True)
    mode="smoke" if args.smoke else "development"
    out=ROOT/"outputs"/"phase2"/mode/"summary.json"
    write_json(out,results)
    print(f"Results: {out}",flush=True)
    return int(any(x["status"]!="DEVELOPMENT_RUN_COMPLETE" for x in results.values()))


if __name__=="__main__":
    sys.exit(main())
