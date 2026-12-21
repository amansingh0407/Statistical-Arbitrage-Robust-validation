import unittest
import json
import tempfile
import shutil
from pathlib import Path

import numpy as np
import pandas as pd

from statarb.nse_calendar_repair import (
    PREV, DAY, NEXT, FIELDS, source_data, match_official, repaired_quote, repair_equities, run_repair,
)

from statarb.pipeline import write_panel
from statarb.utils import digest, write_json

ROOT = Path(__file__).resolve().parents[1]

class NSECalendarRepairTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.books, cls.mapping, cls.index, _ = source_data(ROOT / "research" / "nse_calendar_repair_sources")

    def test_actual_nse_source(self):
        rows, _ = match_official("INFY.NS", self.books, self.mapping)
        self.assertAlmostEqual(float(rows[DAY].ClsPric), 1609.35, places=2)
        self.assertGreater(float(rows[DAY].TtlTradgVol), 0)
        self.assertAlmostEqual(float(self.index["Closing Index Value"]), 22834.3, places=2)

    def fixture(self, symbol, provider_factor=0.5, adj_factor=0.47):
        rows, _ = match_official(symbol, self.books, self.mapping)
        def day(d):
            r = rows[d]
            return pd.Series({"provider_close": r.ClsPric * provider_factor,
                              "adj_close": r.ClsPric * adj_factor,
                              "adj_open": r.OpnPric * adj_factor,
                              "volume": r.TtlTradgVol / provider_factor})
        return rows, day(PREV), day(NEXT)

    def test_scaling_preserves_notional(self):
        rows, before, after = self.fixture("HDFCBANK.NS")
        q = repaired_quote(before, after, rows)
        self.assertAlmostEqual(q["provider_close"], float(rows[DAY].ClsPric) * .5)
        self.assertAlmostEqual(q["adj_close"], float(rows[DAY].ClsPric) * .47)
        self.assertAlmostEqual(q["provider_close"] * q["volume"],
                               float(rows[DAY].ClsPric) * float(rows[DAY].TtlTradgVol), places=3)

    def test_scale_disagreement_fails_closed(self):
        rows, before, after = self.fixture("HDFCBANK.NS")
        after["adj_close"] *= .9
        with self.assertRaises(ValueError):
            repaired_quote(before, after, rows)

    def test_dated_ticker_alias(self):
        rows, _ = match_official("TMPV.NS", self.books, self.mapping)
        self.assertEqual(rows[DAY].TckrSymb, "TATAMOTORS")

    def test_integrated_repair_preserves_originals(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(ROOT / "configs", root / "configs")
            shutil.copytree(ROOT / "research" / "nse_calendar_repair_sources", root / "research" / "nse_calendar_repair_sources")
            symbols = ["INFY.NS", "HDFCBANK.NS", "TCS.NS", "RELIANCE.NS", "ICICIBANK.NS",
                       "SBIN.NS","LT.NS","ITC.NS","AXISBANK.NS","KOTAKBANK.NS","SUNPHARMA.NS","TMPV.NS"]
            cal = pd.bdate_range("2017-01-01", "2025-12-31")
            frames = {f: pd.DataFrame(100., index=cal, columns=symbols) for f in FIELDS}
            for s in symbols:
                _, prior, following = self.fixture(s,1.,.96)
                for f in FIELDS:
                    frames[f].at[PREV,s] = prior[f]
                    frames[f].at[NEXT,s] = following[f]
                    frames[f].at[DAY,s] = prior[f] if f != "volume" else 0.
            refs = pd.DataFrame(100., index=cal, columns=pd.MultiIndex.from_product(
                [["^NSEI", "NIFTYBEES.NS"], ["adj_open","adj_high","adj_low","adj_close","provider_close","volume"]]))
            _, prior, following = self.fixture("NIFTYBEES.NS",1.,.95)
            for f in FIELDS:
                refs.loc[PREV, ("NIFTYBEES.NS",f)] = prior[f]
                refs.loc[NEXT, ("NIFTYBEES.NS",f)] = following[f]
            snapshot = root / "data" / "processed" / "india" / "2017-01-01_2026-01-01"
            member = root / "data" / "processed" / "membership" / "india" / "2018-01-01_2026-01-01"
            for p in (snapshot, member):
                for f, df in frames.items():
                    write_panel(df, p / f"{f}.csv.gz")
                write_panel(refs, p / "references.csv.gz")
            mask = pd.DataFrame(1, index=cal[cal >= pd.Timestamp("2018-01-01")], columns=symbols)
            for f in ("membership_mask", "tradable_spell_mask", "membership_identity_screen_mask"):
                write_panel(mask, member / f"{f}.csv.gz")
            sh = {p.name:digest(p) for p in snapshot.glob("*.csv.gz")}
            mh = {p.name:digest(p) for p in member.glob("*.csv.gz")}
            write_json(root / "outputs" / "phase1" / "india" / "summary.json",
                       {"start":"2017-01-01","end_exclusive":"2026-01-01","panel_hashes":sh})
            write_json(root / "outputs" / "phase1_membership" / "india" / "summary.json",
                       {"status":"MEMBERSHIP_PRICE_AUDIT_REVIEW_REQUIRED","processed_dir":str(member.relative_to(root)), "panel_hashes":mh})
            write_json(root / "outputs" / "phase1_membership" / "usa" / "summary.json",
                       {"status":"MEMBERSHIP_PRICE_AUDIT_COMPLETE_WITH_CAVEATS","processed_dir":"usa", "min_annual_member_day_quote_coverage":.807})
            result = run_repair(root)
            self.assertEqual(result["status"], "MEMBERSHIP_PRICE_AUDIT_COMPLETE_WITH_CAVEATS")
            self.assertEqual(result["india"]["membership"]["repaired_day_coverage"]["quoted_members"], len(symbols))
            self.assertEqual(sh, {p.name:digest(p) for p in snapshot.glob("*.csv.gz")})
            self.assertEqual(mh, {p.name:digest(p) for p in member.glob("*.csv.gz")})
            self.assertTrue((root / "outputs" / "phase1_calendar_repair" / "summary.json").exists())

    def test_only_outage_day_changes_and_unconfirmed_cleared(self):
        rows, before, after = self.fixture("INFY.NS", 1., .98)
        cal = pd.DatetimeIndex([PREV, DAY, NEXT])
        data = {f: pd.DataFrame({"INFY.NS": [before[f], before[f], after[f]],
                    "FAKE.NS": [3., 3., 4.]}, index=cal) for f in FIELDS}
        copies = {f: df.copy() for f, df in data.items()}
        recap = repair_equities(data, self.books, self.mapping)
        for f in FIELDS:
            pd.testing.assert_frame_equal(data[f].loc[[PREV, NEXT]], copies[f].loc[[PREV, NEXT]])
            self.assertTrue(np.isnan(data[f].at[DAY, "FAKE.NS"]))
        self.assertAlmostEqual(data["adj_close"].at[DAY, "INFY.NS"], float(rows[DAY].ClsPric) * .98)
        self.assertEqual(recap.set_index("symbol").loc["FAKE.NS", "status"], "UNAVAILABLE_ON_REPAIR_DATE")

if __name__ == "__main__":
    unittest.main()
