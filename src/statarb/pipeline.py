"""Phase 1 orchestration, coverage checks and date-specific eligibility."""
from __future__ import annotations

import importlib.metadata
from pathlib import Path

import pandas as pd

from .prices import cached_price, clean
from .universe import download_snapshot, load_membership, members_as_of
from .utils import digest, now_utc, read_yaml, write_csv, write_json


def eligible_as_of(panel: pd.DataFrame, universe: pd.DataFrame, mode: str, as_of, train_days: int, min_coverage: float):
    """Do not inspect any row after the formation date; never fill prices."""
    hist = panel.loc[:pd.Timestamp(as_of)].tail(train_days)
    if len(hist) != train_days:
        return []
    members = members_as_of(universe, as_of, mode)
    eligible = [s for s in members if s in hist.columns and hist[s].notna().mean() >= min_coverage
                and pd.notna(hist[s].iloc[-1])]
    return sorted(eligible)


def write_panel(panel: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    panel.to_csv(temp, compression={"method": "gzip", "mtime": 0}, index_label="date")
    temp.replace(path)


def run_market(root: Path, market: str, smoke: bool = False, intervals: bool = False, fetch=None) -> dict:
    cfg = read_yaml(root / "configs" / f"{market}.yaml")
    experiment = read_yaml(root / "configs" / "experiment.yaml")
    settings = experiment["data"]
    start = settings["smoke_start"] if smoke else settings["start"]
    end = settings["smoke_end_exclusive"] if smoke else settings["end_exclusive"]
    base = root / "data" / ("smoke" if smoke else "")
    folder = base / "universes"
    period_tag = f"{start}_{end}"
    raw_folder = base / "raw" / market / period_tag
    processed = base / "processed" / market / period_tag
    report = root / "outputs" / ("smoke" if smoke else "phase1") / market
    report.mkdir(parents=True, exist_ok=True)
    print(f"\n[{market}] {cfg['name']} | {start} to {end} (exclusive)", flush=True)
    if smoke:
        universe = pd.DataFrame({"symbol": cfg["smoke_symbols"], "sector": "smoke"})
        meta = {"mode": "smoke", "source": "predefined connectivity check; not a research universe", "survivorship_bias": True}
    elif intervals:
        universe, meta = load_membership(folder / f"{market}_membership.csv", market)
        overlap = (universe.valid_from < pd.Timestamp(end)) & (universe.valid_to.isna() | (universe.valid_to > pd.Timestamp(start)))
        universe = universe[overlap].copy()
        if universe.empty:
            raise ValueError("No supplied membership overlaps the research period")
    else:
        universe, meta = download_snapshot(market, cfg, folder)
    symbols = sorted(universe.symbol.unique())
    ref = cfg["calendar_symbol"]
    benchmark = cfg["benchmark_symbol"]
    if ref in symbols or benchmark in symbols or ref == benchmark:
        raise ValueError("Reference or benchmark conflicts with equity universe")
    write_csv(universe, report / "universe_used.csv")
    write_json(report / "universe_metadata.json", meta)
    records, frames = [], {}
    all_symbols = [ref, benchmark] + symbols
    for n, symbol in enumerate(all_symbols, 1):
        role = "calendar" if symbol == ref else "benchmark" if symbol == benchmark else "equity"
        record = {"symbol": symbol, "role": role}
        try:
            kwargs = {} if fetch is None else {"fetch": fetch}
            raw, provenance = cached_price(symbol, start, end, raw_folder, settings["retries"], settings["delay_seconds"], **kwargs)
            frame, quality = clean(raw, start, end)
            record.update(provenance)
            record.update(quality)
            if frame.empty:
                raise ValueError("No valid rows")
            frames[symbol] = frame
        except Exception as exc:
            record.update({"status": "failed", "error": str(exc)})
        records.append(record)
        print(f"  {n:>3}/{len(all_symbols)} {symbol:18} {record['status']}", flush=True)
        # Persist incremental manifest so interrupted runs can be diagnosed.
        write_csv(pd.DataFrame(records), report / "download_manifest.csv")
    issues = []
    review_items = []
    if ref not in frames:
        issues.append("Market calendar unavailable; no processed panels written")
    if benchmark not in frames:
        issues.append("Benchmark unavailable")
    if ref in frames:
        calendar = frames[ref].index
        if smoke and len(calendar) < 60:
            issues.append("Smoke calendar has fewer than 60 observations")
        if not smoke:
            for year in range(pd.Timestamp(start).year, pd.Timestamp(end).year):
                if sum(calendar.year == year) < settings["min_full_year_sessions"]:
                    issues.append(f"Calendar has insufficient sessions for {year}")
        daily = {}
        quality_rows = []
        off_calendar_dates = []
        for symbol in all_symbols:
            if symbol not in frames:
                quality_rows.append({"symbol": symbol, "on_calendar_rows": 0, "off_calendar_rows": 0, "calendar_coverage": 0.0})
                continue
            f = frames[symbol]
            on_cal = f.index.intersection(calendar)
            off_cal = f.index.difference(calendar)
            off_calendar_dates.extend({'symbol': symbol, 'date': d.date().isoformat()} for d in off_cal)
            quality_rows.append({"symbol": symbol, "on_calendar_rows": len(on_cal),
                "off_calendar_rows": len(f.index.difference(calendar)), "calendar_coverage": len(on_cal) / len(calendar)})
            daily[symbol] = f.reindex(calendar)
        write_csv(pd.DataFrame(quality_rows), report / "calendar_coverage.csv")
        write_csv(pd.DataFrame(off_calendar_dates, columns=['symbol', 'date']), report / 'off_calendar_dates.csv')
        if off_calendar_dates:
            unique_dates = len({row['date'] for row in off_calendar_dates})
            review_items.append(f'{unique_dates} distinct provider dates are absent from the index calendar proxy; review off_calendar_dates.csv before simulation.')
        equity_frames = {s: daily[s] for s in symbols if s in daily}
        for field in ["adj_close", "adj_open", "volume", "provider_close"]:
            panel = pd.DataFrame({s: f[field] for s, f in equity_frames.items()}, index=calendar)
            write_panel(panel, processed / f"{field}.csv.gz")
        close = pd.DataFrame({s: f["adj_close"] for s, f in equity_frames.items()}, index=calendar)
        # Preserve both index and ETF adjusted OHLCV; index is calendar proxy, ETF benchmark.
        refs = pd.concat({s: daily[s] for s in [ref, benchmark] if s in daily}, axis=1)
        write_panel(refs, processed / "references.csv.gz")
        coverage_years = []
        for year in sorted(set(calendar.year)):
            idx = calendar[calendar.year == year]
            as_of = idx[-1]
            members = members_as_of(universe, as_of, meta["mode"])
            year_cov = close.reindex(columns=members).loc[idx].notna().mean()
            sufficient = int((year_cov >= settings["min_training_coverage"]).sum())
            formation = eligible_as_of(close, universe, meta["mode"], as_of, experiment["research"]["train_days"], settings["min_training_coverage"])
            coverage_years.append({"year": int(year), "calendar_days": len(idx), "members_at_year_end": len(members),
                "members_with_year_coverage": sufficient, "eligible_at_year_end_formation": len(formation)})
            if not smoke and sufficient < settings["min_eligible_symbols"]:
                issues.append(f"{year}: fewer than {settings['min_eligible_symbols']} members meet yearly price coverage")
            if meta["mode"] == "user_supplied_intervals" and not cfg["snapshot_min_count"] <= len(members) <= cfg["snapshot_max_count"]:
                issues.append(f"{year}: supplied membership count at year end outside expected index size")
        write_csv(pd.DataFrame(coverage_years), report / "yearly_coverage.csv")
        if benchmark in daily and daily[benchmark].adj_close.notna().mean() < 0.95:
            issues.append("Benchmark covers under 95% of reference sessions")
        if smoke and any(s not in daily or daily[s].adj_close.notna().mean() < 0.95 for s in symbols):
            issues.append("Smoke symbol missing or under 95% calendar coverage")
    observed = sum(s in frames for s in symbols)
    if observed / len(symbols) < (1.0 if smoke else settings["min_download_fraction"]):
        issues.append("Equity download success fraction below threshold")
    versions = {}
    for dep in ["pandas", "numpy", "PyYAML", "yfinance"]:
        try:
            versions[dep] = importlib.metadata.version(dep)
        except importlib.metadata.PackageNotFoundError:
            versions[dep] = "not installed"
    status = "BLOCKED" if issues else "SMOKE_PASS" if smoke else "DATA_READY_WITH_MEMBERSHIP_CAVEAT"
    hashes = {p.name: digest(p) for p in sorted(processed.glob("*.csv.gz"))} if ref in frames else {}
    result = {"market": market, "status": status, "as_of_utc": now_utc(),
        "universe": meta, "currency": cfg["currency"], "start": start, "end_exclusive": end,
        "calendar_symbol": ref, "benchmark_symbol": benchmark, "benchmark_description": cfg["benchmark_description"],
        "requested_equities": len(symbols), "valid_equities": observed, "issues": issues, "review_items": review_items,
        "processed_dir": str(processed), "panel_hashes": hashes, "dependencies": versions,
        "config_hashes": {f: digest(root / "configs" / f) for f in [f"{market}.yaml", "experiment.yaml"]},
        "warning": "Coverage audit only; membership completeness, corporate actions and actual borrow availability are not established."}
    write_json(report / "summary.json", result)
    print(f"[{market}] {status}: {observed}/{len(symbols)} equity downloads contain valid rows", flush=True)
    return result
