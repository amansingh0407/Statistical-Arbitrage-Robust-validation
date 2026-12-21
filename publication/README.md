# Publication bundle

This directory is the read-only, shareable publication derived from an authenticated, completed local research run. It contains no raw vendor-price panel and no individual stock order logs.

## Read the results

- [Interactive dashboard](index.html): open directly in a modern browser; no network, server or external JavaScript required. Filters only change the displayed evidence, never a model.
- [Working paper](research_paper.pdf) and [editable paper source](research_paper.md).
- [Full model/scenario comparison](results.csv), [primary tests](primary_inference.csv), [bootstrap intervals](bootstrap_intervals.csv), [formation diagnostics](formation_diagnostics.csv), [paired estimates](paired_differences.csv), [regime diagnostics](regime_diagnostics.csv), [aggregate portfolio paths](portfolio_paths.csv).
- [Release manifest](release_manifest.json): file hashes, original protocol identifiers and publication metadata.

Returns in CSV are fractions (0.01 = 1%). Portfolio path NAVs are rebased to 1 at initial capital. Drawdown is relative to the historical peak including initial capital. Gross same-trade cost addback is not a frictionless rerun. A missing Sharpe or p-value is unavailable, not zero. BY-corrected inactive strategies may have zero return and no trades. Sensitivity cases are validation-only descriptive alternatives.

## Reproduce the publication

From the project root, use the same frozen environment and unchanged Phase 1-3 results:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-phase4.txt
.\.venv\Scripts\python.exe run_phase4.py --author "Your Name"
.\.venv\Scripts\python.exe run_phase4.py --verify-only
```

Publication is independent of the original holdout runner. It checks the frozen research configuration, source evidence, validation lock, holdout-attempt record, stage artifact hashes and key metrics against the daily ledger; it does not train, select pairs or execute simulated trades. It refuses to overwrite an existing publication directory. Preserve any original release before generating a revision. A hash chain supports local audit but is not independent verification.

## Repository hygiene

See README_PHASE4.md in the project root. Review source-data redistribution terms before pushing any data or third-party membership sources. Preserve licenses/attribution. Use selective staging; do not upload the virtual environment, data caches, raw NSE BhavCopy archives, or private paths. The derived aggregate publication can be shared after your review; it is a working paper, not a peer-reviewed or independently reproduced result.
