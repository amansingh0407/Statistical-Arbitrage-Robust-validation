# Experiment log

| Checkpoint | Status |
|---|---|
| Four-phase scope and baseline protocol | Drafted; pending real-data audit |
| Modular Phase 1 pipeline | Implemented |
| Offline tests | 12 tests passed on Python 3.12; unit tests use synthetic fixtures only |
| Live price / universe acquisition | Live short-window and 2010–2025 sample tests passed; full historical universe pending local run |
| Historical index membership | Real snapshots captured 2026-12-21: 50 India / 503 US; historical intervals importer available |
| Real performance results | None |
| Phase 2 | Not started |

Record dates, source changes, config revisions, universe membership limitations and reasons for
exclusions here. Do not tune on final holdout results.


## Live provider verification — 2026-12-21

Downloaded real data in an isolated test folder using pandas 2.3.3, yfinance 1.9.0,
Python 3.12; all 10 requested securities/references returned valid rows in both
the six-month connectivity test and expanded 2010–2025 sample test.

| Market | Equity test symbols | Index calendar sessions (2010–25) | ETF benchmark coverage |
|---|---|---:|---:|
| India | INFY.NS, RELIANCE.NS, TCS.NS | 3,929 | 3,928 / 3,929 |
| US | AAPL, JPM, MSFT | 4,024 | 4,024 / 4,024 |

All sample equities covered 100% of their reference sessions and exceeded 95%
annual coverage. India equity histories also contain 20 observations outside
the reference-index calendar (ETF: 19); these are omitted from the aligned panels,
not imputed. Review the off-calendar dates in the full audit and confirm the
calendar policy before strategy simulation. The US sample has no off-calendar rows.
These are availability diagnostics, not financial performance findings.
Full-universe historical prices and verified historical constituents are not yet available.
