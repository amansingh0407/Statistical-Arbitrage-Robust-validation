"""Synthetic and integration tests. No synthetic results are research findings."""
import copy
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from statarb.phase2.data import MarketData, load_market, load_settings
from statarb.phase2.selection import Fold, Pair, disjoint, make_folds, select_pairs
from statarb.phase2.models import SpreadModel, signal_direction, normalized_z
from statarb.phase2.engine import Ledger, State, run_backtest
from statarb.phase2.metrics import summarize
from statarb.phase2.runner import run_one
from statarb.pipeline import write_panel
from statarb.utils import digest,write_json

ROOT=Path(__file__).resolve().parents[1]


def synthetic(market="india"):
    dates=pd.bdate_range("2016-12-01","2019-12-31")
    rng=np.random.default_rng(2026)
    n=len(dates)
    prices={}
    # Independent random walks across pairs; each pair has mean-reverting residuals.
    for i in range(5):
        x=np.cumsum(rng.normal(0,.018,n))
        eps=np.zeros(n)
        for t in range(1,n):
            eps[t]=.40*eps[t-1]+rng.normal(0,.014)
        prices[f"X{i}"]=100*np.exp(x)
        prices[f"Y{i}"]=100*np.exp(.95*x+eps)
    close=pd.DataFrame(prices,index=dates)
    volume=pd.DataFrame(2_000_000.,index=dates,columns=close.columns)
    mask=pd.DataFrame(True,index=dates,columns=close.columns)
    return MarketData(market,close.copy(),close.copy(),close.copy(),volume,mask.copy(),mask.copy(),
                      pd.Series(100*np.exp(np.cumsum(rng.normal(0,.009,n))),index=dates),{"synthetic_test":True})


class ScriptedModel:
    """Scripted prior-close signal; actual engine accounting/execution tested."""
    def __init__(self,*args):
        self.beta=1.; self.n=0
    def observe(self,y,x):
        z=[-2.5,-1.,0.,0.,0.,0.][min(self.n,5)]
        self.n+=1
        return z,self.beta,z


