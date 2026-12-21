"""Descriptive development metrics; no final inference or holdout."""
import numpy as np
import pandas as pd


def series_metrics(ret, equity, initial, annual=252, rf_bps=0):
    ret=pd.Series(ret,dtype=float)
    if len(ret)==0 or not np.isfinite(ret).all():
        raise ValueError("Returns must be finite and nonempty")
    eq=np.r_[initial,np.asarray(equity,float)]
    if (eq<=0).any() or not np.isfinite(eq).all():
        raise ValueError("Invalid NAV path")
    cum=float(eq[-1]/eq[0]-1)
    cagr=float((eq[-1]/eq[0])**(annual/len(ret))-1)
    vol=float(ret.std(ddof=1)*np.sqrt(annual)) if len(ret)>1 else 0.
    excess=ret-rf_bps/10000/annual
    std=float(excess.std(ddof=1)) if len(ret)>1 else 0.
    down=float(np.sqrt(np.mean(np.minimum(excess.to_numpy(),0.)**2)))
    dd=eq/np.maximum.accumulate(eq)-1.
    mdd=float(dd.min())
    return {"sessions":len(ret),"cumulative_return":cum,"annualized_return":cagr,
        "annualized_volatility":vol,"sharpe":float(excess.mean()/std*np.sqrt(annual)) if std>1e-12 else None,
        "sortino":float(excess.mean()/down*np.sqrt(annual)) if down>1e-12 else None,
        "max_drawdown":mdd,"calmar":float(cagr/abs(mdd)) if mdd<-1e-12 else None}


def summarize(result,cfg):
    p=cfg["portfolio"];d=result["daily"];t=result["trades"];orders=result["orders"]
    args=(p["initial_capital"],p["sessions_per_year"],p["annual_risk_free_bps"])
    net=series_metrics(d.net_return,d.net_equity,*args)
    gross=series_metrics(d.gross_return_same_trade_addback,d.gross_equity_same_trade_addback,*args)
    benchmark=d.benchmark_return.dropna()
    bench=series_metrics(benchmark,p["initial_capital"]*(1+benchmark).cumprod(),*args) if len(benchmark) else None
    return {"status":"PROVISIONAL_UNRESOLVED_EXIT" if len(result["unresolved"]) else "DEVELOPMENT_COMPLETE",
        "net":net,"gross_same_trade_cost_addback":gross,"benchmark_available_sessions":len(benchmark),
        "benchmark":bench,"leg_orders":int(len(orders)),"closed_pair_trades":int(len(t)),
        "unresolved_pairs":int(len(result["unresolved"])),
        "win_rate_closed_pairs":float((t.net_pnl_before_global_financing>0).mean()) if len(t) else None,
        "mean_holding_sessions":float(t.holding_sessions.mean()) if len(t) else None,
        "annualized_turnover":float(d.turnover_over_prior_nav.sum()*p["sessions_per_year"]/len(d)),
        "transaction_cost":float(d.transaction_cost.sum()),"short_borrow_cost":float(d.short_borrow_cost.sum()),
        "negative_cash_financing":float(d.negative_cash_financing.sum()),
        "max_marked_gross_exposure":float(d.gross_exposure.max()),
        "max_stale_legs":int(d.stale_legs.max()),"stale_mark_sessions":int((d.stale_legs>0).sum()),
        "blocked_exit_attempts":int(d.blocked_exits.sum()),"blocked_entry_attempts":int(d.blocked_entries.sum()),
        "blocked_rebalance_attempts":int(d.blocked_rebalances.sum())}
