"""Authenticated Phase 1 panels, independently bounded to the declared stage."""
from pathlib import Path
import json
import numpy as np
import pandas as pd

from statarb.phase2.data import MarketData, _read
from statarb.utils import digest, read_yaml

PERIODS = {"validation": ("2020-01-01", "2023-01-01"),
           "holdout": ("2023-01-01", "2026-01-01")}

def load_market(root: Path, market: str, stage: str) -> MarketData:
    if stage not in PERIODS or market not in ("india", "usa"):
        raise ValueError("Invalid market or Phase 3 stage")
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
    cutoff = pd.Timestamp(PERIODS[stage][1])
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
        "loaded_through":str(close.index[-1].date()),"evaluation_stage":stage,"currency":read_yaml(root / "configs" / f"{market}.yaml")["currency"],
        "benchmark_symbol":ticker,"universe":"historical membership reconstructed; India calendar repaired"}
    return MarketData(market, close, open_, panel["provider_close"], panel["volume"],
                       masks["formation_eligible_mask"], masks["tradable_spell_mask"] & masks["membership_identity_screen_mask"],
                       benchmark, provenance)
