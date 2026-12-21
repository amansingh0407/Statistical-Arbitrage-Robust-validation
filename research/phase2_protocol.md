# Phase 2 — Strategy engine and backtest (development only)

Phase 1 files, SHA-256 provenance and data quality reports are preserved. Use the repaired
Indian historical-membership panels and US historical-membership panels, not the
survivorship-biased 2026 current-constituent snapshot. Use price data through 2019-12-31
only for fitting and development outputs. The common primary study remains 2018–2025;
2018–2019 is the designated development integration period, 2020–2022 the future
walk-forward validation period, 2023–2025 the locked final holdout. The code rejects a
Phase 2 cutoff later than 2020-01-01. Phase 1 data quality inspection is not strategy tuning.

## Predeclared choices

- 252 daily formation closes, 63 trading-session test blocks, last formation close
  reselects each fold. Membership, formation eligibility and liquidity only as of formation.
  Earlier primary-market prices remain available for warm-up.
- Complete positive training histories (stricter than Phase 1's 95% threshold) and a
  median provider-close-times-volume proxy of at least INR 10 million or USD 1 million
  in the training window. These are research assumptions, not market-impact estimates.
  Zero-volume vendor records are flagged as no observed trade, not used as predicted liquidity.
- Rank all possible complete-history pairs by squared Euclidean distance of prices normalized
  to their first formation close. Use the same capped candidate pool (300; 60 in smoke)
  for all strategies, deterministic order and up to five disjoint pairs per fold. No future
  sector classifications or future completeness filter.
- Distance baseline: normalized-price difference, unit dollar hedge ratio.
- Cointegration: first-difference and level ADF screening for I(1), Engle–Granger on
  normalized log prices, intercept, fixed lag 1, unadjusted p < 0.05, OLS beta 0.1–5;
  rank passed pairs by raw p-value then distance. This is exploratory screening, not
  multiple-testing-adjusted statistical discovery; Phase 3 will address false discoveries.
- Kalman: exactly the same pair list as cointegration. Random-walk intercept and beta,
  OLS fit to first 60 formation closes, then filter through remaining formation observations.
  R is initial residual variance, Q is diag(0.01 R, 0.05 R); Joseph covariance update.
  Trade using prediction innovation computed before assimilating the current observation.
  Updated beta becomes available only for next-open targets.
- For all models, calculate z-score against preceding 60 observed residuals; include no
  current observation in mean or variance. Missing observations are not imputed; Kalman
  prediction covariance advances while missing. Entry at ±2, exit at ±0.25 toward/crossing
  equilibrium, adverse stop at ±4, no entry beyond stop, max 30 sessions.
- Signal at close; orders at a subsequent common valid adjusted open. No same-close fills.
  If membership has left at effective-date open, scheduled exit; if either leg's opening
  quote is missing, defer paired exit rather than inventing a liquidation or using a
  subsequent close at that open. Cancel old-fold signals and close at next open; no new
  entry when the portfolio's evaluation window ends. Terminal open positions and missed
  exit attempts are explicit and metrics remain provisional.
- One shared ledger (cash plus marked adjusted-price units), one million local-currency
  initial capital, gross target 0.95x pretrade NAV, maximum order target 1x pretrade NAV,
  five equal gross slots with no overlapping stocks. No portfolio reallocation based on
  future returns. Pair y/x dollar notionals in ratio 1:beta. Daily targets rebalanced using
  the previous valid close signal; mark-to-market drift, funding and fees can push marked
  gross exposure above 1x, explicitly reported. Fixed and adaptive models follow same
  rebalancing policy with different hedge ratios. Net exposure may not be zero.
- One-way per-leg cost 15 bps of traded notional, borrow 100 annual bps of marked shorts
  and negative cash financing 500 bps, business-session accrual /252. Cash interest zero.
  These are experimental assumptions, not verified market/broker terms. Adjusted series
  proxy total-return units, not actual exchange share fills; dividends are not added again.
  Actual borrow availability (especially India overnight) is not assumed. No liquidity-based
  capacity claim. Execution assumes recorded opening quote, using positive reported volume
  only as ex-post no-print data-quality filter; it does not size orders using same-day volume.
- If a held position lacks a current closing quote, carry last observed accounting mark
  only (not a synthetic execution or training value); expose stale notional, blocked
  exits and terminal unresolved quantities. Borrow on marked shorts remains charged.
  Price gaps can smooth measured daily P&L; flag results and test conservative handling in Phase 3.
- Gross result is same realized trades with daily cost addback, not independently re-run
  cost-free trading. Net result includes all ledger costs. Risk-free 0 for development,
  local-currency risk-free sensitivity and total-return benchmarking later. Report cumulative
  and annualized return, volatility, Sharpe/Sortino, drawdown, Calmar, turnover, closed-trade
  win rate, holding periods, cash/exposure, costs and unresolved positions.

## How to run

From the original project folder:
`python -m pip install -r requirements-phase2.txt`
`python -m pytest -q`
`python run_phase2.py --market both --smoke`
`python run_phase2.py --market both`

Smoke uses at most two folds and fewer candidate tests. Development runs all 2018–19
folds. Outputs are separate under `outputs/phase2/smoke/` and
`outputs/phase2/development/`, by market and model. Candidate tests, selected pairs,
daily ledger, executed leg orders, closed episodes, signal diagnostics, unresolved holdings,
metrics and hashes are saved. No holdout returns are generated.

## Limits and next phase
A mechanically valid run does not establish profitable or unbiased statistical
arbitrage; free delisted prices and identity gaps remain nonrandom, corporate-action
adjusted prices are approximate, and the S&P/Nifty reference calendars omit some sessions.
Phase 3 must test data leakage, selection bias, dependence-aware multiple testing,
parameter and transaction-cost sensitivity, block bootstrap, regimes, matched universe sizes,
higher-coverage subperiods, execution feasibility and conservative stale/delist policies.
At no point optimize using the locked holdout.
