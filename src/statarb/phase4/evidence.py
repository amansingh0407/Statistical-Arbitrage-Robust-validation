"""Authenticate completed research, aggregate only output evidence, never fit models."""
from __future__ import annotations
from pathlib import Path
import json
import math
import numpy as np
import pandas as pd
from statarb.utils import digest,read_yaml
from statarb.phase3.protocol import freeze_fingerprint,read_json,verify_artifacts,MARKETS,VALIDATION_COMPLETE,HOLDOUT_COMPLETE
from statarb.phase2.data import MODELS

STAGES=("development","validation","holdout")
LABELS={"development":"2018-2019","validation":"2020-2022","holdout":"2023-2025"}
NAMES={"india":"India","usa":"United States"}
MODELNAMES={"distance":"Distance","cointegration":"Cointegration","kalman":"Kalman filter"}


def authenticate(root:Path):
    """Read-only validation of protocol/evidence. Do not call authorize_holdout."""
    folder=root/"outputs"/"phase3"
    manifest=folder/"study_manifest.json"
    lock=folder/"holdout_lock.json";attempt=folder/"holdout_attempt.json"
    val=folder/"validation"/"summary.json";hold=folder/"holdout"/"summary.json"
    infos={x:read_json(p) for x,p in [("study",manifest),("lock",lock),("attempt",attempt),("validation",val),("holdout",hold)]}
    if infos["study"]["fingerprint"]!=freeze_fingerprint(root):
        raise ValueError("Frozen code, dependency versions or source evidence differ. Do not rerun the holdout.")
    study_hash=digest(manifest)
    if infos["lock"]["study_manifest_sha256"]!=study_hash or infos["lock"]["validation_summary_sha256"]!=digest(val):
        raise ValueError("Holdout lock does not match original study/validation")
    if infos["attempt"]["lock_sha256"]!=digest(lock):
        raise ValueError("Holdout attempt does not match lock")
    for stage,status in [("validation",VALIDATION_COMPLETE),("holdout",HOLDOUT_COMPLETE)]:
        obj=infos[stage]
        if obj["status"]!=status or obj["mode"]!="full" or obj["stage"]!=stage or set(obj["markets"])!=set(MARKETS):
            raise ValueError(f"Stage {stage} is not complete and full")
        if obj["study_manifest_sha256"]!=study_hash:
            raise ValueError(f"{stage} used a different manifest")
        verify_artifacts(root,obj)
        # Verify required aggregate and market evidence is listed, not merely present.
        required=[folder/stage/"comparison.csv",folder/stage/"primary_holm.csv"]
        for m in MARKETS:
            path=folder/stage/m
            required += [path/"summary.json",path/"baseline"/"formation_diagnostics.csv",path/"regimes.csv",path/"paired_differences.csv",path/"bootstrap.csv"]
            for case,models in [("baseline",MODELS),("by_corrected",("cointegration","kalman"))]:
                required += [path/case/model/name for model in models for name in ("metrics.json","daily.csv")]
        for p in required:
            rel=p.relative_to(root).as_posix()
            if rel not in obj["artifact_hashes"] or digest(p)!=obj["artifact_hashes"][rel]:
                raise ValueError(f"Required authenticated artifact missing: {rel}")
    return infos,{"study_manifest_sha256":study_hash,"holdout_lock_sha256":digest(lock),
                  "holdout_attempt_sha256":digest(attempt),"validation_summary_sha256":digest(val),
                  "holdout_summary_sha256":digest(hold),"development_summary_sha256":digest(root/"outputs"/"phase2"/"development"/"summary.json"),
                  "frozen_dependencies":infos["study"]["fingerprint"]["dependencies"],
                  "frozen_python":infos["study"]["fingerprint"]["python"],
                  "locked_at_utc":infos["lock"]["locked_at_utc"],"holdout_attempted_at_utc":infos["attempt"]["attempted_at_utc"],
                  "holdout_completed_at_utc":infos["holdout"]["completed_at_utc"]}


def records(path):
    return json.loads(pd.read_csv(path).to_json(orient="records",double_precision=15))


def number(x):
    if x is None:return None
    f=float(x)
    return f if math.isfinite(f) else None


def same(a,b):
    if a is None or b is None:return a is None and b is None
    return math.isclose(float(a),float(b),rel_tol=1e-9,abs_tol=1e-10)


def normalize(row,metric,stage,market,case,model):
    net=metric["net"]
    for key in ("cumulative_return","annualized_return","sharpe","max_drawdown"):
        if not same(row.get(key),net[key]):
            raise ValueError(f"Metric mismatch {stage}/{market}/{case}/{model}: {key}")
    for key,other in [("closed_trades","closed_pair_trades"),("unresolved","unresolved_pairs"),("selected_pairs","selected_pairs_total")]:
        if int(row[key])!=int(metric[other]):raise ValueError(f"Trade count mismatch: {key}")
    return {**row,"stage":stage,"market":market,"case":case,"model":model,
            "volatility":net["annualized_volatility"],"gross_addback_return":metric["gross_same_trade_cost_addback"]["cumulative_return"],
            "transaction_cost":metric["transaction_cost"],"borrow_cost":metric["short_borrow_cost"],
            "financing_cost":metric["negative_cash_financing"],"stale_mark_sessions":metric["stale_mark_sessions"],
            "benchmark_return":metric["benchmark"]["cumulative_return"] if metric.get("benchmark") else None,
            "benchmark_available_sessions":metric["benchmark_available_sessions"],
            "blocked_exit_attempts":metric["blocked_exit_attempts"],"blocked_entry_attempts":metric["blocked_entry_attempts"],
            "max_marked_gross_exposure":metric["max_marked_gross_exposure"]}


