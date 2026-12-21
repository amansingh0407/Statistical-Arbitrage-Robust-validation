"""Network-free tests for real pipeline logic; no synthetic research results."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from statarb.pipeline import eligible_as_of, run_market
from statarb.prices import cached_price, clean
from statarb.universe import load_membership, members_as_of, parse_snapshot


def fixture(index):
    return pd.DataFrame({"Open": 100, "High": 105, "Low": 95, "Close": 100,
                         "Adj Close": 50, "Volume": 1000, "Dividends": 0, "Stock Splits": 0}, index=index)


class Phase1Tests(unittest.TestCase):
    def test_adjustment_and_local_date(self):
        index = pd.date_range("2024-01-01", periods=2, tz="Asia/Kolkata")
        out, stats = clean(fixture(index), "2024-01-01", "2024-01-03")
        self.assertEqual(out.index[0], pd.Timestamp("2024-01-01"))
        self.assertEqual(out.adj_open.iloc[0], 50)
        self.assertEqual(out.adj_high.iloc[0], 52.5)
        self.assertEqual(out.volume.iloc[0], 1000)
        self.assertEqual(stats["valid_rows"], 2)

    def test_invalid_rows_and_no_fill(self):
        f = fixture(pd.date_range("2024-01-01", periods=5))
        f.loc["2024-01-02", "Adj Close"] = np.nan
        f.loc["2024-01-03", "High"] = 90
        f.loc["2024-01-04", "Volume"] = -1
        f.loc["2024-01-05", "Volume"] = 0
        out, stats = clean(f, "2024-01-01", "2024-01-06")
        self.assertEqual(list(out.index.day), [1, 5])
        self.assertEqual(stats["invalid_rows"], 3)
        self.assertEqual(stats["zero_volume_rows"], 1)

    def test_ambiguous_duplicates_removed(self):
        f = fixture(pd.to_datetime(["2024-01-01", "2024-01-01", "2024-01-02"]))
        out, stats = clean(f, "2024-01-01", "2024-01-03")
        self.assertEqual(len(out), 1)
        self.assertEqual(stats["duplicate_rows"], 2)

    def test_history_bounds_exclusive(self):
        out, _ = clean(fixture(pd.date_range("2024-01-01", periods=4)), "2024-01-02", "2024-01-04")
        self.assertEqual(list(out.index.day), [2, 3])

    def test_universe_parsers(self):
        india = parse_snapshot("Company Name,Industry,Symbol,ISIN Code\nExample,IT,M&M,INE123\n", "india")
        self.assertEqual(india.symbol.iloc[0], "M&M.NS")
        usa = parse_snapshot('<table id="constituents"><tr><th>Symbol</th><th>Security</th><th>GICS Sector</th></tr><tr><td>BRK.B</td><td>Example</td><td>Financials</td></tr></table>', "usa")
        self.assertEqual(usa.symbol.iloc[0], "BRK-B")

    def test_membership_and_future_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "m.csv"
            p.write_text("symbol,valid_from,valid_to,sector,source\nAAA,2024-01-01,2024-01-05,IT,fixture\nBBB,2024-01-05,,IT,fixture\n")
            df, meta = load_membership(p, "usa")
            self.assertEqual(members_as_of(df, "2024-01-05", meta["mode"]), ["BBB"])
            panel = pd.DataFrame({"AAA": [1,2,3,np.nan,5,6], "BBB": [1,2,3,4,5,6]},
                                 index=pd.date_range("2024-01-01", periods=6))
            date = "2024-01-03"
            before = eligible_as_of(panel, df, meta["mode"], date, 3, 1)
            panel.loc["2024-01-04":, "AAA"] = 999
            self.assertEqual(before, ["AAA"])
            self.assertEqual(eligible_as_of(panel, df, meta["mode"], date, 3, 1), before)

    def test_membership_overlap_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "m.csv"
            p.write_text("symbol,valid_from,valid_to,sector,source\nAAA,2024-01-01,2024-02-01,IT,f\nAAA,2024-01-15,,IT,f\n")
            with self.assertRaises(ValueError):
                load_membership(p, "usa")

    def test_cache_reuses_raw_prices(self):
        with tempfile.TemporaryDirectory() as tmp:
            def fetch(*args):
                return fixture(pd.date_range("2024-01-01", periods=2))
            args = ("AAA", "2024-01-01", "2024-01-03", Path(tmp), 0, 0)
            _, first = cached_price(*args, fetch=fetch)
            def fail(*args):
                raise AssertionError("Cache should not re-fetch")
            _, second = cached_price(*args, fetch=fail)
            self.assertEqual(first["sha256"], second["sha256"])
            self.assertEqual(second["status"], "cached")

    def test_cache_tampering_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            args = ("AAA", "2024-01-01", "2024-01-03", folder, 0, 0)
            cached_price(*args, fetch=lambda *x: fixture(pd.date_range("2024-01-01", periods=2)))
            path = folder / "AAA.csv"
            path.write_text(path.read_text() + "\n")
            with self.assertRaises(RuntimeError):
                cached_price(*args)

    def test_off_calendar_sessions_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(Path(__file__).resolve().parents[1] / "configs", root / "configs")
            def fetch(symbol, start, end):
                idx = pd.bdate_range(start, pd.Timestamp(end) - pd.Timedelta(days=1))
                if symbol == "INFY.NS":
                    idx = idx.union(pd.DatetimeIndex(["2024-01-06"]))
                return fixture(idx)
            result = run_market(root, "india", smoke=True, fetch=fetch)
            self.assertEqual(result["status"], "SMOKE_PASS")
            self.assertTrue(result["review_items"])
            off = pd.read_csv(root / "outputs" / "smoke" / "india" / "off_calendar_dates.csv")
            self.assertEqual(off.to_dict("records"), [{"symbol": "INFY.NS", "date": "2024-01-06"}])

    def test_pipeline_smoke_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(Path(__file__).resolve().parents[1] / "configs", root / "configs")
            def fetch(symbol, start, end):
                return fixture(pd.bdate_range(start, pd.Timestamp(end) - pd.Timedelta(days=1)))
            for market in ("india", "usa"):
                result = run_market(root, market, smoke=True, fetch=fetch)
                self.assertEqual(result["status"], "SMOKE_PASS")
                self.assertEqual(result["valid_equities"], 3)
                panel = pd.read_csv(Path(result["processed_dir"]) / "adj_close.csv.gz")
                self.assertEqual(panel.shape[1], 4)
                self.assertEqual(panel.iloc[0, 1], 50)
                self.assertEqual(json.loads((root / "outputs" / "smoke" / market / "summary.json").read_text())["status"], "SMOKE_PASS")

    def test_failure_remains_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(Path(__file__).resolve().parents[1] / "configs", root / "configs")
            cfg = root / "configs" / "experiment.yaml"
            cfg.write_text(cfg.read_text().replace("retries: 2", "retries: 0"))
            def fetch(*args):
                return pd.DataFrame()
            result = run_market(root, "india", smoke=True, fetch=fetch)
            self.assertEqual(result["status"], "BLOCKED")
            self.assertEqual(result["valid_equities"], 0)


if __name__ == "__main__":
    unittest.main()
