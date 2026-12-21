"""Run Phase 3 validation, then explicitly lock and run final holdout once."""
import argparse
from pathlib import Path
import sys
import pandas as pd
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/"src"))
from statarb.phase3.protocol import (MARKETS,settings,preregister,lock_holdout,authorize_holdout,
                                    VALIDATION_COMPLETE,HOLDOUT_COMPLETE)
from statarb.phase3.runner import run_market
from statarb.phase3.inference import holm_primary
from statarb.utils import digest,now_utc,write_csv,write_json


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stage",choices=["validation","lock","holdout"],default="validation")
    p.add_argument("--smoke",action="store_true",help="Validation-only quick integration check; cannot unlock holdout")
    args=p.parse_args()
    if args.smoke and args.stage!="validation":p.error("--smoke is validation-only")
    base,protocol=settings(ROOT)
    if args.stage=="lock":
        print(f"Holdout protocol locked: {lock_holdout(ROOT)}")
        return 0
    manifest=authorize_holdout(ROOT) if args.stage=="holdout" else preregister(ROOT)
    folder=ROOT/"outputs"/"phase3"/("smoke" if args.smoke else args.stage)
    # No silent overwrites of a completed full run.
    if not args.smoke and (folder/"summary.json").exists():
        raise ValueError("Full-stage summary already exists; review existing results")
    folder.mkdir(parents=True,exist_ok=True)
    summaries={};comparison=[]
    for market in MARKETS:
        try:
            report,rows=run_market(ROOT,market,args.stage,base,protocol,folder/market,args.smoke)
            summaries[market]=report;comparison.extend(rows)
        except Exception as exc:
            summaries[market]={"market":market,"status":"BLOCKED","error":str(exc)}
            print(f"[{market}] BLOCKED: {exc}",file=sys.stderr,flush=True)
    successful=all(r["status"]=="SIMULATION_COMPLETE" for r in summaries.values())
    primary=[]
    if all("bootstrap" in r for r in summaries.values()):
        inf=protocol["inference"]
        primary=holm_primary([x for r in summaries.values() for x in r["bootstrap"] if x["block_length"]==inf["primary_block"]],inf["alpha"])
        write_csv(pd.DataFrame(primary),folder/"primary_holm.csv")
    if comparison:write_csv(pd.DataFrame(comparison),folder/"comparison.csv")
    status=("SMOKE_COMPLETE" if args.smoke else VALIDATION_COMPLETE if args.stage=="validation" else HOLDOUT_COMPLETE) if successful else "REVIEW_REQUIRED"
    summary={"stage":args.stage,"mode":"smoke" if args.smoke else "full","status":status,
             "completed_at_utc":now_utc(),"study_manifest_sha256":digest(manifest) if manifest else None,
             "markets":summaries,"primary_holm":primary,
             "artifact_hashes":{str(f.relative_to(ROOT)).replace("\\","/"):digest(f) for f in sorted(folder.rglob("*")) if f.is_file() and f!=folder/"summary.json" and f.suffix in (".csv",".json")},
             "warning":"Simulation completion does not establish positive expected return, executable short borrowing, or unbiased history. Bootstrap inference is conditional and approximate."}
    write_json(folder/"summary.json",summary)
    print(f"Status: {status}\nResults: {folder/'summary.json'}",flush=True)
    return int(not successful)


if __name__=="__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"BLOCKED: {exc}",file=sys.stderr)
        sys.exit(1)
