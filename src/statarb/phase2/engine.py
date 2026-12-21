"""Shared event-driven, next-session-open long–short portfolio ledger."""
from __future__ import annotations
from dataclasses import dataclass, field
import numpy as np
import pandas as pd

from .data import MarketData
from .models import SpreadModel, signal_direction
from .selection import Fold, Pair


@dataclass
class State:
    pair: Pair
    fold: int
    model: SpreadModel
    q: np.ndarray = field(default_factory=lambda:np.zeros(2))
    marks: np.ndarray = field(default_factory=lambda:np.full(2,np.nan))
    active: bool = True
    pending_exit: bool = False
    desired: int = 0
    beta: float = 1.
    signal_date: pd.Timestamp|None = None
    reason: str = "no_signal"
    can_order: bool = False
    holding: int = 0
    episode: dict|None = None

    @property
    def names(self):
        return [self.pair.y,self.pair.x]

    @property
    def direction(self):
        return int(np.sign(self.q[0])) if self.held else 0

    @property
    def held(self):
        return bool((np.abs(self.q)>1e-12).any())

    @property
    def values(self):
        if not self.held:
            return np.zeros(2)
        if not np.isfinite(self.marks).all():
            raise ValueError("Held position lacks an initial valid mark")
        return self.q*self.marks


class Ledger:
    def __init__(self, cfg):
        self.p=cfg["portfolio"];self.r=cfg["research"]
        self.cash=float(self.p["initial_capital"])
        self.states=[]
        self.orders=[];self.episodes=[]
        self.fees=0.;self.borrow=0.;self.financing=0.;self.turnover=0.
        self.blocked_exits=0;self.blocked_entries=0;self.blocked_rebalances=0

    def equity(self):
        return self.cash+sum(float(s.values.sum()) for s in self.states)

    def gross(self, excluding=None):
        return sum(float(np.abs(s.values).sum()) for s in self.states if s is not excluding)

    def reset_day(self):
        self.fees=self.borrow=self.financing=self.turnover=0.
        self.blocked_exits=self.blocked_entries=self.blocked_rebalances=0

    def mark(self, row):
        stale=0; exposure=0.
        for s in self.states:
            if not s.held: continue
            v=row.reindex(s.names).to_numpy(float)
            good=np.isfinite(v)&(v>0)
            s.marks[good]=v[good]
            stale+=int((~good).sum())
            exposure+=float(np.abs(s.values[~good]).sum())
        return stale,exposure

    def trade(self,s,target,prices,date,reason,decision_date,timing):
        if not (np.isfinite(prices).all() and (prices>0).all()):
            raise ValueError("Cannot execute without both valid opening quotes")
        old_held=s.held
        delta=np.asarray(target,float)-s.q
        notionals=np.abs(delta*prices)
        if float(notionals.sum())<1e-7:
            return
        if timing=="prior_close" and not (decision_date is not None and pd.Timestamp(decision_date)<date):
            raise ValueError("Attempted same-session or undated close-signal execution")
        if not old_held:
            s.episode={"entry_date":date.date().isoformat(),"entry_direction":int(np.sign(target[0])),
                       "entry_gross":float(np.abs(target*prices).sum()),"cashflow":0.,"fees":0.,"borrow":0.}
            s.holding=0
        fee=notionals*self.p["transaction_bps"]/10000
        flow=float(-np.dot(delta,prices)-fee.sum())
        self.cash+=flow
        self.fees+=float(fee.sum())
        self.turnover+=float(notionals.sum())
        s.episode["cashflow"]+=flow; s.episode["fees"]+=float(fee.sum())
        for i,name in enumerate(s.names):
            if notionals[i]>1e-7:
                self.orders.append({"execution_date":date.date().isoformat(),
                    "decision_date":pd.Timestamp(decision_date).date().isoformat() if decision_date is not None else "",
                    "timing":timing,"fold":s.fold,"pair":s.pair.key,"symbol":name,
                    "reason":reason,"quantity_delta":float(delta[i]),"adjusted_open":float(prices[i]),
                    "traded_notional":float(notionals[i]),"transaction_cost":float(fee[i])})
        s.q=np.array(target,float)
        s.marks=np.array(prices,float)
        if old_held and not s.held:
            e=s.episode
            self.episodes.append({"fold":s.fold,"pair":s.pair.key,"entry_date":e["entry_date"],
                "exit_date":date.date().isoformat(),"direction":e["entry_direction"],"exit_reason":reason,
                "holding_sessions":s.holding,"entry_gross":e["entry_gross"],"transaction_cost":e["fees"],
                "borrow_cost":e["borrow"],"net_pnl_before_global_financing":e["cashflow"],
                "gross_pnl_same_trades":e["cashflow"]+e["fees"]+e["borrow"],
                "net_pnl_over_entry_gross":e["cashflow"]/e["entry_gross"]})
            s.episode=None;s.holding=0;s.pending_exit=False;s.desired=0;s.can_order=False

    def accrue(self):
        # Business-session approximation; not verified actual broker/borrow rates.
        for s in self.states:
            if not s.held:continue
            short=float(np.maximum(-s.values,0).sum())
            borrow=short*self.p["annual_short_borrow_bps"]/10000/self.p["sessions_per_year"]
            self.cash-=borrow; self.borrow+=borrow
            s.episode["cashflow"]-=borrow;s.episode["borrow"]+=borrow
        self.financing=max(-self.cash,0)*self.p["annual_negative_cash_bps"]/10000/self.p["sessions_per_year"]
        self.cash-=self.financing

    def target_qty(self,direction,beta,capital,prices):
        # Log-price beta approximates a dollar exposure ratio, not raw share count.
        dollars=np.array([direction,-direction*beta])*capital/(1+beta)
        return dollars/prices


