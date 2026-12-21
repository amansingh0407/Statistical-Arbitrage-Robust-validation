"""Dependence-aware diagnostics; no claim that bootstrap p-values prove alpha."""
from __future__ import annotations
import numpy as np
import pandas as pd
from statsmodels.stats.multitest import multipletests

from statarb.phase2.selection import Pair, disjoint


def correct_pairs(rows, total, limit, alpha):
    """Full eligible-pair family, including every skipped test as p=1.

    BY is conservative under arbitrary dependence if marginal p-values are valid.
    Data-dependent candidate/I(1) screens and model misspecification remain caveats.
    """
    if total < len(rows):
        raise ValueError("Pair family cannot be smaller than the screened list")
    if not rows:
        return [], []
    p = np.ones(total)
    for i, row in enumerate(rows):
        value = row.get("coint_p", np.nan)
        if np.isfinite(value) and np.isfinite(row.get("coint_t",np.nan)):
            if not 0 <= value <= 1:
                raise ValueError("Invalid p-value")
            p[i] = value
    # Untested pairs explicitly included in multiplicity denominator.
    rejected, adjusted, _, _ = multipletests(p, alpha=alpha, method="fdr_by")
    emitted, candidates = [], []
    for i, row in enumerate(rows):
        valid = bool(np.isfinite(row.get("coint_t",np.nan)) and np.isfinite(row.get("coint_p",np.nan)))
        passed = bool(valid and rejected[i])
        emitted.append({**row, "family_size": int(total), "by_p_adjusted": float(adjusted[i]),
                        "by_reject": passed})
        if passed and row["screen_status"] == "raw_p_pass":
            candidates.append(Pair(row["y"],row["x"],float(row["distance"]),float(row["coint_p"]),float(row["beta"])))
    selected = disjoint(sorted(candidates, key=lambda p:(p.pvalue,p.distance,p.y,p.x)),limit)
    return selected, emitted


def circular_indices(n, block, reps, seed):
    if not 1 <= block <= n or reps < 1:
        raise ValueError("Invalid circular bootstrap dimensions")
    rng = np.random.default_rng(seed)
    starts = rng.integers(0,n,size=(reps,(n+block-1)//block))
    return ((starts[:,:,None]+np.arange(block))%n).reshape(reps,-1)[:,:n]


def bootstrap_mean(values, indices, annual, alpha, *, infer=True):
    """Percentile CI for annualized arithmetic mean and Sharpe; one-sided
    null-centred mean test. Resamples observed portfolio daily net returns, not
    underlying prices/refits; conditional on realised model/selection history.
    """
    v=np.asarray(values,dtype=float)
    if v.ndim!=1 or not len(v) or not np.isfinite(v).all() or indices.shape[1]!=len(v):
        raise ValueError("Require aligned finite daily returns")
    mean=float(v.mean())
    samples=v[indices]
    means=samples.mean(axis=1)
    sd=samples.std(axis=1,ddof=1)
    sr=np.divide(means*np.sqrt(annual),sd,out=np.full_like(means,np.nan),where=sd>1e-12)
    ci=np.quantile(means*annual,[alpha/2,1-alpha/2])
    # Degenerate paths (no return or constant return) are not evidence.
    available=bool(infer and np.std(v,ddof=1)>1e-12)
    p=float((1+np.count_nonzero((means-mean)>=mean-1e-15))/(len(means)+1)) if available else None
    sr_valid=sr[np.isfinite(sr)]
    sr_ci=np.quantile(sr_valid,[alpha/2,1-alpha/2]) if len(sr_valid) else [None,None]
    return {"annualized_arithmetic_mean":mean*annual,"mean_ci_low":float(ci[0]),"mean_ci_high":float(ci[1]),
            "sharpe_ci_low":float(sr_ci[0]) if sr_ci[0] is not None else None,
            "sharpe_ci_high":float(sr_ci[1]) if sr_ci[1] is not None else None,
            "raw_p_mean_gt_zero":p,"inference_available":available}


def holm_primary(rows, alpha, n_expected=6):
    """Correct across all six market × baseline model hypotheses, including
    unavailable paths as p=1. Rows must be prefiltered to the primary block."""
    if len(rows)!=n_expected:
        raise ValueError("Primary test family incomplete")
    p=[1.0 if r["raw_p_mean_gt_zero"] is None else r["raw_p_mean_gt_zero"] for r in rows]
    reject,adj,_,_=multipletests(p,alpha=alpha,method="holm")
    return [{**r,"holm_p":float(q),"holm_reject":bool(ok and r["inference_available"])}
            for r,q,ok in zip(rows,adj,reject)]


def diagnostics(data, daily, cfg, annual):
    """Predefined prior-session regimes plus ex-post data-quality strata."""
    s=cfg["sensitivity"]
    dates=pd.to_datetime(daily.index)
    b=data.benchmark.where(data.benchmark>0)
    ret=b.pct_change(fill_method=None)
    trend=(b/b.shift(s["benchmark_trend_sessions"])-1).shift(1).reindex(dates)
    vol=(ret.rolling(s["benchmark_vol_sessions"]).std(ddof=1)*np.sqrt(annual)).shift(1).reindex(dates)
    member=data.member.reindex(dates)
    quoted=(data.close.reindex(dates).notna() & member).sum(axis=1)
    coverage=(quoted/member.sum(axis=1).replace(0,np.nan)).to_numpy()
    df=pd.DataFrame({"date":dates,"net_return":daily.net_return.to_numpy(),
                     "trend":np.where(trend.isna(),"unavailable",np.where(trend>=0,"up","down")),
                     "volatility":np.where(vol.isna(),"unavailable",np.where(vol>=s["benchmark_high_vol"],"high","low")),
                     "screened_quote_coverage":coverage})
    df["coverage"]=np.where(np.isnan(coverage),"unavailable",np.where(coverage>=s["minimum_quote_fraction"],"high","low"))
    rows=[]
    for dimension in ("trend","volatility","coverage"):
        for group,g in df.groupby(dimension,sort=True):
            r=g.net_return.to_numpy()
            rows.append({"dimension":dimension,"regime":group,"sessions":len(r),
                         "mean_daily_return":float(r.mean()),"conditional_annualized_mean":float(r.mean()*annual),
                         "conditional_annualized_vol":float(r.std(ddof=1)*np.sqrt(annual)) if len(r)>1 else None})
    # Conservative post-hoc haircut on every stale-mark session, not an assumed executable exit.
    prior_nav=daily.net_equity.shift(1)
    prior_nav.iloc[0]=float(daily.net_equity.iloc[0]/(1+daily.net_return.iloc[0]))
    penalized=daily.net_return-s["stale_haircut_per_session"]*daily.stale_notional/prior_nav
    return df,rows,float((1+penalized).prod()-1)
