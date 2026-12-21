"""Formation-only distance screen and Engle–Granger tests."""
from __future__ import annotations
from dataclasses import dataclass
import warnings

import numpy as np
import pandas as pd
from statsmodels.tsa.stattools import adfuller, coint

from .data import MarketData


@dataclass(frozen=True)
class Pair:
    y: str
    x: str
    distance: float
    pvalue: float | None = None
    beta: float | None = None

    @property
    def key(self):
        return f"{self.y}|{self.x}"


@dataclass
class Fold:
    number: int
    formation: pd.Timestamp
    test_dates: pd.DatetimeIndex


def make_folds(data: MarketData, cfg: dict, smoke=False) -> list[Fold]:
    r = cfg["research"]
    start, end = pd.Timestamp(r["development_start"]),pd.Timestamp(r["development_end_exclusive"])
    dates = data.close.index[(data.close.index >= start) & (data.close.index < end)]
    if len(dates) < 3:
        raise ValueError("Too few development sessions")
    folds = []
    for pos in range(0,len(dates)-1,r["test_days"]):
        formation = dates[pos]
        test = dates[pos+1:pos+1+r["test_days"]]
        if len(data.close.loc[:formation]) < r["train_days"]:
            raise ValueError("Insufficient formation history")
        if len(test) < 2:
            break
        folds.append(Fold(len(folds)+1,formation,test))
        if smoke and len(folds) >= r["smoke_folds"]:
            break
    if not folds:
        raise ValueError("No development folds")
    return folds


def ols(y, x):
    design = np.column_stack([np.ones(len(x)),x])
    coef, _, rank, _ = np.linalg.lstsq(design,y,rcond=None)
    if rank != 2 or not np.isfinite(coef).all():
        raise ValueError("Degenerate log-price regression")
    residual = y-design@coef
    return float(coef[0]), float(coef[1]), residual


def i1_check(log_price, lag, threshold):
    try:
        # Fixed lag and intercept; I(1) is a screening assumption, not proof.
        p_level = float(adfuller(log_price, maxlag=lag, regression="c", autolag=None)[1])
        p_diff = float(adfuller(np.diff(log_price), maxlag=lag, regression="c", autolag=None)[1])
        return (p_level > threshold and p_diff < threshold),p_level,p_diff
    except (ValueError, np.linalg.LinAlgError):
        return False,np.nan,np.nan


def disjoint(pairs: list[Pair], limit: int) -> list[Pair]:
    selected, used = [],set()
    for p in pairs:
        if p.y in used or p.x in used:
            continue
        selected.append(p)
        used.update((p.y,p.x))
        if len(selected) == limit:
            break
    return selected


def select_pairs(data: MarketData, fold: Fold, cfg: dict, smoke=False):
    r = cfg["research"]
    # All selection and liquidity computations stop at formation close.
    hist = data.close.loc[:fold.formation].tail(r["train_days"])
    mask = data.eligible.loc[fold.formation] & data.member.loc[fold.formation]
    notional = (data.provider_close.loc[hist.index] * data.volume.loc[hist.index]).median(axis=0)
    eligible = mask & hist.notna().all() & (hist.std() > 0) & (notional >= r["min_median_notional"][data.market])
    symbols = sorted(eligible.index[eligible])
    if len(symbols) < 2:
        return [],[],[],{"fold":fold.number,"formation":str(fold.formation.date()),"eligible_stocks":len(symbols),"possible_pairs":0,"screened":0,"coint_tested":0,"coint_passed":0}
    prices = hist[symbols].to_numpy(float)
    normalized = prices / prices[0]
    # All eligible pairs in the distance screen, bounded coint tests ranked by normalized SSD.
    squared = np.sum(normalized**2,axis=0)
    distances = np.maximum(squared[:,None]+squared[None,:]-2*(normalized.T@normalized),0)
    iy, ix = np.triu_indices(len(symbols), k=1)
    ss = distances[iy,ix]
    # stable tie ordering by symbol indices
    order = np.lexsort((ix,iy,ss))
    budget = r["smoke_candidate_budget"] if smoke else r["max_candidates"]
    candidates = [Pair(symbols[iy[k]],symbols[ix[k]],float(ss[k])) for k in order[:budget]]
    log = np.log(prices/prices[0])
    lookup = {s:i for i,s in enumerate(symbols)}
    i1 = {s:i1_check(log[:,i],r["adf_lag"],r["adf_p_threshold"]) for i,s in enumerate(symbols)}
    tests, passed = [],[]
    for p in candidates:
        y,x = log[:,lookup[p.y]],log[:,lookup[p.x]]
        rec = {"fold":fold.number,"formation":fold.formation.date().isoformat(),"y":p.y,"x":p.x,"distance":p.distance,
               "y_adf_level_p":i1[p.y][1],"y_adf_diff_p":i1[p.y][2],"x_adf_level_p":i1[p.x][1],"x_adf_diff_p":i1[p.x][2],
               "coint_p":np.nan,"coint_t":np.nan,"beta":np.nan,"screen_status":"not_tested_I1"}
        if i1[p.y][0] and i1[p.x][0]:
            try:
                a,b,resid = ols(y,x)
                if not r["beta_min"] <= b <= r["beta_max"] or float(np.std(resid,ddof=1)) < 1e-8:
                    rec.update(beta=b,screen_status="not_tested_hedge_or_residual")
                else:
                    with warnings.catch_warnings():
                        warnings.simplefilter("ignore",category=RuntimeWarning)
                        t,pval,_ = coint(y,x,trend="c",maxlag=r["adf_lag"],autolag=None)
                    rec.update(coint_t=float(t),coint_p=float(pval),beta=b,screen_status="raw_p_failed")
                    # Reject numerically collinear (nonfinite t), not a trading opportunity.
                    if np.isfinite(t) and np.isfinite(pval) and pval < r["coint_p_threshold"]:
                        rec["screen_status"]="raw_p_pass"
                        passed.append(Pair(p.y,p.x,p.distance,float(pval),b))
            except (ValueError,np.linalg.LinAlgError,FloatingPointError) as exc:
                rec["screen_status"]="test_error"
        tests.append(rec)
    dist=disjoint(candidates,r["max_pairs"])
    coin=disjoint(sorted(passed,key=lambda p:(p.pvalue,p.distance,p.y,p.x)),r["max_pairs"])
    return dist,coin,tests,{"fold":fold.number,"formation":fold.formation.date().isoformat(),"eligible_stocks":len(symbols),
        "possible_pairs":int(len(iy)),"screened":len(candidates),
        "coint_tested":sum(np.isfinite(t["coint_p"]) for t in tests),"coint_passed":len(passed),
        "distance_selected":len(dist),"cointegration_selected":len(coin)}
