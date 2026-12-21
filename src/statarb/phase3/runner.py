"""Phase 3 walk-forward runner; baseline and all stress cases are predetermined."""
from __future__ import annotations
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import warnings
import numpy as np
import pandas as pd

from statarb.phase2.data import MODELS
from statarb.phase2.engine import run_backtest
from statarb.phase2.selection import Fold, select_pairs
from statarb.phase2.metrics import summarize
from statarb.phase2.runner import SCHEMAS, CANDIDATE_COLS
from statarb.utils import write_csv, write_json
from .data import PERIODS,load_market
from .inference import correct_pairs,circular_indices,bootstrap_mean,diagnostics


def make_folds(data, stage, base, smoke=False):
    start,end=map(pd.Timestamp,PERIODS[stage])
    idx=data.close.index
    test_dates=idx[(idx>=start)&(idx<end)]
    before=idx[idx<start]
    r=base["research"]
    if len(before)<r["train_days"] or len(test_dates)<2:
        raise ValueError("Insufficient formation or evaluation history")
    if (test_dates[0]-start).days>7 or (end-test_dates[-1]).days>7:
        raise ValueError("Phase 1 panel does not cover the requested stage")
    blocks=[test_dates[i:i+r["test_days"]] for i in range(0,len(test_dates),r["test_days"])]
    if len(blocks)>1 and len(blocks[-1])==1:
        blocks[-2]=blocks[-2].append(blocks[-1]);blocks.pop()
    if smoke:
        blocks=blocks[:r["smoke_folds"]]
    folds=[];form=before[-1]
    for n,block in enumerate(blocks,1):
        folds.append(Fold(n,form,block))
        form=block[-1]
    return folds


def selection_for(data, folds, cfg, protocol, smoke=False, matched=None):
    """Causal pair selection, optionally matched random universe at each formation."""
    selections={m:{} for m in (*MODELS,"cointegration_by","kalman_by")}
    screens=[]; diag=[]; pairs=[]; samples=[]
    r=cfg["research"]
    for f in folds:
        subset=data
        if matched is not None:
            hist=data.close.loc[:f.formation].tail(r["train_days"])
            eligible=(data.eligible.loc[f.formation]&data.member.loc[f.formation]&hist.notna().all()
                      & (hist.std()>0)&((data.provider_close.loc[hist.index]*data.volume.loc[hist.index]).median()>=r["min_median_notional"][data.market]))
            avail=sorted(eligible.index[eligible])
            rng=np.random.default_rng(np.random.SeedSequence([matched,f.number]))
            sample=sorted(rng.choice(avail,size=min(len(avail),protocol["sensitivity"]["matched_stock_cap"]),replace=False).tolist())
            mask=data.eligible.copy()
            mask.loc[f.formation,:]=False; mask.loc[f.formation,sample]=True
            subset=replace(data,eligible=mask)
            samples.extend({"fold":f.number,"symbol":s,"seed":matched} for s in sample)
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore",message="adfuller currently returns a plain tuple",category=FutureWarning)
            d,c,rows,info=select_pairs(subset,f,cfg,smoke)
        by,adjusted=correct_pairs(rows,info["possible_pairs"],r["max_pairs"],protocol["inference"]["pair_fdr_alpha"])
        screens.extend(adjusted)
        diag.append({**info,"by_rejected":sum(x["by_reject"] for x in adjusted),"by_selected":len(by)})
        for key,plist in [("distance",d),("cointegration",c),("kalman",c),("cointegration_by",by),("kalman_by",by)]:
            selections[key][f.number]=plist
            pairs.extend({"model":key,"fold":f.number,"formation":str(f.formation.date()),"rank":rank,
                          "y":p.y,"x":p.x,"raw_p":p.pvalue,"beta":p.beta,"distance":p.distance}
                         for rank,p in enumerate(plist,1))
    return selections,screens,diag,pairs,samples


def prefix_check_data(data,first,base,protocol,smoke,selections):
    """Independent prefix replay: later observations cannot change initial selection
    or previously executed orders. Exclude the truncated run's forced final open."""
    n=min(31,len(first.test_dates))
    if n<3:
        raise ValueError("Not enough dates for causal prefix audit")
    dates=first.test_dates[:n]
    short=replace(data,**{field:getattr(data,field).loc[:dates[-1]].copy()
                          for field in ("close","open","provider_close","volume","eligible","member","benchmark")})
    fold=Fold(first.number,first.formation,dates)
    selected=selection_for(short,[fold],base,protocol,smoke)[0]
    for model in selections:
        if [p.key for p in selections[model][first.number]]!=[p.key for p in selected[model][first.number]]:
            raise AssertionError("Pair selection changed when future sessions were removed")
    return short,fold,selected


