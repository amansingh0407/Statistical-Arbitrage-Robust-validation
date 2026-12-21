# Statistical Arbitrage with Robust Validation

Cross-market quantitative research: Nifty 50 & S&P 500.
**Phase 1 — Foundation and data engineering.** Includes real current constituent snapshots (50 Nifty 50 and 503 S&P 500 securities, retrieved 2026-12-21); no historical stock-price dataset or backtest results included.

## Quick start — Windows PowerShell in VS Code

Extract this folder. Open the extracted `statistical-arbitrage-robust-validation`
folder in VS Code (File → Open Folder). Open Terminal → New Terminal and run:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe run_experiment.py --smoke
```

If Python 3.12 is not installed, use `py -0p` to list versions and replace
`py -3.12` with an installed 3.10–3.13 version. No PowerShell activation required.
For macOS/Linux, use `python3 -m venv .venv` and replace
`.\.venv\Scripts\python.exe` with `.venv/bin/python`.

Offline tests and live smoke checks (including a separate 2010–2025 sample run) passed in the development environment. Both local smoke outputs should say `SMOKE_PASS`. Once successful:

```powershell
.\.venv\Scripts\python.exe run_experiment.py --market both
.\.venv\Scripts\python.exe -m pip freeze > environment-lock.txt
```

A full run may take significant time (553 equities plus reference symbols).
Cached successful requests are reused; rerun after connection or rate-limit
failures. Do not repeatedly hammer an unavailable source. Use
`--market india` or `--market usa` for smaller separate runs. Separate-market runs
write their own persistent reports; the top-level summary covers the most recent invocation.

## What to send back

After **smoke** succeeds, complete the full run and send:
- `outputs/phase1/summary.json` or both individual `summary.json` files if run separately.
- If blocked, send the error and affected `download_manifest.csv` (if present).
- If asked, share `yearly_coverage.csv`, `calendar_coverage.csv` and `off_calendar_dates.csv` for detailed review.

Phase 1 is not complete just because the code runs. We must review actual data coverage,
failed symbols, membership bias and benchmark availability.

## Data architecture

| Folder | Contents |
|---|---|
| configs/ | Market definitions and baseline experiment settings |
| src/statarb/ | Universe parsers, cached data download, price checks, coverage audit |
| data/universes/ | Current snapshot source and metadata; optional historical membership CSV |
| data/raw/ | Per-symbol provider OHLCV/action CSV and checksum metadata (date-range cache) |
| data/processed/ | Validated adjusted open/close, provider close, volume and reference panels (CSV.gz) |
| outputs/phase1/ | Source provenance, download manifest, calendar and annual coverage, readiness |
| data/smoke/, outputs/smoke/ | Isolated connectivity diagnostic (3 symbols per market) |
| tests/ | Offline reproducibility and correctness checks |
| research/ | Baseline protocol and experiment log |

Reference panels have a two-level header (ticker, field); read those using
`pd.read_csv(path, header=[0,1], index_col=0, parse_dates=True)`. Other panels use
one column per ticker and a date index. Missing values remain missing. Non-reference-calendar dates are excluded from aligned panels and reported for investigation (the live India sample had off-calendar observations); equity
panels exclude reference assets. Do not ingest a market whose latest summary is BLOCKED.

## Historical membership / troubleshooting

**Current-snapshot data is an exploratory survivorship-biased fallback.** It is
not a historical constituent list. We require review before calling Phase 1 complete.
See [universe input instructions](data/universes/README.md) for manual import when
endpoints are blocked and for historical membership intervals.
For interval mode, run e.g.
`.\.venv\Scripts\python.exe run_experiment.py --market india --intervals`.

If an existing cached file is corrupt or contains no valid observations, preserve it and its sidecar JSON, then remove both before refetching. Keep raw data and its sidecar JSON together. A checksum mismatch means stop,
preserve the files and investigate before rebuilding the cache.
Yahoo rate-limit or connectivity failures should be retried later, not hidden.
If benchmark, calendar, data coverage or expected universe count fails, the
market is marked BLOCKED. No forward filling, no artificial data.
Snapshots are cached unchanged; never refresh silently during a study.
Do not publish downloaded vendor data without checking terms.

## Four phases

1. Foundation & data engineering (current)
2. Distance, cointegration, Kalman, portfolio backtesting with costs
3. Robust walk-forward, holdout and sensitivity validation
4. Streamlit dashboard, GitHub, working paper and admissions report

Research design and limits: [protocol](research/protocol.md).