class Phase2Tests(unittest.TestCase):
    def setUp(self):
        self.cfg=load_settings(ROOT)

    def test_holdout_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/"configs").mkdir()
            s=(ROOT/"configs"/"phase2.yaml").read_text().replace('development_end_exclusive: "2020-01-01"','development_end_exclusive: "2025-01-01"')
            (root/"configs"/"phase2.yaml").write_text(s)
            with self.assertRaises(ValueError):
                load_settings(root)

    def test_signed_signal_and_adverse_stop(self):
        r=self.cfg["research"]
        self.assertEqual(signal_direction(-2.5,1,0,0,r)[0],1)
        self.assertEqual(signal_direction(2.5,1,0,0,r)[0],-1)
        self.assertEqual(signal_direction(-5,1,0,0,r)[0],0)
        self.assertEqual(signal_direction(-4.1,1,1,4,r)[1],"stop")
        self.assertEqual(signal_direction(1,1,1,4,r)[1],"mean_reversion_exit")
        self.assertEqual(signal_direction(4.1,1,-1,4,r)[1],"stop")
        self.assertEqual(signal_direction(-2.5,1,1,r["max_holding_sessions"],r)[1],"max_holding")
        self.assertAlmostEqual(normalized_z(2,[0,1,2]),1.)

    def test_disjoint_stock_cap(self):
        pairs=[Pair("A","B",1),Pair("A","C",2),Pair("C","D",3),Pair("E","F",4)]
        self.assertEqual([p.key for p in disjoint(pairs,2)],["A|B","C|D"])

    def test_select_pairs_formation_only(self):
        data=synthetic()
        fold=make_folds(data,self.cfg,True)[0]
        d,c,t,info=select_pairs(data,fold,self.cfg,True)
        data.close.loc[data.close.index>fold.formation,"Y0"]*=1000
        data.eligible.loc[data.eligible.index>fold.formation,:]=False
        d2,c2,t2,info2=select_pairs(data,fold,self.cfg,True)
        self.assertEqual(d,d2);self.assertEqual(c,c2);self.assertEqual(info,info2)
        self.assertEqual(len(t),len(t2))
        self.assertGreater(len(d),0)
        self.assertGreater(len(c),0)

    def test_kalman_innovation_preupdate(self):
        d=synthetic();train=d.close.iloc[:252];pair=Pair("Y0","X0",1)
        model=SpreadModel("kalman",pair,train,self.cfg)
        y,x=d.close.loc[d.close.index[252],["Y0","X0"]]
        log=np.log(np.array([y,x])/model.base)
        expected=float(log[0]-np.array([1.,log[1]])@model.theta)
        before=list(model.history)
        z,beta,innovation=model.observe(y,x)
        self.assertAlmostEqual(innovation,expected)
        self.assertAlmostEqual(z,normalized_z(expected,before))
        self.assertTrue(np.isfinite(beta))
        self.assertTrue((np.linalg.eigvalsh(model.P)>-1e-10).all())

    def test_static_beta_is_fixed(self):
        d=synthetic();pair=Pair("Y0","X0",1)
        model=SpreadModel("cointegration",pair,d.close.iloc[:252],self.cfg)
        b=model.beta
        for y,x in d.close[["Y0","X0"]].iloc[252:260].to_numpy():
            model.observe(y,x)
        self.assertEqual(b,model.beta)

    def _engine_data(self):
        d=synthetic()
        cal=d.close.index
        formation=cal[260]; test=cal[261:269]
        # Engine integration fixture: no need for stationarity in scripted signal test.
        for f in (d.close,d.open):
            f.loc[test,["Y0","X0"]]=100.
        d.open.loc[test[2]:test[3],"Y0"]=110.
        d.close.loc[test[2]:test[3],"Y0"]=110.
        return d,Fold(1,formation,test),Pair("Y0","X0",1)

    def test_ledger_cost_accounting(self):
        d,fold,pair=self._engine_data()
        cfg=copy.deepcopy(self.cfg)
        cfg["portfolio"]["annual_short_borrow_bps"]=0
        cfg["portfolio"]["annual_negative_cash_bps"]=0
        with patch("statarb.phase2.engine.SpreadModel",ScriptedModel):
            result=run_backtest(d,[fold],{1:[pair]},"distance",cfg)
        orders=result["orders"];daily=result["daily"];trades=result["trades"]
        self.assertEqual(pd.Timestamp(orders.iloc[0].execution_date),fold.test_dates[1])
        self.assertTrue((pd.to_datetime(orders.execution_date)>pd.to_datetime(orders.decision_date)).all())
        self.assertTrue((orders.transaction_cost>0).all())
        expected_fees=float(orders.traded_notional.sum()*cfg["portfolio"]["transaction_bps"]/10000)
        self.assertAlmostEqual(expected_fees,float(daily.transaction_cost.sum()),places=6)
        self.assertEqual(len(trades),1)
        self.assertEqual(len(result["unresolved"]),0)
        self.assertAlmostEqual(daily.net_equity.iloc[-1]-cfg["portfolio"]["initial_capital"],
                               trades.net_pnl_before_global_financing.sum(),places=6)

    def test_blocked_exit_is_not_fabricated(self):
        d,fold,pair=self._engine_data()
        # Signal exits after third test close; next open for X unavailable.
        d.open.loc[fold.test_dates[3],"X0"]=np.nan
        d.close.loc[fold.test_dates[3],"X0"]=np.nan
        with patch("statarb.phase2.engine.SpreadModel",ScriptedModel):
            result=run_backtest(d,[fold],{1:[pair]},"distance",self.cfg)
        self.assertGreater(result["daily"].blocked_exits.sum(),0)
        self.assertGreater(result["daily"].stale_legs.sum(),0)
        self.assertEqual(result["trades"].iloc[0].exit_date,fold.test_dates[4].date().isoformat())
        self.assertFalse((result["orders"].execution_date==fold.test_dates[3].date().isoformat()).any())
        self.assertEqual(len(result["unresolved"]),0)

    def test_unresolved_terminal_position_flag(self):
        d,fold,pair=self._engine_data()
        d.open.loc[fold.test_dates[3]:,"X0"]=np.nan
        with patch("statarb.phase2.engine.SpreadModel",ScriptedModel):
            result=run_backtest(d,[fold],{1:[pair]},"distance",self.cfg)
        self.assertEqual(len(result["unresolved"]),1)
        self.assertEqual(summarize(result,self.cfg)["status"],"PROVISIONAL_UNRESOLVED_EXIT")

    def test_membership_forced_exit(self):
        d,fold,pair=self._engine_data()
        d.member.loc[fold.test_dates[2]:,"Y0"]=False
        with patch("statarb.phase2.engine.SpreadModel",ScriptedModel):
            result=run_backtest(d,[fold],{1:[pair]},"distance",self.cfg)
        self.assertEqual(result["trades"].iloc[0].exit_reason,"membership_exit")
        exits=result["orders"][result["orders"].reason=="membership_exit"]
        self.assertTrue((exits.timing=="pre_open_membership").all())

    def test_dynamic_and_static_share_selection_and_run(self):
        d=synthetic()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/"configs").mkdir()
            shutil.copyfile(ROOT/"configs"/"phase2.yaml",root/"configs"/"phase2.yaml")
            result=run_one(root,"india",self.cfg,True,supplied_data=d)
            pairs=pd.read_csv(root/"outputs"/"phase2"/"smoke"/"india"/"selected_pairs.csv")
            a=pairs[pairs.model=="cointegration"].drop(columns="model").reset_index(drop=True)
            b=pairs[pairs.model=="kalman"].drop(columns="model").reset_index(drop=True)
            self.assertGreater(len(a),0)
            pd.testing.assert_frame_equal(a,b)
            for m in ["distance","cointegration","kalman"]:
                self.assertGreater(result["results"][m]["closed_pair_trades"],0)
                self.assertEqual(result["results"][m]["unresolved_pairs"],0)
                self.assertEqual(result["results"][m]["status"],"DEVELOPMENT_COMPLETE")

    def test_authenticated_data_loader_slices_and_verifies(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);shutil.copytree(ROOT/"configs",root/"configs")
            d=synthetic("usa")
            future=pd.Timestamp("2023-01-03")
            p=root/"data"/"processed"/"membership"/"usa"/"fixture"
            for name,df in [("adj_close",d.close),("adj_open",d.open),("provider_close",d.provider_close),("volume",d.volume),
                            ("formation_eligible_mask",d.eligible.astype(int)),("tradable_spell_mask",d.member.astype(int)),
                            ("membership_identity_screen_mask",d.member.astype(int))]:
                df=df.copy();df.loc[future]=1
                write_panel(df,p/f"{name}.csv.gz")
            b=pd.DataFrame({("SPY","adj_close"):d.benchmark})
            b.columns=pd.MultiIndex.from_tuples(b.columns);b.loc[future]=1234.
            write_panel(b,p/"references.csv.gz")
            meta={"status":"MEMBERSHIP_PRICE_AUDIT_COMPLETE_WITH_CAVEATS","processed_dir":str(p.relative_to(root)),
                  "panel_hashes":{x.name:digest(x) for x in p.glob("*.csv.gz")}}
            write_json(root/"outputs"/"phase1_membership"/"usa"/"summary.json",meta)
            loaded=load_market(root,"usa",self.cfg)
            self.assertLess(loaded.close.index.max(),pd.Timestamp("2020-01-01"))
            with (p/"adj_close.csv.gz").open("ab") as f:f.write(b"tampered")
            with self.assertRaises(ValueError):
                load_market(root,"usa",self.cfg)

if __name__=="__main__":
    unittest.main()
