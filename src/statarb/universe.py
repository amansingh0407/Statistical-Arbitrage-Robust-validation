"""Immutable snapshot acquisition and explicitly sourced membership intervals."""
from __future__ import annotations

import io
import json
import re
from pathlib import Path
from urllib.request import Request, urlopen

import pandas as pd

from .utils import atomic_text, digest, now_utc, write_csv, write_json

SYMBOL = re.compile(r"^[A-Z0-9^][A-Z0-9.^_&-]*$")


def normalize_symbol(symbol: str, market: str) -> str:
    symbol = str(symbol).strip().upper()
    if market == "india" and not symbol.endswith(".NS"):
        symbol += ".NS"
    if market == "usa":
        symbol = symbol.replace(".", "-")
    if not SYMBOL.fullmatch(symbol) or symbol in {"NAN", "NAN.NS"}:
        raise ValueError(f"Invalid ticker: {symbol!r}")
    return symbol


def parse_snapshot(content: str, market: str) -> pd.DataFrame:
    if market == "india":
        source = pd.read_csv(io.StringIO(content), dtype=str)
        source.columns = source.columns.str.strip()
        source = source.rename(columns={"Symbol": "symbol", "Company Name": "name", "Industry": "sector", "ISIN Code": "security_id"})
    else:
        tables = pd.read_html(io.StringIO(content), attrs={"id": "constituents"})
        source = tables[0].rename(columns={"Symbol": "symbol", "Security": "name", "GICS Sector": "sector", "CIK": "security_id"})
    required = {"symbol", "name", "sector"}
    if not required.issubset(source.columns):
        raise ValueError(f"Source fields missing: {required - set(source.columns)}")
    df = source[["symbol", "name", "sector", "security_id"]].copy() if "security_id" in source else source[list(sorted(required))].copy()
    if df.symbol.isna().any():
        raise ValueError("Blank ticker in source")
    df["symbol"] = df.symbol.map(lambda x: normalize_symbol(x, market))
    if df.symbol.duplicated().any():
        raise ValueError("Duplicate normalized ticker")
    return df.sort_values("symbol").reset_index(drop=True)


def download_snapshot(market: str, cfg: dict, folder: Path) -> tuple[pd.DataFrame, dict]:
    csv = folder / f"{market}.snapshot.csv"
    meta = folder / f"{market}.snapshot.json"
    if csv.exists() or meta.exists():
        if not csv.exists() or not meta.exists():
            raise ValueError("Incomplete snapshot cache; back up and remove the incomplete files before retrying.")
        info = json.loads(meta.read_text(encoding="utf-8"))
        if digest(csv) != info["sha256"]:
            raise ValueError("Snapshot hash mismatch. Restore the original snapshot or use a documented membership file.")
        source_path = folder / f"{market}.source.{'csv' if market == 'india' else 'html'}"
        if not source_path.is_file() or digest(source_path) != info["source_sha256"]:
            raise ValueError("Snapshot source document missing or checksum mismatch")
        df = pd.read_csv(csv, dtype=str)
        if len(df) != info["count"] or df.symbol.duplicated().any():
            raise ValueError("Snapshot count or symbol integrity mismatch")
        return df, info
    errors = []
    for url in cfg["snapshot_urls"]:
        try:
            req = Request(url, headers={"User-Agent": "StatArbResearch/0.1 (educational index constituent research)"})
            with urlopen(req, timeout=30) as resp:
                content = resp.read().decode("utf-8-sig")
            df = parse_snapshot(content, market)
            if not cfg["snapshot_min_count"] <= len(df) <= cfg["snapshot_max_count"]:
                raise ValueError(f"Unexpected constituent count: {len(df)}")
            raw_source = folder / f"{market}.source.{'csv' if market == 'india' else 'html'}"
            atomic_text(raw_source, content)
            write_csv(df, csv)
            info = {"mode": "snapshot", "survivorship_bias": True, "source": url,
                    "retrieved_at_utc": now_utc(), "count": len(df), "sha256": digest(csv),
                    "source_sha256": digest(raw_source)}
            write_json(meta, info)
            return df, info
        except Exception as exc:
            errors.append(f"{url}: {exc}")
    raise RuntimeError("Snapshot acquisition failed. See README for manual import. " + " | ".join(errors))


def load_membership(path: Path, market: str) -> tuple[pd.DataFrame, dict]:
    """Validate inclusive valid_from and exclusive valid_to; blank valid_to = open."""
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    required = {"symbol", "valid_from", "valid_to", "sector", "source"}
    if not required.issubset(df.columns) or df.empty:
        raise ValueError(f"Membership must be nonempty with columns {sorted(required)}")
    if (df[["symbol", "valid_from", "source", "sector"]].apply(lambda s: s.str.strip()) == "").any().any():
        raise ValueError("Missing symbol, start, sector or source")
    df["symbol"] = df.symbol.map(lambda x: normalize_symbol(x, market))
    df["valid_from"] = pd.to_datetime(df.valid_from, format="%Y-%m-%d", errors="raise")
    df["valid_to"] = pd.to_datetime(df.valid_to.replace("", pd.NA), format="%Y-%m-%d", errors="raise")
    if (df.valid_to.notna() & (df.valid_from >= df.valid_to)).any():
        raise ValueError("Membership interval must have positive length")
    df = df.sort_values(["symbol", "valid_from"]).reset_index(drop=True)
    for symbol, rows in df.groupby("symbol"):
        ends = rows.valid_to.fillna(pd.Timestamp.max).tolist()
        starts = rows.valid_from.tolist()
        if any(a > b for a, b in zip(ends, starts[1:])):
            raise ValueError(f"Overlapping membership periods for {symbol}")
    return df, {"mode": "user_supplied_intervals", "survivorship_bias": "unknown_until_independently_verified",
                "source": str(path), "sha256": digest(path), "count": int(df.symbol.nunique())}


def members_as_of(df: pd.DataFrame, as_of, mode: str) -> list[str]:
    """Use membership effective on as_of only. Snapshot mode is explicitly biased."""
    if mode == "user_supplied_intervals":
        as_of = pd.Timestamp(as_of)
        df = df[(df.valid_from <= as_of) & (df.valid_to.isna() | (as_of < df.valid_to))]
    return sorted(df.symbol.unique())