def assert_prefix_replay(result,short,fold,selected,model,cfg):
    prefix=run_backtest(short,[fold],selected[model],model,cfg)
    cutoff=str(fold.test_dates[-1].date())
    cols=SCHEMAS["orders"]
    a=prefix["daily"].iloc[:-1]
    b=result["daily"].loc[a.index]
    pd.testing.assert_frame_equal(a,b,check_exact=False,check_dtype=False,rtol=1e-10,atol=1e-10)
    def before(r):
        df=r["orders"].reindex(columns=cols)
        return df.loc[df.execution_date.astype(str)<cutoff].reset_index(drop=True)
    pd.testing.assert_frame_equal(before(prefix),before(result),check_exact=False,check_dtype=False,rtol=1e-10,atol=1e-10)


def _save_selection(out,selection):
    _,screens,diag,pairs,samples=selection
    write_csv(pd.DataFrame(screens,columns=CANDIDATE_COLS+["family_size","by_p_adjusted","by_reject"]),out/"candidate_screen.csv")
    write_csv(pd.DataFrame(diag),out/"formation_diagnostics.csv")
    write_csv(pd.DataFrame(pairs,columns=["model","fold","formation","rank","y","x","raw_p","beta","distance"]),out/"selected_pairs.csv")
    if samples:
        write_csv(pd.DataFrame(samples),out/"matched_universe.csv")


def _save_result(result,metrics,path,full):
    for name,frame in result.items():
        if name=="daily":
            write_csv(frame.reset_index(),path/"daily.csv")
        elif full:
            write_csv(frame.reindex(columns=SCHEMAS[name]),path/f"{name}.csv")
    write_json(path/"metrics.json",metrics)


def cases(stage, base, protocol, smoke=False):
    """Stage 3 validation sensitivities fixed ex ante; holdout primary + BY only."""
    yield "baseline",base,None,MODELS
    yield "by_corrected",base,None,("cointegration_by","kalman_by")
    if stage=="holdout":
        return
    s=protocol["sensitivity"]
    for value in ([30.0] if smoke else s["transaction_bps"]):
        c=deepcopy(base);c["portfolio"]["transaction_bps"]=value
        yield f"cost_{value:g}bps",c,None,MODELS
    if smoke:return
    c=deepcopy(base);c["portfolio"]["annual_short_borrow_bps"]=s["high_borrow_bps"]
    yield "high_borrow",c,None,MODELS
    for key in ("entry_z","z_window"):
        for value in s[key]:
            c=deepcopy(base);c["research"][key]=value
            if not 0<=c["research"]["exit_z"]<c["research"]["entry_z"]<c["research"]["stop_z"]:
                raise ValueError("Invalid sensitivity thresholds")
            if c["research"]["train_days"]<=c["research"]["kalman_initial_obs"]+c["research"]["z_window"]:
                raise ValueError("Invalid sensitivity history")
            yield f"{key}_{value:g}",c,None,MODELS
    for seed in s["matched_seeds"]:
        yield f"matched_{seed}",base,seed,MODELS