def curve(path,metric,initial):
    df=pd.read_csv(path)
    if not len(df) or not df.date.is_unique or not df.date.is_monotonic_increasing:
        raise ValueError(f"Invalid daily series {path.name}")
    net=df.net_equity.to_numpy(float)/initial
    gross=df.gross_equity_same_trade_addback.to_numpy(float)/initial
    if not np.isfinite(net).all() or (net<=0).any() or not np.isfinite(gross).all():
        raise ValueError("Invalid NAV path")
    peak=np.maximum.accumulate(np.r_[1.,net])[1:]
    dd=net/peak-1
    if not same(net[-1]-1,metric["net"]["cumulative_return"]) or not same(dd.min(),metric["net"]["max_drawdown"]):
        raise ValueError("Daily ledger disagrees with published metrics")
    if not same(gross[-1]-1,metric["gross_same_trade_cost_addback"]["cumulative_return"]):
        raise ValueError("Cost-addback path disagrees with metrics")
    return {"dates":df.date.astype(str).tolist(),"net":np.round(net,9).tolist(),
            "gross_addback":np.round(gross,9).tolist(),"drawdown":np.round(dd,9).tolist()}


def collect(root:Path,author:str):
    infos,provenance=authenticate(root)
    base=read_yaml(root/"configs"/"phase2.yaml")
    protocol=read_yaml(root/"configs"/"phase3.yaml")
    initial=base["portfolio"]["initial_capital"]
    comparison=[];curves={};stages={};inferences=[];formation=[];regimes=[];paired=[];bootstrap=[]
    dev=root/"outputs"/"phase2"/"development"
    devsummary=read_json(dev/"summary.json")
    for stage in STAGES:
        stages[stage]={}
        if stage!="development":
            folder=root/"outputs"/"phase3"/stage
            rows=records(folder/"comparison.csv")
            expected=76 if stage=="validation" else 10
            if len(rows)!=expected or len({(r["market"],r["case"],r["model"]) for r in rows})!=expected:
                raise ValueError(f"Expected {expected} unique {stage} rows")
            for r in records(folder/"primary_holm.csv"):
                inferences.append({**r,"stage":stage})
        for market in MARKETS:
            if stage=="development":
                folder=dev/market;summary=devsummary[market]
                market_rows=records(folder/"comparison.csv")
                if len(market_rows)!=3:raise ValueError("Incomplete Phase 2 comparison")
                stages[stage][market]={k:summary[k] for k in ("folds","evaluation_start","evaluation_end")}
                for r in market_rows:
                    model=r["model"];metric=summary["results"][model]
                    comparison.append(normalize(r,metric,stage,market,"baseline",model))
                    curves[f"{stage}/{market}/baseline/{model}"]=curve(folder/model/"daily.csv",metric,initial)
            else:
                mf=root/"outputs"/"phase3"/stage/market
                summary=infos[stage]["markets"][market]
                stages[stage][market]={k:summary[k] for k in ("folds","evaluation_start","evaluation_end")}
                stages[stage][market]["prefix_audit"]=summary.get("causal_prefix_audit")
                for r in rows:
                    if r["market"]!=market:continue
                    case,model=r["case"],r["model"]
                    metric=summary["results"][case][model]
                    comparison.append(normalize(r,metric,stage,market,case,model))
                    if case in ("baseline","by_corrected"):
                        disk=read_json(mf/case/model/"metrics.json")
                        if disk!=metric:raise ValueError("Model metrics differ from stage summary")
                        curves[f"{stage}/{market}/{case}/{model}"]=curve(mf/case/model/"daily.csv",metric,initial)
                for name,out in [("regimes",regimes),("paired_differences",paired),("bootstrap",bootstrap)]:
                    out.extend({**r,"stage":stage} for r in records(mf/f"{name}.csv"))
                formation.extend({**r,"stage":stage,"market":market} for r in records(mf/"baseline"/"formation_diagnostics.csv"))
    if len(inferences)!=12 or len(comparison)!=92 or len(curves)!=26:
        raise ValueError("Release results incomplete")
    # Ensure all six primary families are present in both periods.
    for stage in ("validation","holdout"):
        if {(x["market"],x["model"]) for x in inferences if x["stage"]==stage}!={(m,k) for m in MARKETS for k in MODELS}:
            raise ValueError("Missing primary hypothesis")
    ia=read_json(root/"outputs"/"phase1_calendar_repair"/"summary.json")
    us=read_json(root/"outputs"/"phase1_membership"/"usa"/"summary.json")
    ind=ia["india"]["membership"]
    coverage={"india":ind.get("yearly_coverage",[]),"usa":us.get("yearly_coverage",[])}
    data_quality={"india":{"status":ind["status"],"yearly":coverage["india"],"repair_date":ia.get("date"),
                           "repaired_day_coverage":ind.get("repaired_day_coverage")},
                  "usa":{"status":us["status"],"yearly":coverage["usa"]}}
    return {"schema_version":1,"title":"Statistical arbitrage under robust validation","author":author,
            "stages":stages,"comparison":comparison,"curves":curves,"inferences":inferences,"formation":formation,
            "regimes":regimes,"paired":paired,"bootstrap":bootstrap,"data_quality":data_quality,
            "provenance":provenance,"portfolio":base["portfolio"],"research":base["research"],"protocol":protocol}

def baseline(data,stage):
    return [r for r in data["comparison"] if r["stage"]==stage and r["case"]=="baseline"]
