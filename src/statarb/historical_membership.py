"""Point-in-time membership add-on. Does not modify the Phase 1 snapshot data."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from .pipeline import write_panel
from .prices import cached_price, clean
from .universe import normalize_symbol
from .utils import digest, now_utc, read_yaml, write_csv, write_json

START = pd.Timestamp("2018-01-01")
END = pd.Timestamp("2026-01-01")
FIELDS = ("adj_close", "adj_open", "provider_close", "volume")
COLUMNS = ["symbol", "source_symbol", "valid_from", "valid_to", "sector", "company", "tradable_spell", "identity_status", "source"]


def check_sources(folder: Path) -> dict:
    result = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    for name, meta in result["files"].items():
        path = folder / name
        if not path.is_file() or digest(path) != meta["sha256"]:
            raise ValueError(f"Missing or changed bundled source: {name}")
    return result


def clip_intervals(rows: pd.DataFrame) -> pd.DataFrame:
    rows = rows.copy()
    rows["valid_from"] = pd.to_datetime(rows.valid_from, errors="raise")
    rows["valid_to"] = pd.to_datetime(rows.valid_to.replace("", pd.NA), errors="raise").fillna(END)
    rows = rows[(rows.valid_from < END) & (rows.valid_to > START)].copy()
    rows["valid_from"] = rows.valid_from.clip(lower=START)
    rows["valid_to"] = rows.valid_to.clip(upper=END)
    if rows.empty or (rows.valid_from >= rows.valid_to).any():
        raise ValueError("Empty or invalid membership intervals")
    rows = rows.sort_values(["symbol", "valid_from", "valid_to"]).reset_index(drop=True)
    for symbol, group in rows.groupby("symbol", sort=False):
        if any(a > b for a, b in zip(group.valid_to.iloc[:-1], group.valid_from.iloc[1:])):
            raise ValueError(f"Overlapping security spells for {symbol}")
    return rows[COLUMNS]


def india_intervals(folder: Path, manifest: dict) -> pd.DataFrame:
    raw = pd.read_csv(folder / "india_intervals.csv", dtype=str, keep_default_na=False)
    rows = pd.DataFrame({
        "symbol": raw.current_symbol.map(lambda x: normalize_symbol(x, "india")),
        "source_symbol": raw.symbol_at_entry,
        "valid_from": raw.start,
        "valid_to": raw.end,
        "sector": "unknown_historical_sector",
        "company": raw.company,
        # Do not trade a temporary spin-off placeholder. Preserve nominal membership.
        "tradable_spell": ~raw.symbol_at_entry.str.startswith("DUMMY"),
        "identity_status": "source_documented_current_symbol_map",
        "source": manifest["files"]["india_intervals.csv"]["url"],
    })
    return clip_intervals(rows)


def usa_intervals(folder: Path, manifest: dict) -> pd.DataFrame:
    raw = pd.read_csv(folder / "usa_snapshots.csv", dtype=str, keep_default_na=False)
    raw["date"] = pd.to_datetime(raw.date, format="%Y-%m-%d")
    raw = raw.sort_values("date")
    if raw.date.duplicated().any() or raw.date.min() > START or raw.date.max() < END:
        raise ValueError("US source must bracket the research window and have unique dates")
    raw = pd.concat([raw[raw.date <= START].tail(1), raw[(raw.date > START) & (raw.date < END)]])
    active: dict[str, pd.Timestamp] = {}
    records = []
    def close(s, date):
        records.append({"symbol": normalize_symbol(s, "usa"), "source_symbol": s,
            "valid_from": active.pop(s), "valid_to": date,
            "sector": "unknown_historical_sector", "company": "",
            "tradable_spell": True, "identity_status": "historical_ticker_only_identity_unverified",
            "source": manifest["files"]["usa_snapshots.csv"]["url"]})
    for day, tickers in raw[["date", "tickers"]].itertuples(index=False, name=None):
        symbols = [s.strip() for s in tickers.split(",") if s.strip()]
        if len(symbols) != len(set(symbols)) or not 490 <= len(symbols) <= 520:
            raise ValueError(f"Unexpected US membership count or duplicate on {day.date()}")
        updated = set(symbols)
        if len({normalize_symbol(s, "usa") for s in updated}) != len(updated):
            raise ValueError(f"Normalized ticker collision on {day.date()}")
        for s in sorted(active.keys() - updated):
            close(s, day)
        for s in sorted(updated - active.keys()):
            active[s] = day
    for s in sorted(active):
        close(s, END)
    return clip_intervals(pd.DataFrame(records))


def masks(intervals: pd.DataFrame, calendar: pd.DatetimeIndex) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Membership and tradable-spell masks from interval dates only."""
    symbols = sorted(intervals.symbol.unique())
    nominal = pd.DataFrame(False, index=calendar, columns=symbols)
    tradable = nominal.copy()
    for row in intervals.itertuples(index=False):
        match = (calendar >= row.valid_from) & (calendar < row.valid_to)
        nominal.loc[match, row.symbol] = True
        if row.tradable_spell:
            tradable.loc[match, row.symbol] = True
    return nominal, tradable


