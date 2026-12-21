"""Synthetic publication regression checks (no real data or holdout execution)."""
from pathlib import Path
import json
import tempfile
import unittest
import numpy as np
import pandas as pd
from pypdf import PdfReader
from statarb.utils import digest,write_json
from statarb.phase4.evidence import curve
from statarb.phase4.release import embed,verify_release
from statarb.phase4.paper import build_paper

class Phase4Tests(unittest.TestCase):
    def test_inert_dashboard_json(self):
        hostile={"author":"</script><script>alert(1)</script>","metric":None}
        html=embed('<script type="application/json">__EVIDENCE_JSON__</script>',hostile)
        self.assertEqual(html.count("</script>"),1)
        self.assertEqual(json.loads(html.split(">",1)[1].rsplit("</script>",1)[0]),hostile)
        with self.assertRaises(ValueError):embed("No placeholder",hostile)

    def test_ledger_matches_metrics_and_inactive_valid(self):
        with tempfile.TemporaryDirectory() as td:
            f=Path(td)/"daily.csv"
            pd.DataFrame({"date":["2023-01-01","2023-01-02"],"net_equity":[100.,100.],"gross_equity_same_trade_addback":[100.,100.]}).to_csv(f,index=False)
            metric={"net":{"cumulative_return":0.,"max_drawdown":0.},"gross_same_trade_cost_addback":{"cumulative_return":0.}}
            self.assertEqual(curve(f,metric,100)["drawdown"],[0.,0.])
            metric["net"]["cumulative_return"]=.1
            with self.assertRaises(ValueError):curve(f,metric,100)

    def test_paper_and_release_tampering(self):
        """Negative-outcome/zero-trade fixture exercises actual report layout."""
        d={"title":"Statistical arbitrage under robust validation","author":"Synthetic test",
           "portfolio":{},"research":{},"provenance":{k:"a"*64 for k in ("study_manifest_sha256","validation_summary_sha256","holdout_lock_sha256","holdout_summary_sha256")},
           "data_quality":{"india":{"yearly":[],"repair_date":"2025-03-18"},"usa":{"yearly":[]}},"stages":{},"comparison":[],"curves":{},"inferences":[]}
        models=["distance","cointegration","kalman"]
        cases=["baseline","cost_5bps","cost_30bps","cost_60bps","high_borrow","entry_z_1.5","entry_z_2.5","z_window_40","z_window_90","matched_1049","matched_2053","matched_3079","by_corrected"]
        for stage in ("development","validation","holdout"):
            d["stages"][stage]={m:{"folds":12} for m in ("india","usa")}
            for m in ("india","usa"):
                for case in (cases if stage=="validation" else ["baseline","by_corrected"] if stage=="holdout" else ["baseline"]):
                    for model in models:
                        if case=="by_corrected" and model=="distance":continue
                        inactive=case=="by_corrected"
                        d["comparison"].append({"stage":stage,"market":m,"case":case,"model":model,"closed_trades":0 if inactive else 90,
                              "selected_pairs":0 if inactive else 60,"gross_addback_return":0 if inactive else .02,
                              "cumulative_return":0 if inactive else -.1,"sharpe":None if inactive else -.8,
                              "max_drawdown":0 if inactive else -.12})
                if stage=="holdout":
                    for model in models:
                        d["curves"][f"holdout/{m}/baseline/{model}"]={"dates":["2023-01-01","2024-01-01","2025-12-31"],"net":[1,.92,.9]}
                if stage!="development":
                    for model in models:
                        d["inferences"].append({"stage":stage,"market":m,"model":model,"annualized_arithmetic_mean":-.03,
                                                "mean_ci_low":-.08,"mean_ci_high":.01,"holm_p":1.,"holm_reject":False,
                                                "inference_available":not(stage=="validation" and m=="india" and model=="distance")})
        with tempfile.TemporaryDirectory() as td:
            folder=Path(td)
            build_paper(d,folder)
            pdf=PdfReader(folder/"research_paper.pdf")
            self.assertEqual(len(pdf.pages),8)
            self.assertIn("Locked final holdout results"," ".join(p.extract_text() for p in pdf.pages))
            files={f.name:digest(f) for f in folder.iterdir()}
            write_json(folder/"release_manifest.json",{"status":"PUBLICATION_COMPLETE","files":files})
            verify_release(folder)
            (folder/"research_paper.md").write_text("modified")
            with self.assertRaises(ValueError):verify_release(folder)

if __name__=="__main__":unittest.main()