def run_market(root,market,stage,base,protocol,out,smoke=False,*,supplied_data=None):
    data=load_market(root,market,stage) if supplied_data is None else supplied_data
    # Even a supplied synthetic fixture may not pass later dates into simulation.
    cutoff=pd.Timestamp(PERIODS[stage][1])
    if data.close.index.max()>=cutoff:
        raise ValueError("Data extends beyond stage cutoff")
    folds=make_folds(data,stage,base,smoke)
    print(f"[{market}] {stage}{' smoke' if smoke else ''}: {len(folds)} folds, {folds[0].test_dates[0].date()}–{folds[-1].test_dates[-1].date()}",flush=True)
    selection=selection_for(data,folds,base,protocol,smoke)
    _save_selection(out/"baseline",selection)
    short,short_fold,short_selection=prefix_check_data(data,folds[0],base,protocol,smoke,selection[0])
    prefix_passed=[]
    comparison=[];bootstrap_rows=[];regime_rows=[];paired=[];baseline_daily={};results={}
    annual=base["portfolio"]["sessions_per_year"];inf=protocol["inference"]
    blocks=[b for b in inf["block_lengths"] if b<=sum(len(f.test_dates) for f in folds)]
    if inf["primary_block"] not in blocks:raise ValueError("Primary bootstrap block exceeds sample")
    for name,cfg,matched,models in cases(stage,base,protocol,smoke):
        sel=selection if matched is None else selection_for(data,folds,cfg,protocol,smoke,matched)
        if matched is not None:_save_selection(out/name,sel)
        results[name]={}
        for key in models:
            model=key.removesuffix("_by")
            result=run_backtest(data,folds,sel[0][key],model,cfg)
            metric=summarize(result,cfg)
            metric["selected_pairs_total"]=sum(len(v) for v in sel[0][key].values())
            metric["status"]="PROVISIONAL_UNRESOLVED_EXIT" if metric["unresolved_pairs"] else (
                              "NO_CLOSED_TRADES" if not metric["closed_pair_trades"] else "SIMULATION_COMPLETE")
            daily=result["daily"]
            # Stage/date parity is mandatory for paired comparisons.
            expected=pd.DatetimeIndex([d for f in folds for d in f.test_dates])
            if not pd.to_datetime(daily.index).equals(expected):
                raise AssertionError("Backtest days differ from frozen evaluation calendar")
            full=name in ("baseline","by_corrected")
            _save_result(result,metric,out/name/model,full)
            results[name][model]=metric
            row={"market":market,"case":name,"model":model,"status":metric["status"],
                 "selected_pairs":metric["selected_pairs_total"],"closed_trades":metric["closed_pair_trades"],
                 "unresolved":metric["unresolved_pairs"],"stale_mark_sessions":metric["stale_mark_sessions"],
                 "annualized_turnover":metric["annualized_turnover"],"transaction_cost":metric["transaction_cost"],
                 "borrow_cost":metric["short_borrow_cost"],
                 "cumulative_return":metric["net"]["cumulative_return"],"annualized_return":metric["net"]["annualized_return"],
                 "sharpe":metric["net"]["sharpe"],"max_drawdown":metric["net"]["max_drawdown"],
                 "gross_addback_return":metric["gross_same_trade_cost_addback"]["cumulative_return"],
                 "max_marked_gross_exposure":metric["max_marked_gross_exposure"]}
            if name=="baseline":
                assert_prefix_replay(result,short,short_fold,short_selection,model,cfg)
                prefix_passed.append(model)
                regime_daily,regimes,penalized=diagnostics(data,daily,protocol,annual)
                write_csv(regime_daily,out/name/model/"regime_daily.csv")
                row["stale_haircut_return"]=penalized
                regime_rows.extend({"market":market,"model":model,**x} for x in regimes)
                baseline_daily[model]=daily.net_return.to_numpy()
                for block in blocks:
                    # Share identical resample dates for all models within a market.
                    idx=circular_indices(len(daily),block,inf["bootstrap_replicates"],inf["seed"]+block)
                    eligible=metric["unresolved_pairs"]==0 and metric["stale_mark_sessions"]==0 and metric["closed_pair_trades"]>0
                    b=bootstrap_mean(daily.net_return.to_numpy(),idx,annual,inf["alpha"],infer=eligible)
                    bootstrap_rows.append({"market":market,"model":model,"block_length":block,**b})
            comparison.append(row)
        print(f"  {name}: "+", ".join(f"{m} {v['closed_pair_trades']} trades/{v['unresolved_pairs']} unresolved" for m,v in results[name].items()),flush=True)
    # Paired difference uses same date indices and is descriptive, not an additional primary test.
    for block in blocks:
        n=len(baseline_daily["kalman"])
        idx=circular_indices(n,block,inf["bootstrap_replicates"],inf["seed"]+block)
        for comparator in ("distance","cointegration"):
            b=bootstrap_mean(baseline_daily["kalman"]-baseline_daily[comparator],idx,annual,inf["alpha"],infer=False)
            # Sharpe of difference is not difference in strategy Sharpes.
            paired.append({"market":market,"contrast":f"kalman_minus_{comparator}","block_length":block,
                           **{k:v for k,v in b.items() if k.startswith("mean_ci") or k=="annualized_arithmetic_mean"}})
    write_csv(pd.DataFrame(comparison),out/"comparison.csv")
    write_csv(pd.DataFrame(bootstrap_rows),out/"bootstrap.csv")
    write_csv(pd.DataFrame(regime_rows),out/"regimes.csv")
    write_csv(pd.DataFrame(paired),out/"paired_differences.csv")
    # Primary + BY unresolved exits block sign-off; any sensitivity unresolved stays visible.
    unresolved=sum(v["unresolved_pairs"] for c in results.values() for v in c.values())
    summary={"market":market,"stage":stage,"folds":len(folds),"mode":"smoke" if smoke else "full",
             "evaluation_start":str(folds[0].test_dates[0].date()),"evaluation_end":str(folds[-1].test_dates[-1].date()),
             "source":data.provenance,"results":results,"bootstrap":bootstrap_rows,
             "causal_prefix_audit":{"models_passed":prefix_passed,"tested_sessions":len(short_fold.test_dates)-1,
                                     "boundary":"truncated terminal liquidation excluded"},
             "unresolved_across_all_cases":unresolved,
             "status":"REVIEW_REQUIRED" if unresolved else "SIMULATION_COMPLETE"}
    write_json(out/"summary.json",summary)
    return summary,comparison