def source_diagnostics(intervals: pd.DataFrame, folder: Path, market: str) -> dict:
    dates = pd.date_range(START, END - pd.Timedelta(days=1), freq="D")
    nominal, tradable = masks(intervals, dates)
    counts = nominal.sum(axis=1)
    lower, upper = (49, 53) if market == "india" else (490, 520)
    if not counts.between(lower, upper).all():
        raise ValueError(f"Unexpected membership counts: {int(counts.min())}–{int(counts.max())}")
    report = {"distinct_symbols": len(nominal.columns), "intervals": len(intervals),
        "daily_members_min": int(counts.min()), "daily_members_max": int(counts.max()),
        "nontradable_placeholder_member_days": int((nominal & ~tradable).sum().sum())}
    if market == "india":
        validation = pd.read_csv(folder / "india_validation.csv", dtype=str)
        if (validation.result == "DIFF").any():
            raise ValueError("Source reports unexplained archived constituent differences")
        report["source_reported_archive_validation"] = {
            str(k): int(v) for k, v in validation.result.value_counts().items()}
        report["validation_caveat"] = "Source's published archive checks; not independently reproduced in full."
    else:
        # This secondary reconstruction uses Wikipedia revisions too. Diagnostic, not ground truth.
        alt = pd.read_csv(folder / "usa_crosscheck.csv", dtype=str, keep_default_na=False)
        for c in ["date_added", "date_removed", "created_at"]:
            alt[c] = pd.to_datetime(alt[c].str.replace("*", "", regex=False), errors="coerce")
        checks = []
        for year in range(2018, 2026):
            date = pd.Timestamp(f"{year}-12-31")
            other = alt[(alt.date_added <= date) & (alt.created_at <= date) &
                        (alt.date_removed.isna() | (alt.date_removed > date))]
            peer = set()
            for s in other.symbol:
                try:
                    peer.add(normalize_symbol(s, "usa"))
                except ValueError:
                    continue
            primary = set(nominal.columns[nominal.loc[date]])
            checks.append({"date": date.date().isoformat(), "primary_count": len(primary),
                "secondary_count": len(peer), "intersection": len(primary & peer),
                "jaccard": len(primary & peer) / len(primary | peer),
                "only_primary": sorted(primary - peer), "only_secondary": sorted(peer - primary)})
        report["secondary_year_end_comparison"] = checks
        report["validation_caveat"] = "Secondary Wikipedia-derived dataset; differing ticker conventions and dates are unresolved, not proof of primary accuracy."
    return report



def secondary_us_mask(folder: Path, primary: pd.DataFrame, snapshot_ciks: dict[str, str]) -> pd.DataFrame:
    """Conservative overlap screen: secondary-source effective dates and current CIK conflicts.
    This is NOT proof of Yahoo price identity or exact membership.
    """
    alt = pd.read_csv(folder / "usa_crosscheck.csv", dtype=str, keep_default_na=False)
    for c in ["date_added", "date_removed", "created_at"]:
        alt[c] = pd.to_datetime(alt[c].str.replace("*", "", regex=False), errors="coerce")
    observed = pd.DataFrame(False, index=primary.index, columns=primary.columns)
    for row in alt.itertuples(index=False):
        try:
            symbol = normalize_symbol(row.symbol, "usa")
        except ValueError:
            continue
        if symbol not in observed.columns or pd.isna(row.date_added) or pd.isna(row.created_at):
            continue
        cik = str(row.cik).strip().lstrip("0")
        if not cik or (symbol in snapshot_ciks and snapshot_ciks[symbol] != cik):
            continue
        begin = max(row.date_added, row.created_at)
        end = row.date_removed if pd.notna(row.date_removed) else END
        match = (observed.index >= begin) & (observed.index < end)
        observed.loc[match, symbol] = True
    return observed & primary


