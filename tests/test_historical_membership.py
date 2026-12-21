import json
import unittest
import shutil
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from statarb.historical_membership import (
    START, END, availability, check_sources, india_intervals, masks, source_diagnostics, usa_intervals, secondary_us_mask, run_membership_market,
)

from statarb.pipeline import write_panel
from statarb.utils import digest, write_json

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ROOT / "research" / "membership_sources"

class HistoricalMembershipTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        manifest = check_sources(SOURCES)
        cls.india = india_intervals(SOURCES, manifest)
        cls.usa = usa_intervals(SOURCES, manifest)

    def test_real_sources_valid(self):
        india = source_diagnostics(self.india, SOURCES, "india")
        usa = source_diagnostics(self.usa, SOURCES, "usa")
        self.assertGreater(india["distinct_symbols"], 50)
        self.assertGreater(usa["distinct_symbols"], 503)
        self.assertTrue(49 <= india["daily_members_min"] <= india["daily_members_max"] <= 53)
        self.assertTrue(490 <= usa["daily_members_min"] <= usa["daily_members_max"] <= 520)

    def test_membership_change_no_lookahead(self):
        d = pd.DatetimeIndex(["2023-07-12", "2023-07-13", "2024-01-01"])
        m, _ = masks(self.india, d)
        self.assertTrue(m.loc["2023-07-12", "HDFC.NS"])
        self.assertFalse(m.loc["2023-07-13", "HDFC.NS"])
        self.assertTrue(m.loc["2023-07-13", "HDFCBANK.NS"])

    def test_us_tsla_effective_change(self):
        d = pd.DatetimeIndex(["2020-12-18", "2020-12-21"])
        m, _ = masks(self.usa, d)
        self.assertFalse(m.loc[d[0], "TSLA"])
        self.assertTrue(m.loc[d[1], "TSLA"])

    def test_secondary_ticker_screen(self):
        dates = pd.DatetimeIndex(["2018-12-31", "2020-12-31"])
        primary, tradable = masks(self.usa, dates)
        verified = secondary_us_mask(SOURCES, tradable, {})
        self.assertTrue(primary.loc[dates[0], "IR"])
        self.assertFalse(verified.loc[dates[0], "IR"])
        self.assertTrue(verified.loc[dates[1], "AAPL"])
        conflict = secondary_us_mask(SOURCES, tradable, {"AAPL":"1"})
        self.assertFalse(conflict.loc[dates[1], "AAPL"])

    def test_nontradable_placeholder(self):
        d = pd.DatetimeIndex(["2023-07-20", "2025-03-28"])
        m, tradable = masks(self.india, d)
        self.assertTrue(m.loc[d[0], "JIOFIN.NS"])
        self.assertFalse(tradable.loc[d[0], "JIOFIN.NS"])
        self.assertTrue(tradable.loc[d[1], "JIOFIN.NS"])

    def test_eligibility_is_causal_and_requires_quote(self):
        cal = pd.date_range("2020-01-01", periods=6)
        close = pd.DataFrame({"A":[1.,2.,3.,np.nan,5.,6.]}, index=cal)
        vol = pd.DataFrame({"A":[100.,100.,100.,100.,100.,0.]}, index=cal)
        nom = pd.DataFrame(True, index=cal, columns=["A"])
        panels = {"adj_close":close.copy(), "adj_open":close.copy(), "volume":vol}
        quote, elig = availability(panels, nom, nom, 3, 1.)
        self.assertTrue(elig.loc[cal[2], "A"])
        self.assertFalse(elig.loc[cal[3], "A"])
        self.assertFalse(quote.loc[cal[-1], "A"])
        panels["adj_close"].loc[cal[3]:, "A"] = 99.
        changed = availability(panels, nom, nom, 3, 1.)[1]
        pd.testing.assert_series_equal(elig.loc[:cal[2], "A"], changed.loc[:cal[2], "A"])

    def test_full_audit_preserves_snapshot_and_reports_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(ROOT / "configs", root / "configs")
            shutil.copytree(SOURCES, root / "research" / "membership_sources")
            config = root / "configs" / "experiment.yaml"
            config.write_text(config.read_text().replace("delay_seconds: 0.35", "delay_seconds: 0"))
            start, end = "2017-01-01", "2026-01-01"
            calendar = pd.bdate_range(start, "2025-12-31")
            original = root / "data" / "processed" / "india" / f"{start}_{end}"
            # Simulated integration fixture only; never shipped into user data.
            missing = {"GAIL.NS", "HDFC.NS"}
            symbols = sorted(set(self.india.symbol) - missing)
            for field in ["adj_close", "adj_open", "provider_close", "volume"]:
                write_panel(pd.DataFrame(100., index=calendar, columns=symbols), original / f"{field}.csv.gz")
            write_panel(pd.DataFrame({"index":100.}, index=calendar), original / "references.csv.gz")
            hashes = {p.name:digest(p) for p in original.glob("*.csv.gz")}
            write_json(root / "outputs" / "phase1" / "india" / "summary.json",
                {"status":"DATA_READY_WITH_MEMBERSHIP_CAVEAT", "universe":{"mode":"snapshot"},
                 "start":start, "end_exclusive":end, "panel_hashes":hashes})
            def fetch(symbol, *args):
                if symbol == "HDFC.NS":
                    raise RuntimeError("Fixture: unavailable historical quote")
                return pd.DataFrame({"Open":100., "High":105., "Low":95., "Close":100.,
                  "Adj Close":100., "Volume":1000.}, index=calendar)
            result = run_membership_market(root, "india", fetch=fetch)
            self.assertEqual(result["status"], "MEMBERSHIP_PRICE_AUDIT_COMPLETE_WITH_CAVEATS")
            self.assertEqual(result["supplemental_candidates"], 2)
            self.assertEqual(result["tradable_symbols_with_no_quoted_member_days"], 1)
            self.assertEqual(hashes, {p.name:digest(p) for p in original.glob("*.csv.gz")})
            coverage = pd.read_csv(root / "outputs" / "phase1_membership" / "india" / "symbol_membership_coverage.csv").set_index("symbol")
            self.assertEqual(int(coverage.loc["HDFC.NS","quoted_member_days"]), 0)
            self.assertGreater(int(coverage.loc["GAIL.NS","quoted_member_days"]), 0)
            self.assertTrue((root / result["processed_dir"] / "formation_eligible_mask.csv.gz").exists())

    def test_intervals_clipped(self):
        for df in (self.india, self.usa):
            self.assertGreaterEqual(df.valid_from.min(), START)
            self.assertLessEqual(df.valid_to.max(), END)
            self.assertTrue((df.valid_from < df.valid_to).all())

if __name__ == "__main__":
    unittest.main()
