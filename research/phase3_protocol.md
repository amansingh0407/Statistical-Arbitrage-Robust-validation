# Phase 3 — Validation and final holdout protocol

## Research freeze and sequence

The Phase 2 development study used 2018–2019. Do not re-optimize its strategies or costs
after observing those outcomes. Freeze the exact Phase 2 config and source code, phase 3
config and source, authenticated Phase 1 manifests and Phase 2 development artifacts,
Python and package versions **before** the first Phase 3 smoke run. Keep all three baseline
models; no winner selection. Phase 3 is research, not a live trading system.

1. Run the validation smoke check (two chronological 63-session folds, 60 distance-ranked
   candidates). This is a pipeline check, not confirmation of significance. Freeze the
   protocol beforehand; smoke outputs use the validation period, never the final holdout.
2. Run full validation **2020-01-01 through 2022-12-31** only, using prior data for training.
   Investigate implementation failures, but report adverse results without tuning.
   Any necessary correction after the freeze must be versioned, justified, and documented;
   do not delete the manifest casually to bypass the guard.
3. Review validation summary, corrected-pair counts, diagnostics, primary inference, and
   sensitivity cases. Do not pick parameters based on validation returns. When expressly
   approved, create the holdout lock, binding the manifest and validation artifacts.
4. Run **2023-01-01 through 2025-12-31** once. Baseline and BY-corrected specifications only;
   no parameter search or cost-scenario search in the holdout. The CLI records an attempt
   before loading final-period prices; retain failed/partial runs and inspect instead of
   silently repeating. Repeated runs or changed frozen files are blocked. The lock is an
   auditable local workflow, not security/access control; manual scripts could bypass it.

## Models and timing

The identical Phase 2 event-driven ledger and three model implementations are used:
distance, fixed Engle–Granger/OLS cointegration, and adaptive Kalman. Cointegration and
Kalman share the same pair list. Every fold starts from the last observed close before
its first evaluation session; use 252 strictly preceding-or-formation closes and 63
evaluation sessions (last block may be shorter or 64 to avoid a one-session tail). Each
fold has independent selection using formation-only membership and liquidity. The portfolio
is continuous within a stage, reset to one million local-currency units at each stage
boundary, exits old folds at the following valid open, and closes at the final open.
The preregistered walk-forward refits may use earlier sessions within the same held-out
period; human parameter tuning is forbidden. A first-fold prefix replay removes later
observations, reselects pairs, and checks that daily accounting and prior orders match
within tight numerical tolerance before the truncated terminal liquidation. This is a targeted leakage audit,
not an exhaustive proof. Chronological data passed to strategy code end before the stage's exclusive end. SHA-256
authentication covers full source files including future rows; those future price values
are not used in validation. See Phase 2 protocol for assumptions, 15 bps one-way leg cost,
100 bps yearly short borrow, 500 bps negative cash financing, and zero risk-free rate.
All are assumed, not observed brokerage/borrow conditions. Returns are native currency,
not FX-adjusted investor returns. Adjusted opening prices are total-return proxies,
and point-in-time membership reconstruction is imperfect. No execution or capacity claim.

## Multiplicity

Baseline uses the unchanged raw p < .05 formation selection from Phase 2. Run an additional
strict cointegration/Kalman variant with Benjamini–Yekutieli (BY) FDR correction at .05,
within each formation/market over **all** eligible pairs before distance or I(1) screening.
For pairs not tested or invalid numeric tests, substitute p=1. Report full family size,
raw/adjusted p-values and BY rejections for screened candidates; do not rerank models by
realized performance. Strict selection can yield zero pairs and remain entirely in cash.
This is a conservative diagnostic of the discovery procedure, not proof of controlled FDR:
Engle–Granger asymptotic p-values, data-dependent screens and structural breaks can violate
test assumptions. BY deals with dependence among *valid marginal p-values*; it does not
repair invalid p-values. Per-fold correction is not lifetime correction across all folds.

Primary inferential family = six baseline market × model mean net return hypotheses
(H0 arithmetic expected daily net return <= 0; H1 > 0), separately for each phase 3 stage.
Apply Holm adjustment across **all six**, unavailable tests count as p=1. No trade,
unresolved terminal position, stale close mark, or degenerate variance => no claim of
significance. Holdout is the final confirmatory family, not the validation results.
No claiming robust alpha just because one p-value passes; check effect size, sensitivity,
coverage, and implementation assumptions.