def read_snapshot(root: Path, market: str):
    """Authenticate and reuse the existing snapshot panels, never modify them."""
    summary = json.loads((root / "outputs" / "phase1" / market / "summary.json").read_text(encoding="utf-8"))
    if summary.get("status") != "DATA_READY_WITH_MEMBERSHIP_CAVEAT" or summary["universe"]["mode"] != "snapshot":
        raise ValueError("Existing Phase 1 snapshot audit must be successful")
    start, end = summary["start"], summary["end_exclusive"]
    if pd.Timestamp(start) > START or pd.Timestamp(end) != END:
        raise ValueError("Original Phase 1 prices must cover the study cutoff")
    folder = root / "data" / "processed" / market / f"{start}_{end}"
    for name in [f"{f}.csv.gz" for f in FIELDS] + ["references.csv.gz"]:
        if digest(folder / name) != summary["panel_hashes"][name]:
            raise ValueError(f"Snapshot panel was changed: {name}")
    panels = {}
    for field in FIELDS:
        df = pd.read_csv(folder / f"{field}.csv.gz", index_col=0, parse_dates=True)
        if not df.index.is_monotonic_increasing or df.index.has_duplicates or df.columns.has_duplicates:
            raise ValueError(f"Invalid snapshot panel axes: {field}")
        if panels and (not df.index.equals(panels["adj_close"].index) or not df.columns.equals(panels["adj_close"].columns)):
            raise ValueError("Mismatched snapshot panel axes")
        panels[field] = df
    return summary, folder, panels


def availability(panels, nominal, tradable, train_days=252, min_training_coverage=.95):
    """Quote/execution coverage and formation eligibility; never consult later prices."""
    symbols = nominal.columns
    cal = nominal.index
    close = panels["adj_close"].reindex(columns=symbols)
    op = panels["adj_open"].reindex(columns=symbols)
    vol = panels["volume"].reindex(columns=symbols)
    known = close.notna() & op.notna() & vol.gt(0)
    coverage = known.reindex(cal, fill_value=False) & tradable
    # Rolling count uses only observations through each date; latest close and volume must exist.
    train = close.notna().rolling(train_days, min_periods=train_days).sum()
    formation = (train >= train_days * min_training_coverage) & close.notna() & vol.gt(0)
    formation = formation.reindex(cal, fill_value=False) & tradable
    return coverage, formation


