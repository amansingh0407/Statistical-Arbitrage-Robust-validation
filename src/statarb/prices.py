"""Yahoo provider, cache, and non-imputing daily OHLCV validation."""
from __future__ import annotations

import time
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .utils import digest, now_utc, write_csv, write_json

REQUIRED = ["Open", "High", "Low", "Close", "Adj Close", "Volume"]
ACTIONS = ["Dividends", "Stock Splits", "Capital Gains"]
FIELDS = ["adj_open", "adj_high", "adj_low", "adj_close", "volume", "provider_close"]


def fetch_yahoo(symbol: str, start: str, end: str) -> pd.DataFrame:
    import yfinance as yf
    return yf.Ticker(symbol).history(start=start, end=end, interval="1d",
        auto_adjust=False, actions=True, repair=False, keepna=True,
        timeout=20, raise_errors=True)


def raw_frame(frame: pd.DataFrame) -> pd.DataFrame:
    if frame is None or frame.empty:
        raise ValueError("Empty Yahoo response")
    if not set(REQUIRED).issubset(frame.columns):
        raise ValueError(f"Missing price columns: {set(REQUIRED) - set(frame.columns)}")
    frame = frame.copy()
    idx = pd.DatetimeIndex(pd.to_datetime(frame.index))
    # Keep exchange-local date, not UTC date (important for NSE).
    if idx.tz is not None:
        idx = idx.tz_localize(None)
    frame.index = idx.normalize()
    frame.index.name = "date"
    return frame[REQUIRED + [c for c in ACTIONS if c in frame.columns]].sort_index()


def clean(frame: pd.DataFrame, start: str, end: str) -> tuple[pd.DataFrame, dict]:
    f = raw_frame(frame)
    n = len(f)
    duplicates = f.index.duplicated(keep=False)
    duplicate_count = int(duplicates.sum())
    # Drop every ambiguous duplicate (not silently select an arbitrary row).
    f = f[~duplicates]
    inside = (f.index >= pd.Timestamp(start)) & (f.index < pd.Timestamp(end))
    outside_count = int((~inside).sum())
    f = f[inside]
    numeric = f[REQUIRED].apply(pd.to_numeric, errors="coerce")
    finite = np.isfinite(numeric).all(axis=1)
    positive = (numeric[REQUIRED[:-1]] > 0).all(axis=1)
    valid_ohlc = (numeric.High >= numeric[["Open", "Close", "Low"]].max(axis=1)) & (numeric.Low <= numeric[["Open", "Close", "High"]].min(axis=1))
    valid = finite & positive & valid_ohlc & (numeric.Volume >= 0)
    good = numeric.loc[valid]
    factor = good["Adj Close"] / good.Close
    out = pd.DataFrame(index=good.index)
    for name in ["Open", "High", "Low", "Close"]:
        out["adj_" + name.lower()] = good[name] * factor
    out["volume"] = good.Volume
    out["provider_close"] = good.Close
    # Zero volume is recorded, not imputed or automatically treated as tradable.
    stats = {"raw_rows": n, "duplicate_rows": duplicate_count, "outside_window_rows": outside_count,
             "invalid_rows": int((~valid).sum()), "valid_rows": len(out), "zero_volume_rows": int((out.volume == 0).sum()),
             "first_date": str(out.index.min().date()) if len(out) else None,
             "last_date": str(out.index.max().date()) if len(out) else None}
    return out, stats


def cached_price(symbol: str, start: str, end: str, folder: Path, retries: int, delay: float, fetch=fetch_yahoo):
    # Validated symbol contains no path separators; replace ^ to support consistent filenames.
    path = folder / (symbol.replace("^", "INDEX_") + ".csv")
    sidecar = path.with_suffix(".json")
    errors = []
    if path.exists() or sidecar.exists():
        try:
            provenance = json.loads(sidecar.read_text(encoding="utf-8"))
            if provenance["sha256"] != digest(path) or provenance["symbol"] != symbol or provenance["start"] != start or provenance["end_exclusive"] != end:
                raise ValueError("Cache identity or checksum mismatch")
            df = pd.read_csv(path, index_col="date", parse_dates=["date"])
            raw_frame(df)
            return df, {**provenance, "status": "cached", "raw_file": str(path)}
        except Exception as exc:
            raise RuntimeError(f"Invalid existing cache {path}; preserve the CSV and JSON together, then remove both before refetching: {exc}") from exc
    for attempt in range(retries + 1):
        try:
            df = raw_frame(fetch(symbol, start, end))
            write_csv(df, path, index=True)
            provenance = {"symbol": symbol, "status": "downloaded", "sha256": digest(path), "raw_file": str(path), "retrieved_at_utc": now_utc(), "provider": "Yahoo Finance via yfinance", "start": start, "end_exclusive": end}
            write_json(sidecar, provenance)
            if delay:
                time.sleep(delay)
            return df, provenance
        except Exception as exc:
            errors.append(str(exc))
            if attempt < retries:
                time.sleep(max(delay, 0.5) * 2 ** attempt)
    raise RuntimeError(" | ".join(errors))
