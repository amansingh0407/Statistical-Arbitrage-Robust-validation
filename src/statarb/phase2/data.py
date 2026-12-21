"""Read and authenticate the Phase 1 handoff; development only."""
from __future__ import annotations
from dataclasses import dataclass
import json
from pathlib import Path

import numpy as np
import pandas as pd

from statarb.utils import digest, read_yaml

DEV_CUTOFF = pd.Timestamp("2020-01-01")
MODELS = ("distance", "cointegration", "kalman")


@dataclass
class MarketData:
    market: str
    close: pd.DataFrame
    open: pd.DataFrame
    provider_close: pd.DataFrame
    volume: pd.DataFrame
    eligible: pd.DataFrame
    member: pd.DataFrame
    benchmark: pd.Series
    provenance: dict


def load_settings(root: Path) -> dict:
    cfg = read_yaml(root / "configs" / "phase2.yaml")
    r, p = cfg["research"], cfg["portfolio"]
    if pd.Timestamp(r["development_end_exclusive"]) > DEV_CUTOFF:
        raise ValueError("Phase 2 cannot read or backtest validation/holdout periods")
    if not pd.Timestamp("2018-01-01") <= pd.Timestamp(r["development_start"]) < pd.Timestamp(r["development_end_exclusive"]):
        raise ValueError("Invalid Phase 2 development window")
    if not 0 <= r["exit_z"] < r["entry_z"] < r["stop_z"]:
        raise ValueError("Invalid entry/exit/stop thresholds")
    if not 0 < p["target_gross"] <= p["max_gross_at_order"] <= 1:
        raise ValueError("Order gross exposure must be positive and at most 1x pretrade equity")
    if not 0 < r["beta_min"] < r["beta_max"] or min(r["train_days"], r["test_days"], r["z_window"], r["max_pairs"]) < 2:
        raise ValueError("Invalid formation/model settings")
    if r["train_days"] <= r["kalman_initial_obs"] + r["z_window"]:
        raise ValueError("Training window too short for Kalman calibration and z history")
    if p["initial_capital"] <= 0 or min(p["transaction_bps"], p["annual_short_borrow_bps"],p["annual_negative_cash_bps"]) < 0:
        raise ValueError("Invalid accounting settings")
    return cfg


def _read(path: Path, cutoff) -> pd.DataFrame:
    df = pd.read_csv(path, index_col=0, parse_dates=True)
    if not isinstance(df.index, pd.DatetimeIndex) or df.index.has_duplicates or not df.index.is_monotonic_increasing or df.columns.has_duplicates:
        raise ValueError(f"Non-unique or unordered panel axes: {path.name}")
    return df.loc[df.index < cutoff].copy()


def load_market(root: Path, market: str, cfg: dict) -> MarketData:
    if market == "india":
        meta_path = root / "outputs" / "phase1_calendar_repair" / "summary.json"
        outer = json.loads(meta_path.read_text(encoding="utf-8"))
        meta = outer["india"]["membership"]
        if outer["status"] != "MEMBERSHIP_PRICE_AUDIT_COMPLETE_WITH_CAVEATS":
            raise ValueError("Indian calendar repair audit must pass before Phase 2")
        if meta.get("status") != "MEMBERSHIP_PRICE_AUDIT_COMPLETE_WITH_CAVEATS":
            raise ValueError("Indian repaired membership audit unavailable")
    else:
        meta_path = root / "outputs" / "phase1_membership" / "usa" / "summary.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if meta["status"] != "MEMBERSHIP_PRICE_AUDIT_COMPLETE_WITH_CAVEATS":
            raise ValueError("US membership audit must pass before Phase 2")
    panel_dir = root / Path(meta["processed_dir"])
    required = {"adj_close.csv.gz","adj_open.csv.gz","provider_close.csv.gz","volume.csv.gz",
                "formation_eligible_mask.csv.gz","membership_identity_screen_mask.csv.gz",
                "tradable_spell_mask.csv.gz","references.csv.gz"}
    missing = required - set(meta["panel_hashes"])
    if missing:
        raise ValueError(f"Source manifest lacks panels: {missing}")
    for name in required:
        if digest(panel_dir / name) != meta["panel_hashes"][name]:
            raise ValueError(f"Phase 1 panel hash mismatch: {market}/{name}")
    cutoff = pd.Timestamp(cfg["research"]["development_end_exclusive"])
    if cutoff > DEV_CUTOFF:
        raise ValueError("Development cutoff violates holdout lock")
    panel = {field:_read(panel_dir / f"{field}.csv.gz", cutoff).astype(float)
             for field in ["adj_close","adj_open","provider_close","volume"]}
    close = panel["adj_close"]
    for field, df in panel.items():
        if not close.index.equals(df.index) or not close.columns.equals(df.columns):
            raise ValueError(f"Unequal price panel axes: {field}")
        panel[field] = df.where(np.isfinite(df) & (df > 0))
    # Positive trading volume is an ex-post data-quality/no-print flag, not an
    # in-sample trading signal, liquidity rank or use of the closing price at execution.
    open_ = panel["adj_open"].where(panel["volume"].notna())
    close = panel["adj_close"].where(panel["volume"].notna())
    masks = {}
    for name in ["formation_eligible_mask", "membership_identity_screen_mask", "tradable_spell_mask"]:
        df = _read(panel_dir / f"{name}.csv.gz", cutoff)
        if not df.columns.equals(close.columns) or not df.isin([0,1]).all().all():
            raise ValueError(f"Bad mask {name}")
        masks[name] = df.reindex(close.index, fill_value=0).astype(bool)
    refs = pd.read_csv(panel_dir / "references.csv.gz", header=[0,1], index_col=0, parse_dates=True)
    refs = refs.loc[refs.index < cutoff]
    if not refs.index.equals(close.index):
        raise ValueError("Reference calendar differs from price calendar")
    ticker = read_yaml(root / "configs" / f"{market}.yaml")["benchmark_symbol"]
    benchmark = refs[(ticker,"adj_close")].astype(float)
    provenance = {"market": market,"source_audit":str(meta_path.relative_to(root)),
        "source_summary_sha256":digest(meta_path),"source_panel_dir":str(panel_dir.relative_to(root)),
        "source_panel_hashes":{n:meta["panel_hashes"][n] for n in sorted(required)},
        "loaded_through":str(close.index[-1].date()),"currency":read_yaml(root / "configs" / f"{market}.yaml")["currency"],
        "benchmark_symbol":ticker,"universe":"historical membership reconstructed; India calendar repaired"}
    return MarketData(market, close, open_, panel["provider_close"], panel["volume"],
                       masks["formation_eligible_mask"], masks["tradable_spell_mask"] & masks["membership_identity_screen_mask"],
                       benchmark, provenance)