def run_membership_market(root: Path, market: str, *, prepare_only=False, retry_failed=False, fetch=None):
    sources = root / "research" / "membership_sources"
    manifest = check_sources(sources)
    report = root / "outputs" / "phase1_membership" / market
    report.mkdir(parents=True, exist_ok=True)
    intervals = (india_intervals if market == "india" else usa_intervals)(sources, manifest)
    diag = source_diagnostics(intervals, sources, market)
    write_csv(intervals, report / "membership_intervals.csv")
    write_json(report / "source_validation.json", diag)
    result = {"market": market, "start": START.date().isoformat(), "end_exclusive": END.date().isoformat(),
              "source_validation": {k: v for k, v in diag.items() if k != "secondary_year_end_comparison"},
              "membership_hash": digest(report / "membership_intervals.csv"),
              "sources_manifest_hash": digest(sources / "manifest.json"),
              "status": "MEMBERSHIP_PREPARED_PRICE_AUDIT_PENDING"}
    if market == "usa":
        checks = diag["secondary_year_end_comparison"]
        result["secondary_year_end_min_jaccard"] = min(row["jaccard"] for row in checks)
    print(f"[{market}] {diag['distinct_symbols']} historical symbols; daily membership count {diag['daily_members_min']}–{diag['daily_members_max']}", flush=True)
    if prepare_only:
        write_json(report / "preparation_summary.json", result)
        return result
    summary, original, panels = read_snapshot(root, market)
    cfg = read_yaml(root / "configs" / "experiment.yaml")
    start, end = summary["start"], summary["end_exclusive"]
    calendar = panels["adj_close"].index
    primary_cal = calendar[(calendar >= START) & (calendar < END)]
    nominal, tradable = masks(intervals, primary_cal)
    if market == "usa":
        snap_path = root / "data" / "universes" / "usa.snapshot.csv"
        if digest(snap_path) != summary["universe"]["sha256"]:
            raise ValueError("Original US snapshot membership checksum mismatch")
        snap = pd.read_csv(snap_path, dtype=str, keep_default_na=False)
        ciks = {r.symbol: r.security_id.strip().lstrip("0") for r in snap.itertuples(index=False) if r.security_id.strip().lstrip("0")}
        identity_screen = secondary_us_mask(sources, tradable, ciks)
    else:
        identity_screen = tradable.copy()
    symbols = nominal.columns.tolist()
    tradable_symbols = set(tradable.columns[tradable.any()])
    existing = set(panels["adj_close"].columns)
    new = sorted(tradable_symbols - existing)
    raw_folder = root / "data" / "raw" / "membership" / market / f"{start}_{end}"
    output = root / "data" / "processed" / "membership" / market / "2018-01-01_2026-01-01"
    records = [{"symbol": s, "status": "reused_verified_snapshot_panel"} for s in symbols if s in existing]
    records += [{"symbol": s, "status": "nontradable_placeholder_only"} for s in symbols if s not in tradable_symbols and s not in existing]
    failure_file = report / "historical_download_failures.json"
    failures = json.loads(failure_file.read_text(encoding="utf-8")) if failure_file.exists() else {}
    extra = {f: {} for f in FIELDS}
    print(f"[{market}] reusing {sum(s in existing for s in symbols)} verified histories; {len(new)} supplemental candidates", flush=True)
    for n, s in enumerate(new, 1):
        record = {"symbol": s}
        # Reuse prior failed attempts on resume, unless requested or a cached file is present.
        csv_path = raw_folder / (s.replace("^", "INDEX_") + ".csv")
        if s in failures and not retry_failed and not csv_path.exists():
            record.update({"status": "previously_unavailable", "error": failures[s]})
        else:
            try:
                kwargs = {} if fetch is None else {"fetch": fetch}
                raw, provenance = cached_price(s, start, end, raw_folder, 0,
                    cfg["data"]["delay_seconds"], **kwargs)
                frame, quality = clean(raw, start, end)
                if frame.empty:
                    raise ValueError("No valid OHLCV rows")
                for field in FIELDS:
                    extra[field][s] = frame[field].reindex(calendar)
                record.update(provenance)
                record.update(quality)
                failures.pop(s, None)
            except Exception as exc:
                record.update({"status": "unavailable", "error": str(exc)})
                failures[s] = str(exc)
            write_json(failure_file, failures)
        records.append(record)
        write_csv(pd.DataFrame(records), report / "historical_download_manifest.csv")
        print(f"  {n:>3}/{len(new)} {s:18} {record['status']}", flush=True)
    for field in FIELDS:
        # Include all historical membership symbols, even unavailable ones (all NaN).
        # Original data matrices remain unchanged; no imputations.
        panels[field] = pd.concat([panels[field], pd.DataFrame(extra[field], index=calendar)], axis=1).reindex(columns=symbols)
        write_panel(panels[field], output / f"{field}.csv.gz")
    # Keep full original price history (warm-up) and primary-period membership masks separate.
    for name, mask in [("membership_mask", nominal), ("tradable_spell_mask", tradable), ("membership_identity_screen_mask", identity_screen)]:
        write_panel(mask.astype("uint8"), output / f"{name}.csv.gz")
    coverage, eligible = availability(panels, nominal, tradable, cfg["research"]["train_days"], cfg["data"]["min_training_coverage"])
    eligible = eligible & identity_screen
    write_panel(eligible.astype("uint8"), output / "formation_eligible_mask.csv.gz")
    write_panel(coverage.astype("uint8"), output / "quoted_member_mask.csv.gz")
    # Benchmark history is reused, with exact provenance.
    from shutil import copyfile
    output.mkdir(parents=True, exist_ok=True)
    copyfile(original / "references.csv.gz", output / "references.csv.gz")
    status_by_symbol = pd.DataFrame(records).set_index("symbol").status.to_dict()
    write_csv(pd.DataFrame(records), report / "historical_download_manifest.csv")
    daily = pd.DataFrame({"date": primary_cal, "members": nominal.sum(axis=1).values,
        "tradable_spells": tradable.sum(axis=1).values, "quoted_members": coverage.sum(axis=1).values,
        "formation_eligible": eligible.sum(axis=1).values, "screened_members": identity_screen.sum(axis=1).values})
    daily["quoted_fraction"] = daily.quoted_members / daily.tradable_spells
    write_csv(daily, report / "daily_membership_coverage.csv")
    by_symbol = pd.DataFrame({"symbol": symbols, "member_days": nominal.sum(axis=0).values,
        "tradable_member_days": tradable.sum(axis=0).values, "quoted_member_days": coverage.sum(axis=0).values,
        "formation_eligible_days": eligible.sum(axis=0).values, "screened_member_days": identity_screen.sum(axis=0).values,
        "data_status": [status_by_symbol.get(s, "unavailable") for s in symbols]})
    by_symbol["quoted_fraction"] = by_symbol.quoted_member_days.div(by_symbol.tradable_member_days.replace(0, np.nan))
    write_csv(by_symbol, report / "symbol_membership_coverage.csv")
    yearly = []
    issues = []
    for year, group in daily.groupby(daily.date.dt.year):
        fraction = float(group.quoted_members.sum() / group.tradable_spells.sum())
        row = {"year": int(year), "sessions": len(group), "min_members": int(group.members.min()),
               "max_members": int(group.members.max()), "member_day_quote_coverage": fraction,
               "min_daily_quote_coverage": float(group.quoted_fraction.min()),
               "secondary_identity_screen_fraction": float(group.screened_members.sum() / group.tradable_spells.sum()),
               "min_formation_eligible": int(group.formation_eligible.min()),
               "year_end_formation_eligible": int(group.formation_eligible.iloc[-1])}
        yearly.append(row)
        # Engineering floor, not evidence of unbiased results.
        if fraction < .80 or row["min_daily_quote_coverage"] < .65 or row["min_formation_eligible"] < 10:
            issues.append(f"{year}: historical coverage below prespecified engineering floor")
    write_csv(pd.DataFrame(yearly), report / "yearly_membership_coverage.csv")
    if failures:
        write_json(failure_file, failures)
    result.update({"status": "MEMBERSHIP_PRICE_AUDIT_REVIEW_REQUIRED" if issues else "MEMBERSHIP_PRICE_AUDIT_COMPLETE_WITH_CAVEATS",
        "snapshot_histories_reused": sum(s in existing for s in symbols),
        "supplemental_candidates": len(new),
        "member_days_excluded_by_secondary_identity_screen": int((tradable & ~identity_screen).sum().sum()),
        "symbols_with_quoted_member_days": int((by_symbol.quoted_member_days > 0).sum()),
        "tradable_symbols_with_no_quoted_member_days": int(((by_symbol.tradable_member_days > 0) & (by_symbol.quoted_member_days == 0)).sum()),
        "min_annual_member_day_quote_coverage": min(r["member_day_quote_coverage"] for r in yearly),
        "issues": issues, "yearly_coverage": yearly,
        "processed_dir": str(output.relative_to(root)),
        "panel_hashes": {p.name: digest(p) for p in sorted(output.glob("*.csv.gz"))},
        "price_window": [start, end], "completed_at_utc": now_utc(),
        "caveat": "Reconstructed date-specific membership reduces current-snapshot bias; missing delisted data, uncertain ticker identity, incomplete announcements, proxy calendars, corporate actions and borrow feasibility remain. Not survivorship-bias-free."})
    write_json(report / "summary.json", result)
    print(f"[{market}] {result['status']} | minimum annual member-day quote coverage {result['min_annual_member_day_quote_coverage']:.1%}", flush=True)
    return result