def run_backtest(data: MarketData, folds: list[Fold], selections: dict[int,list[Pair]], kind: str, cfg: dict):
    if not folds:
        raise ValueError("No folds to simulate")
    r,p=cfg["research"],cfg["portfolio"]
    ledger=Ledger(cfg)
    dates=data.close.index[(data.close.index>=folds[0].formation)&(data.close.index<=folds[-1].test_dates[-1])]
    formation_map={f.formation:f for f in folds}
    last=dates[-1]
    prev_equity=float(p["initial_capital"])
    prev_date=dates[0]
    daily=[];signals=[];fold_log=[]
    for date in dates:
        ledger.reset_day()
        is_initial=date==dates[0]
        # OPEN: mark positions using actual observed opening quotes or last recorded
        # accounting mark. Missing quotes never generate fills.
        if not is_initial:
            ledger.mark(data.open.loc[date])
            nav_open=ledger.equity()
            if not np.isfinite(nav_open) or nav_open<=0:
                raise ValueError("Portfolio insolvent or invalid; no silent continuation")
            for s in ledger.states:
                if not s.held:continue
                membership_exit=not bool(data.member.loc[date,s.names].all())
                force_final=date==last
                if membership_exit or force_final:
                    s.pending_exit=True;s.desired=0;s.can_order=False
                    s.reason="membership_exit" if membership_exit else "scheduled_final_open"
                    s.signal_date=date if membership_exit else prev_date
                if s.pending_exit:
                    prices=data.open.loc[date,s.names].to_numpy(float)
                    if np.isfinite(prices).all() and (prices>0).all():
                        timing="pre_open_membership" if s.reason=="membership_exit" else "prior_close"
                        ledger.trade(s,np.zeros(2),prices,date,s.reason,s.signal_date,timing)
                    else:
                        ledger.blocked_exits+=1
            # Release old states only after paired liquidation succeeds.
            ledger.states=[s for s in ledger.states if s.active or s.held]
            # No order on final open after scheduled exits.
            if date!=last:
                for s in ledger.states:
                    if not s.active or s.pending_exit or not s.can_order or s.desired==0:
                        continue
                    if s.signal_date is None or s.signal_date>=date:
                        raise AssertionError("Order lacks prior-close decision")
                    prices=data.open.loc[date,s.names].to_numpy(float)
                    if not (np.isfinite(prices).all() and (prices>0).all() and data.member.loc[date,s.names].all()):
                        if s.held:ledger.blocked_rebalances+=1
                        else:ledger.blocked_entries+=1
                        continue
                    # Disjoint stock exposure across active/pending folds.
                    if any(other is not s and other.held and set(other.names)&set(s.names) for other in ledger.states):
                        if not s.held:ledger.blocked_entries+=1
                        continue
                    if not r["beta_min"]<=s.beta<=r["beta_max"]:
                        continue
                    before_equity=ledger.equity()
                    if before_equity<=0:raise ValueError("Portfolio equity nonpositive")
                    other_gross=ledger.gross(excluding=s)
                    available=max(0.,p["max_gross_at_order"]*before_equity-other_gross)
                    slot=p["target_gross"]*before_equity/r["max_pairs"]
                    cap=min(slot,available)
                    if cap<1e-7:
                        if s.held:
                            ledger.trade(s,np.zeros(2),prices,date,"gross_cap_reduction",s.signal_date,"prior_close")
                        continue
                    target=ledger.target_qty(s.desired,s.beta,cap,prices)
                    reason="daily_target_rebalance" if s.held else s.reason
                    ledger.trade(s,target,prices,date,reason,s.signal_date,"prior_close")
        # CLOSE: mark every position, accrue carrying costs, and produce next-open decisions.
        stale,stale_notional=ledger.mark(data.close.loc[date])
        if not is_initial:
            for s in ledger.states:
                if s.held:s.holding+=1
            ledger.accrue()
            equity=ledger.equity()
            if not np.isfinite(equity) or equity<=0:
                raise ValueError("Portfolio insolvent at close; no fabricated results")
            costs=ledger.fees+ledger.borrow+ledger.financing
            net_return=equity/prev_equity-1.
            # Same-trade cost addback, NOT a cost-free strategy resimulation.
            gross_addback=net_return+costs/prev_equity
            daily.append({"date":date.date().isoformat(),"cash":ledger.cash,"net_equity":equity,
                "net_return":net_return,"gross_return_same_trade_addback":gross_addback,
                "transaction_cost":ledger.fees,"short_borrow_cost":ledger.borrow,"negative_cash_financing":ledger.financing,
                "traded_notional":ledger.turnover,"turnover_over_prior_nav":ledger.turnover/prev_equity,
                "gross_exposure":ledger.gross()/equity,
                "net_exposure":sum(float(s.values.sum()) for s in ledger.states)/equity,
                "open_pairs":sum(s.held for s in ledger.states),
                "stale_legs":stale,"stale_notional":stale_notional,
                "blocked_exits":ledger.blocked_exits,"blocked_entries":ledger.blocked_entries,
                "blocked_rebalances":ledger.blocked_rebalances})
            prev_equity=equity
        if date in formation_map:
            fold=formation_map[date]
            for s in ledger.states:
                s.active=False;s.can_order=False;s.desired=0
                if s.held:
                    s.pending_exit=True;s.reason="fold_boundary";s.signal_date=date
            ledger.states=[s for s in ledger.states if s.held]
            # The model is fitted strictly through formation close, no test observations.
            train=data.close.loc[:date].tail(r["train_days"])
            for pair in selections.get(fold.number,[]):
                mod=SpreadModel(kind,pair,train,cfg)
                ledger.states.append(State(pair,fold.number,mod,beta=mod.beta))
            fold_log.append({"fold":fold.number,"formation":date.date().isoformat(),
                "test_start":fold.test_dates[0].date().isoformat(),"test_end":fold.test_dates[-1].date().isoformat(),
                "selected_pairs":len(selections.get(fold.number,[]))})
        elif date!=last:
            for s in ledger.states:
                if not s.active or s.pending_exit:continue
                y,x=data.close.loc[date,s.names].to_numpy(float)
                z,beta,spread=s.model.observe(y,x)
                desired,why=signal_direction(z,beta,s.direction,s.holding,r)
                if not data.member.loc[date,s.names].all():
                    desired=0;why="membership_removed_close"
                s.desired=desired;s.beta=beta;s.reason=why;s.signal_date=date
                s.pending_exit=s.held and desired==0
                s.can_order=bool(np.isfinite(z) and desired!=0 and not s.pending_exit)
                signals.append({"date":date.date().isoformat(),"fold":s.fold,"pair":s.pair.key,
                    "zscore":z,"hedge_beta":beta,"spread_or_innovation":spread,"held_direction":s.direction,
                    "desired_direction":desired,"reason":why})
        prev_date=date
    frame=pd.DataFrame(daily).set_index("date")
    bench=data.benchmark.pct_change(fill_method=None).reindex(pd.to_datetime(frame.index))
    frame["benchmark_return"]=bench.to_numpy()
    frame["gross_equity_same_trade_addback"]=p["initial_capital"]*(1+frame["gross_return_same_trade_addback"]).cumprod()
    # Keep unresolved positions explicit; marked metrics are provisional if any remain.
    unresolved=[{"pair":s.pair.key,"fold":s.fold,"direction":s.direction,
                 "quantity_y":float(s.q[0]),"quantity_x":float(s.q[1]),
                 "last_mark_y":float(s.marks[0]),"last_mark_x":float(s.marks[1]),"holding_sessions":s.holding,
                 "pending_reason":s.reason} for s in ledger.states if s.held]
    return {"daily":frame,"orders":pd.DataFrame(ledger.orders),"trades":pd.DataFrame(ledger.episodes),
            "signals":pd.DataFrame(signals),"folds":pd.DataFrame(fold_log),
            "unresolved":pd.DataFrame(unresolved)}
