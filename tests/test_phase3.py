"""Phase 3 synthetic tests; no fixture output is empirical research."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
from statsmodels.stats.multitest import multipletests

from statarb.phase2.data import MarketData
from statarb.phase3.data import load_market, PERIODS
from statarb.phase3.inference import correct_pairs,circular_indices,bootstrap_mean,holm_primary,diagnostics
from statarb.phase3.runner import make_folds,run_market,cases,selection_for
from statarb.phase3.protocol import settings,preregister,lock_holdout,authorize_holdout,VALIDATION_COMPLETE
from statarb.pipeline import write_panel
from statarb.utils import digest,write_json

ROOT=Path(__file__).resolve().parents[1]


def fixture(market="india",stage="validation"):
    dates=pd.bdate_range("2016-12-01",pd.Timestamp(PERIODS[stage][1])-pd.Timedelta(days=1))
    n=len(dates);rng=np.random.default_rng(263)
    prices={}
    for i in range(5):
        x=np.cumsum(rng.normal(0,.018,n))
        eps=np.zeros(n)
        for t in range(1,n):eps[t]=.4*eps[t-1]+rng.normal(0,.014)
        prices[f"X{i}"]=100*np.exp(x)
        prices[f"Y{i}"]=100*np.exp(.95*x+eps)
    close=pd.DataFrame(prices,index=dates)
    volume=pd.DataFrame(2_000_000.,index=dates,columns=close.columns)
    mask=pd.DataFrame(True,index=dates,columns=close.columns)
    benchmark=pd.Series(100*np.exp(np.cumsum(rng.normal(0,.009,n))),index=dates)
    return MarketData(market,close.copy(),close.copy(),close.copy(),volume,mask.copy(),mask.copy(),benchmark,{"test_fixture":True})


class Phase3Tests(unittest.TestCase):
    def setUp(self):self.base,self.protocol=settings(ROOT)

    def test_all_stage_dates_covered_without_overlap(self):
        for stage in PERIODS:
            d=fixture(stage=stage)
            folds=make_folds(d,stage,self.base)
            expected=d.close.index[(d.close.index>=PERIODS[stage][0])&(d.close.index<PERIODS[stage][1])]
            self.assertEqual(list(expected),[x for f in folds for x in f.test_dates])
            self.assertLess(folds[0].formation,expected[0])
            for a,b in zip(folds,folds[1:]):self.assertEqual(a.test_dates[-1],b.formation)
            self.assertTrue(all(f.formation<f.test_dates[0] for f in folds))

    def test_full_family_by(self):
        rows=[{"y":"A","x":"B","coint_p":1e-5,"coint_t":-6.,"beta":1.,"distance":1.,"screen_status":"raw_p_pass"},
              {"y":"C","x":"D","coint_p":.01,"coint_t":-3.5,"beta":1.,"distance":2.,"screen_status":"raw_p_pass"},
              {"y":"E","x":"F","coint_p":0.,"coint_t":-np.inf,"beta":1.,"distance":3.,"screen_status":"raw_p_failed"}]
        chosen,adjusted=correct_pairs(rows,100,5,.05)
        _,expected,_,_=multipletests([1e-5,.01]+[1.]*98,alpha=.05,method="fdr_by")
        np.testing.assert_allclose([x["by_p_adjusted"] for x in adjusted],expected[:3])
        self.assertEqual([p.key for p in chosen],["A|B"])
        self.assertFalse(adjusted[2]["by_reject"])
        self.assertEqual(adjusted[0]["family_size"],100)

    def test_circular_blocks_wrap_and_reproducibility(self):
        idx=circular_indices(53,7,500,42)
        np.testing.assert_array_equal(idx,circular_indices(53,7,500,42))
        self.assertTrue((idx>=0).all() and (idx<53).all())
        for j in range(1,53):
            if j%7:self.assertTrue(((idx[:,j]-idx[:,j-1])%53==1).all())

    def test_bootstrap_null_and_degenerate_guard(self):
        rng=np.random.default_rng(123)
        x=rng.normal(.002,.001,300)
        idx=circular_indices(len(x),20,1000,42)
        a=bootstrap_mean(x,idx,252,.05)
        self.assertLess(a["raw_p_mean_gt_zero"],.01)
        self.assertGreater(a["mean_ci_low"],0.)
        b=bootstrap_mean(np.zeros(len(x)),idx,252,.05)
        self.assertIsNone(b["raw_p_mean_gt_zero"])
        self.assertFalse(b["inference_available"])
        self.assertIsNone(bootstrap_mean(x,idx,252,.05,infer=False)["raw_p_mean_gt_zero"])

    def test_holm_family_includes_unavailable(self):
        rows=[{"raw_p_mean_gt_zero":p,"inference_available":p is not None} for p in [.001,.02,.04,.5,None,None]]
        h=holm_primary(rows,.05)
        self.assertAlmostEqual(h[0]["holm_p"],.006)
        self.assertTrue(h[0]["holm_reject"])
        self.assertFalse(h[1]["holm_reject"])
        self.assertEqual(h[-1]["holm_p"],1.)
        with self.assertRaises(ValueError):holm_primary(rows[:-1],.05)

    def test_regimes_do_not_use_current_benchmark(self):
        d=fixture();dates=d.close.index[-50:]
        daily=pd.DataFrame({"net_return":np.zeros(50),"net_equity":np.full(50,1e6),"stale_notional":np.zeros(50)},index=dates)
        a,_,_=diagnostics(d,daily,self.protocol,252)
        d.benchmark.loc[dates[-1]]*=10000
        b,_,_=diagnostics(d,daily,self.protocol,252)
        pd.testing.assert_frame_equal(a,b)
        daily.iloc[1,daily.columns.get_loc("stale_notional")]=100000
        self.assertAlmostEqual(diagnostics(d,daily,self.protocol,252)[2],-.001)

    def test_stage_loader_auth_and_cutoff(self):
        d=fixture("usa","holdout")
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);p=root/"panel"
            (root/"configs").mkdir()
            for market in ("india","usa"):
                (root/"configs"/f"{market}.yaml").write_text("benchmark_symbol: SPY\ncurrency: USD\n")
            for name,df in [("adj_close",d.close),("adj_open",d.open),("provider_close",d.provider_close),("volume",d.volume),
                            ("formation_eligible_mask",d.eligible.astype(int)),("tradable_spell_mask",d.member.astype(int)),
                            ("membership_identity_screen_mask",d.member.astype(int))]:
                write_panel(df,p/f"{name}.csv.gz")
            refs=pd.DataFrame({("SPY","adj_close"):d.benchmark})
            refs.columns=pd.MultiIndex.from_tuples(refs.columns)
            write_panel(refs,p/"references.csv.gz")
            meta={"status":"MEMBERSHIP_PRICE_AUDIT_COMPLETE_WITH_CAVEATS","processed_dir":"panel",
                  "panel_hashes":{x.name:digest(x) for x in p.glob("*.csv.gz")}}
            write_json(root/"outputs"/"phase1_membership"/"usa"/"summary.json",meta)
            write_json(root/"outputs"/"phase1_calendar_repair"/"summary.json",{"status":meta["status"],"india":{"membership":meta}})
            for market in ("india","usa"):
                loaded=load_market(root,market,"validation")
                self.assertLess(loaded.close.index.max(),pd.Timestamp("2023-01-01"))
                self.assertGreaterEqual(loaded.close.index.max(),pd.Timestamp("2022-12-25"))
            self.assertGreater(load_market(root,"usa","holdout").close.index.max(),pd.Timestamp("2025-12-01"))
            with (p/"adj_close.csv.gz").open("ab") as f:f.write(b"tamper")
            with self.assertRaises(ValueError):load_market(root,"usa","validation")

    def test_requires_lock_and_prevents_repeat(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);fingerprint={"files":{"example":"digest"}}
            with patch("statarb.phase3.protocol.freeze_fingerprint",return_value=fingerprint):
                manifest=preregister(root)
                with self.assertRaises(ValueError):authorize_holdout(root)
                with self.assertRaises(ValueError):lock_holdout(root)
                folder=root/"outputs"/"phase3"/"validation"
                artifact=folder/"comparison.csv";artifact.parent.mkdir(parents=True)
                artifact.write_text("test")
                report={"status":VALIDATION_COMPLETE,"mode":"full","markets":{"india":{},"usa":{}},
                        "study_manifest_sha256":digest(manifest),
                        "artifact_hashes":{str(artifact.relative_to(root)):digest(artifact)}}
                write_json(folder/"summary.json",report)
                lock_holdout(root)
                artifact.write_text("changed")
                with self.assertRaises(ValueError):authorize_holdout(root)
                artifact.write_text("test")
                self.assertEqual(authorize_holdout(root),manifest)
                with self.assertRaises(ValueError):authorize_holdout(root)

    def test_matched_universe_cap_and_reproducibility(self):
        d=fixture("usa")
        rng=np.random.default_rng(17)
        n=len(d.close)
        names=[f"S{i:02d}" for i in range(50)]
        prices=pd.DataFrame(100*np.exp(np.cumsum(rng.normal(0,.012,(n,len(names))),axis=0)),index=d.close.index,columns=names)
        d.close=prices;d.open=prices.copy();d.provider_close=prices.copy()
        d.volume=pd.DataFrame(2_000_000.,index=prices.index,columns=names)
        d.eligible=pd.DataFrame(True,index=prices.index,columns=names);d.member=d.eligible.copy()
        fold=make_folds(d,"validation",self.base,True)[0]
        a=selection_for(d,[fold],self.base,self.protocol,True,1049)
        b=selection_for(d,[fold],self.base,self.protocol,True,1049)
        self.assertEqual(len(a[4]),40)
        self.assertEqual(a[4],b[4])
        self.assertEqual(a[0],b[0])
        self.assertEqual(a[2][0]["possible_pairs"],780)
        self.assertTrue(d.eligible.loc[fold.formation].all())

    def test_fixed_cases_and_smoke_integration(self):
        holdout=[name for name,*_ in cases("holdout",self.base,self.protocol)]
        self.assertEqual(holdout,["baseline","by_corrected"])
        val=[name for name,*_ in cases("validation",self.base,self.protocol)]
        self.assertIn("cost_60bps",val);self.assertIn("entry_z_2.5",val);self.assertIn("matched_3079",val)
        protocol=deepcopy(self.protocol);protocol["inference"]["bootstrap_replicates"]=250
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);d=fixture("india")
            summary,rows=run_market(root,"india","validation",self.base,protocol,root/"out",True,supplied_data=d)
            self.assertEqual(summary["status"],"SIMULATION_COMPLETE")
            self.assertEqual(len(rows),8)
            self.assertEqual(summary["folds"],2)
            selections=pd.read_csv(root/"out"/"baseline"/"selected_pairs.csv")
            def only(model):
                return selections[selections.model==model].drop(columns="model").reset_index(drop=True)
            pd.testing.assert_frame_equal(only("kalman"),only("cointegration"))
            pd.testing.assert_frame_equal(only("kalman_by"),only("cointegration_by"))
            self.assertEqual(len(summary["bootstrap"]),6)
            self.assertEqual(summary["causal_prefix_audit"]["models_passed"],["distance","cointegration","kalman"])
            self.assertGreater(summary["results"]["baseline"]["distance"]["closed_pair_trades"],0)
            self.assertGreater(summary["results"]["cost_30bps"]["distance"]["transaction_cost"],
                               summary["results"]["baseline"]["distance"]["transaction_cost"])


if __name__=="__main__":unittest.main()
