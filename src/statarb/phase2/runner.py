"""Development experiment orchestration and reproducible exports."""
from __future__ import annotations
from pathlib import Path
import importlib.metadata
import json

import pandas as pd

from statarb.utils import digest, now_utc, write_csv, write_json
from .data import load_market, MODELS
from .selection import make_folds, select_pairs
from .engine import run_backtest
from .metrics import summarize

SCHEMAS = {
    "orders":["execution_date","decision_date","timing","fold","pair","symbol","reason","quantity_delta","adjusted_open","traded_notional","transaction_cost"],
    "trades":["fold","pair","entry_date","exit_date","direction","exit_reason","holding_sessions","entry_gross","transaction_cost","borrow_cost","net_pnl_before_global_financing","gross_pnl_same_trades","net_pnl_over_entry_gross"],
    "signals":["date","fold","pair","zscore","hedge_beta","spread_or_innovation","held_direction","desired_direction","reason"],
    "unresolved":["pair","fold","direction","quantity_y","quantity_x","last_mark_y","last_mark_x","holding_sessions","pending_reason"],
    "folds":["fold","formation","test_start","test_end","selected_pairs"],
}
CANDIDATE_COLS=["fold","formation","y","x","distance","y_adf_level_p","y_adf_diff_p","x_adf_level_p","x_adf_diff_p","coint_p","coint_t","beta","screen_status"]


def run_one(root: Path,market: str,cfg: dict,smoke=False, *, supplied_data=None):
    data=load_market(root,market,cfg) if supplied_data is None else supplied_data
    mode="smoke" if smoke else "development"
    out=root/"outputs"/"phase2"/mode/market
    out.mkdir(parents=True,exist_ok=True)
    folds=make_folds(data,cfg,smoke)
    print(f"[{market}] {mode}: {len(folds)} folds, {folds[0].test_dates[0].date()}–{folds[-1].test_dates[-1].date()}",flush=True)
    selected={m:{} for m in MODELS}
    screens=[];row_pairs=[];diag=[]
    for fold in folds:
        dist,coin,tests,info=select_pairs(data,fold,cfg,smoke)
        screens.extend(tests);diag.append(info)
        selected["distance"][fold.number]=dist
        selected["cointegration"][fold.number]=coin
        selected["kalman"][fold.number]=list(coin)
        for model, pairs in [("distance",dist),("cointegration",coin),("kalman",coin)]:
            for rank,pair in enumerate(pairs,1):
                row_pairs.append({"fold":fold.number,"formation":fold.formation.date().isoformat(),"model":model,
                    "rank":rank,"y":pair.y,"x":pair.x,"distance":pair.distance,"coint_raw_p":pair.pvalue,"static_beta":pair.beta})
        print(f"  Fold {fold.number}: {info['eligible_stocks']} stocks, {info['screened']} candidates, distance {len(dist)}, cointegration/Kalman {len(coin)}",flush=True)
    write_csv(pd.DataFrame(screens,columns=CANDIDATE_COLS),out/"candidate_screen.csv")
    write_csv(pd.DataFrame(row_pairs,columns=["fold","formation","model","rank","y","x","distance","coint_raw_p","static_beta"]),out/"selected_pairs.csv")
    write_csv(pd.DataFrame(diag),out/"formation_diagnostics.csv")
    results={}
    for model in MODELS:
        result=run_backtest(data,folds,selected[model],model,cfg)
        path=out/model
        for name,frame in result.items():
            if name=="daily":
                write_csv(frame.reset_index(),path/"daily.csv")
            else:
                write_csv(frame.reindex(columns=SCHEMAS[name]),path/f"{name}.csv")
        result_metrics=summarize(result,cfg)
        result_metrics["selected_pairs_total"]=sum(len(x) for x in selected[model].values())
        results[model]=result_metrics
        write_json(path/"metrics.json",result_metrics)
        # Print only counts/quality, not suggest that development metrics validate a strategy.
        print(f"  {model:15} pairs={result_metrics['selected_pairs_total']:3} closed={result_metrics['closed_pair_trades']:3} unresolved={result_metrics['unresolved_pairs']:2} status={result_metrics['status']}",flush=True)
    # Concise comparable table; all returns stored as decimal fractions.
    comparison=[]
    for model,m in results.items():
        comparison.append({"model":model,"status":m["status"],"selected_pairs":m["selected_pairs_total"],
            "closed_trades":m["closed_pair_trades"],"unresolved":m["unresolved_pairs"],
            "cumulative_return":m["net"]["cumulative_return"],"annualized_return":m["net"]["annualized_return"],
            "volatility":m["net"]["annualized_volatility"],"sharpe":m["net"]["sharpe"],"sortino":m["net"]["sortino"],
            "max_drawdown":m["net"]["max_drawdown"],"annualized_turnover":m["annualized_turnover"],
            "transaction_cost":m["transaction_cost"],"borrow_cost":m["short_borrow_cost"],
            "stale_mark_sessions":m["stale_mark_sessions"]})
    write_csv(pd.DataFrame(comparison),out/"comparison.csv")
    final={"market":market,"mode":mode,"status":"DEVELOPMENT_REVIEW_REQUIRED" if any(m["unresolved_pairs"] for m in results.values()) else "DEVELOPMENT_RUN_COMPLETE",
        "formation_start":folds[0].formation.date().isoformat(),"evaluation_start":folds[0].test_dates[0].date().isoformat(),
        "evaluation_end":folds[-1].test_dates[-1].date().isoformat(),"folds":len(folds),"source":data.provenance,
        "config_sha256":digest(root/"configs"/"phase2.yaml"),"dependencies":{x:importlib.metadata.version(x) for x in ["numpy","pandas","scipy","statsmodels"]},
        "results":results,"completed_at_utc":now_utc(),
        "file_hashes":{str(x.relative_to(out)):digest(x) for x in sorted(out.rglob("*.csv"))},
        "warning":"Development-only; raw unadjusted cointegration p-values, theoretical short borrow, adjusted-price units, residual historical missingness and stale marks. Not final research evidence."}
    write_json(out/"summary.json",final)
    return final