## Dependence and uncertainty

Circular moving-block bootstrap of realized net daily returns, 4,000 replications,
fixed seed 20261221 + block length, block lengths 20 (primary), 60 (sensitivity).
Sample consecutive wrapped blocks to the original sample length; same indices for all
strategies in a given market. Report percentile 95% intervals for annualized arithmetic
mean (252 × daily mean) and annualized Sharpe (zero risk-free). This arithmetic mean is
not the compounded annualized return in comparison.csv. For the one-sided test, center
the return series under zero mean and calculate the finite-replication tail probability
(1 + count)/(B + 1). Only the 20-session test enters the six-way Holm correction;
60-day results, paired Kalman-minus-static/distance mean differences and confidence
intervals are descriptive diagnostics. Percentile intervals are marginal, not simultaneous.
Bootstrap is conditional on realized positions and selection, does not refit underlying
prices, assumes enough weakly dependent observations and is approximate under regime
changes; few years of returns, stale prices and sparse trades limit power. No iid
trade-level significance or data-snooping-adjusted universal claim.

## Prespecified validation-only sensitivity cases

One-factor-at-a-time **actual portfolio reruns** using the same dates and selected pairs
except the matched-universe cases:
- 5, 30, and 60 bps per-leg transaction costs vs 15 baseline, including rebalances and exits.
- 500 bps annual short borrow vs 100 baseline, other assumptions unchanged.
- Entry z of 1.5 and 2.5 vs 2 baseline; rolling z history 40 and 90 vs 60.
- Matched universe cap of 40 stocks per fold in both markets, selecting from complete-history,
  liquid, eligible stocks at formation with fixed seeds 1049, 2053, 3079. If fewer are
  available use all. Store sampled symbols. This checks sensitivity to search breadth,
  not an exact controlled country comparison or comprehensive random-subset study.
- Prior-session benchmark trend (63-session total return >=0 vs <0), trailing 20-session
  annualized benchmark volatility (>=25% vs <25%), plus ex-post screened/tradable-member
  quote coverage strata (>=90% vs <90%). Mean and volatility within strata are conditional,
  noncontiguous diagnostics, not independently executable portfolios or regime-selection rules.
  Missing benchmark/coverage data have explicit unavailable groups.
- For each baseline compute a retrospective daily stress return subtracting 1% of stale
  marked notional divided by prior NAV per stale session. This is an illustrative haircut,
  not an executable order or a sufficient delisting correction. Actual fills still require
  observed common openings; unresolved terminal positions block sign-off. Historical
  delisted/missing identities may bias results even if no stale holdings occurred.

Sensitivity cases and BY correction are not alternative primary hypotheses searched for
a profitable winner. Final holdout uses frozen baseline and BY variants and descriptive
regime/coverage/stale diagnostics, no validation parameter or cost reruns.

## Commands and artifacts

Use the same virtual environment; no additional dependencies beyond Phase 2.

- python run_phase3.py --stage validation --smoke
- python run_phase3.py --stage validation
- python run_phase3.py --stage lock  (only after reviewing validation)
- python run_phase3.py --stage holdout  (one attempt only)

Outputs in outputs/phase3/smoke, validation and holdout. Every stage records comparison.csv,
primary_holm.csv, market summaries, full baseline/BY order, trade, signal, daily, pair,
fold, candidate and unresolved exports, sensitivity daily and metrics exports, bootstrap,
paired differences and regime summaries. study_manifest.json precedes smoke; holdout_lock.json
and holdout_attempt.json audit the explicit irreversible research checkpoint. Status
REVIEW_REQUIRED means not eligible for a normal holdout lock; inspect cause. A stage
COMPLETE status means simulations finished, **not** demonstrated profitability.

## References for methods

- Benjamini & Yekutieli (2001), The control of the false discovery rate in multiple testing
  under dependency. Annals of Statistics 29(4), 1165–1188. DOI: 10.1214/aos/1013699998.
- Holm (1979), A simple sequentially rejective multiple test procedure. Scandinavian
  Journal of Statistics 6(2), 65–70.
- statsmodels multiple-test adjustment documentation:
  https://www.statsmodels.org/stable/generated/statsmodels.stats.multitest.multipletests.html

