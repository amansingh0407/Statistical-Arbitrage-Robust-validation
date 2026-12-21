# Research protocol — Phase 1 baseline (v0.1)

**Status:** baseline design frozen for data acquisition only; no returns have been examined.
The actual eligible universe, benchmark coverage, sample dates, and final parameters are
subject to a documented data audit and must be locked before holdout evaluation.

## Research question and comparisons

Can static cointegration and adaptive Kalman hedge ratios outperform a traditional
distance measure, net of assumed trading and borrowing costs, in India and the US?
Compare distance vs cointegration using identical formation windows and capital rules;
compare static OLS vs Kalman on identical pairs as a controlled hedge-ratio experiment.
Compare Nifty 50 vs S&P 500 and a matched-size US sample selected prospectively with a fixed seed.

## Data and timing

- Daily 2010-01-01 to 2025-12-31, download end exclusive 2026-01-01.
- India and US separate exchange-local sessions and currencies (INR/USD).
- Yahoo via yfinance: preserve provider OHLC, adjusted close, volume and available corporate-action columns.
  Adjust OHLC using adjusted close / provider close; do not describe provider OHLC as original
  unadjusted exchange ticks. Provider history may be revised and is not point-in-time.
  Adjusted price series proxy total returns; later corporate actions can rescale earlier prices.
  Normalize within training folds, do not use absolute back-adjusted price levels as liquidity filters,
  and do not add dividends again to adjusted-return P&L.
- Index prices (^NSEI, ^GSPC) proxy market sessions. ETF adjusted histories (NIFTYBEES.NS, SPY)
  proxy total-return benchmarks, not official TRIs. Check missing dates and benchmark coverage.
- Cache source, retrieval timestamps, SHA-256 hashes and version metadata. Do not silently refresh.
- Never fill missing prices across trading dates, invent delisted history or assume zero volume is tradable.
  Use the available close/open/volume and enforce train-only coverage and liquidity criteria in Phase 2.
  Treat missing execution quotes as untradeable, not zero-return liquidations.
- Default snapshots are current constituents, not eligible point-in-time universes. They may include
  additions after the sample ends and exclude deleted firms. Results from this mode are exploratory
  and survivorship-biased, not historical index strategy estimates. Prefer sourced membership intervals.
  Audit counts, effective dates, identifier continuity and delisted data retrieval before declaring
  historical membership reliable. Schema validity and year-end counts are not proof of completeness.
- Free public candidates: Nifty Indices constituent snapshots and historical rebalancing notices;
  Wikipedia's S&P 500 historical change archive is a secondary candidate only. Verify changes against
  index announcements, reconstruct inclusions/exclusions, and document missing dates/ticker histories.
  Do not claim either history is reconstructed yet.

## Chronology and baseline

2010–2015 development; 2016–2022 nested walk-forward evaluation; 2023–2025 final locked holdout.
Formation: 252 market sessions ending at decision date; trade: next 63 sessions (initial design).
Use price observations only up to each decision date; fit all transforms, pair screens and thresholds
inside formation data. Entry |z|=2, exit |z|<=0.25, stop |z|>=4 are initial candidate values.
Close signal executes at the next valid open or a documented later execution; use consistent
gross capital, concentration, exposure, holding-period and risk rules across all methods.
Do not examine holdout strategy returns, pair rankings or tuned parameters until methodology is locked.

## Validation and reporting (Phases 2–3)

Unit tests first; compare distance, cointegration and Kalman; Engle–Granger and stationarity tests;
dependence-aware multiple-testing correction, nested training-only tuning, block bootstrap,
placebos, deflated Sharpe where applicable, parameter sensitivity, regime and subperiod analysis.
Cost scenarios 0/5/15/30/50/100 one-way bps of traded notional plus separate borrow and financing
assumptions. These are experimental assumptions, not quoted broker fees. Indian short positions
are theoretical pending documented short-borrow feasibility; US borrow constraints also apply.
Use gross and net returns, CAGR, volatility, Sharpe, Sortino, drawdown, Calmar, turnover,
trade/holding statistics, market beta/alpha and uncertainty; consistent local risk-free rates
and capital base. Positive returns are not a completion requirement.

## Phase 1 gate

1. Offline tests pass and both live smoke tests pass.
2. Both full market datasets, manifest, coverage reports and checksummed files exist.
3. Review every failure and annual coverage; explicitly accept or replace survivorship-biased
   snapshots; establish benchmark availability, date window and data exclusions.
4. Record changes and approve the final research protocol before starting Phase 2.
The program's DATA_READY_WITH_MEMBERSHIP_CAVEAT is an engineering readiness flag, not
scientific proof of unbiased membership or regulatory execution feasibility.

## Sources to consult

- Nifty constituent CSV: https://nsearchives.nseindia.com/content/indices/ind_nifty50list.csv
- Alternate Nifty constituent CSV: https://www.niftyindices.com/IndexConstituent/ind_nifty50list.csv
- US snapshot: https://en.wikipedia.org/wiki/List_of_S%26P_500_companies
- US history candidate: https://en.wikipedia.org/wiki/Historical_components_of_the_S%26P_500
- yfinance price history API: https://ranaroussi.github.io/yfinance/reference/yfinance.price_history.html
- Research literature: Engle & Granger; Gatev et al.; Kalman; Avellaneda & Lee; Benjamini & Hochberg;
  Politis & Romano; Bailey & López de Prado. Verify bibliographic details in Phase 4.

Raw market data is for local research; do not publish the vendor data without checking usage rights.
