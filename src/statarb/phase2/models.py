"""Causal model states, rolled from training data without future reads."""
from __future__ import annotations
from collections import deque

import numpy as np
import pandas as pd

from .selection import Pair, ols


def normalized_z(value, previous):
    a=np.asarray(previous,dtype=float)
    if len(a)<2:
        return np.nan
    sd=np.std(a,ddof=1)
    return float((value-np.mean(a))/sd) if np.isfinite(sd) and sd>1e-10 else np.nan


class SpreadModel:
    def __init__(self, kind: str, pair: Pair, training: pd.DataFrame, cfg: dict):
        self.kind=kind
        self.pair=pair
        self.r=cfg["research"]
        prices=training[[pair.y,pair.x]].to_numpy(float)
        if not np.isfinite(prices).all() or (prices<=0).any():
            raise ValueError("Models require complete positive formation prices")
        self.base=prices[0].copy()
        self.history=deque(maxlen=self.r["z_window"])
        scaled=prices/self.base
        y,x=np.log(scaled).T
        self.beta=1.
        if kind=="distance":
            self.history.extend((scaled[:,0]-scaled[:,1]).tolist())
        elif kind=="cointegration":
            self.alpha,self.beta,res=ols(y,x)
            self.history.extend(res.tolist())
        elif kind=="kalman":
            n=self.r["kalman_initial_obs"]
            a,b,res=ols(y[:n],x[:n])
            self.theta=np.array([a,b])
            design=np.column_stack([np.ones(n),x[:n]])
            self.R=max(float(np.var(res,ddof=2)),1e-8)
            self.P=(np.linalg.pinv(design.T@design) * self.R)+np.eye(2)*1e-10
            self.Q=np.diag([self.R*self.r["kalman_alpha_q"],self.R*self.r["kalman_beta_q"]])
            for yy,xx in zip(y[n:],x[n:]):
                innovation=self._kalman(yy,xx)
                self.history.append(innovation)
            self.beta=float(self.theta[1])
        else:
            raise ValueError(f"Unknown model {kind}")

    def _kalman(self,y,x):
        state=self.theta.copy()
        pred_p=self.P+self.Q
        h=np.array([1.,x])
        innovation=float(y-h@state)  # pre-update prediction error
        v=float(h@pred_p@h+self.R)
        if not np.isfinite(v) or v<=0:
            raise ValueError("Invalid Kalman innovation variance")
        gain=pred_p@h/v
        self.theta=state+gain*innovation
        joseph=np.eye(2)-np.outer(gain,h)
        self.P=joseph@pred_p@joseph.T+np.outer(gain,gain)*self.R
        self.P=(self.P+self.P.T)/2
        return innovation

    def observe(self,py,px):
        """At close t: calculate z from previous residuals, then add t."""
        if not (np.isfinite(py) and np.isfinite(px) and py>0 and px>0):
            if self.kind=="kalman":
                self.P=self.P+self.Q  # prediction-only when observations unavailable
            return np.nan,self.beta,np.nan
        scaled=np.array([py,px])/self.base
        if self.kind=="distance":
            spread=float(scaled[0]-scaled[1])
        else:
            y,x=np.log(scaled)
            if self.kind=="cointegration":
                spread=float(y-self.alpha-self.beta*x)
            else:
                spread=self._kalman(y,x)
                self.beta=float(self.theta[1])
        z=normalized_z(spread,self.history) if len(self.history)==self.r["z_window"] else np.nan
        self.history.append(spread)
        return z,self.beta,spread


def signal_direction(z, beta, direction, holding, r):
    """Signed long-spread/short-spread target; stops act only against the position."""
    if holding >= r["max_holding_sessions"] and direction:
        return 0,"max_holding"
    if not np.isfinite(beta) or not r["beta_min"] <= beta <= r["beta_max"]:
        return 0,"hedge_out_of_bounds"
    if not np.isfinite(z):
        return direction,"missing_signal"
    if direction==1:
        if z<=-r["stop_z"]:
            return 0,"stop"
        if z>=-r["exit_z"]:
            return 0,"mean_reversion_exit"
        return 1,"continue"
    if direction==-1:
        if z>=r["stop_z"]:
            return 0,"stop"
        if z<=r["exit_z"]:
            return 0,"mean_reversion_exit"
        return -1,"continue"
    if -r["stop_z"]<z<=-r["entry_z"]:
        return 1,"enter_long_spread"
    if r["entry_z"]<=z<r["stop_z"]:
        return -1,"enter_short_spread"
    return 0,"flat"
