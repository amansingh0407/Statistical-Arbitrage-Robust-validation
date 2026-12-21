# Statistical Arbitrage with Robust Validation

Independent quantitative research project comparing equities in the Nifty 50 and S&P 500. Three pairs models share one event-driven portfolio ledger: normalized-price distance, Engle-Granger/OLS cointegration and adaptive Kalman hedging. Evaluation is native currency and uses reconstructed historical date-specific membership, conservative cost assumptions and chronological validation.

## Results

Open the generated [research dashboard](publication/index.html) locally, or publish the aggregate `publication/` contents through a configured GitHub Pages deployment after reviewing rights and outputs. Read the [working paper](publication/research_paper.pdf), [complete results](publication/results.csv) and [final inference](publication/primary_inference.csv). The final holdout remains frozen: report adverse outcomes and inactive corrected specifications as they occurred.

| Phase | Deliverables |
|---|---|
| 1 | Historical daily price/cache engineering, membership audit and Indian exchange-file calendar repair |
| 2 | Causal pairs models, cash/NAV ledger, cost accounting and development results |
| 3 | Walk-forward validation, BY pair correction, Holm return tests, circular block bootstrap, costs/parameters/universe stress, locked holdout |
| 4 | Read-only interactive dashboard, PDF and Markdown working paper, aggregate CSVs and checksummed release |

## Quick start (existing completed study)

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-phase4.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe run_phase4.py --author "Your Name"
.\.venv\Scripts\python.exe run_phase4.py --verify-only
Start-Process .\publication\index.html
```

No Python server or Streamlit instance is required. Keep the frozen NumPy, pandas, SciPy, statsmodels, PyYAML and Python versions unchanged. Publication uses only previously saved outputs, not new market prices. If a previous evidence hash or environment check fails, investigate; do not recreate the holdout to bypass the check.

## Research chronology

- Data: free Yahoo Finance histories, reconstructed constituent histories, reference calendars and ETF benchmark proxies. See [data protocol](research/protocol.md), [membership protocol](research/historical_membership_protocol.md) and [Indian calendar repair protocol](research/nse_calendar_repair_protocol.md).
- Development 2018–2019: [model and execution protocol](research/phase2_protocol.md).
- Validation 2020–2022: [prespecified validation and inference protocol](research/phase3_protocol.md). Phase 3 validation-only sensitivities must not become a post-hoc parameter search.
- Holdout 2023–2025: one final attempt after lock, using the fixed baseline and BY specifications. Never rerun to seek a better result.
- Publication: [release notes](research/phase4_release.md).

For a separate researcher attempting an independent study from scratch, see the original Phase 1 README and protocols. Downloads and historical provider corrections can change, so this is not a promise of identical results without the original source caches. Exact run evidence and source hash identifiers are retained locally. Public source snippets may require independent access and permissions; do not falsely describe a public-code-only copy as a bit-for-bit reproducible data bundle.

## Repository structure

```
configs/                  # frozen stage and market configurations
src/statarb/               # research + read-only publication source
tests/                     # regression and synthetic tests
research/                  # protocols and source attribution
dashboard/                 # offline dashboard template
data/                      # local source caches (do not publish by default)
outputs/                   # original development, validation and holdout evidence (local)
publication/               # final shareable aggregate dashboard, paper and CSVs
run_experiment.py          # Phase 1 snapshot data
run_membership_audit.py    # historical membership
run_calendar_repair.py     # exchange-file repair
run_phase2.py              # development
run_phase3.py              # validation and guarded holdout
run_phase4.py              # read-only publication
```

## Preparing a public GitHub repository

Do not stage the entire project blindly. Check `git status --short` and review every staged file. After review, stage your own code and protocols selectively, and include the derived `publication/` folder. Exclude unlicensed vendor data, historical constituent datasets or third-party archives unless independently authorized. Keep the license/attribution required by each third-party source if it is redistributed. Bundled source-dependent membership/calendar tests require the documented original source files to be present; a clean public clone without them cannot reproduce those tests. Do not add a software license claiming rights over third-party data. A public release can expose the aggregate dashboard via GitHub Pages by deploying the reviewed contents of the publication folder.

## Limitations

This is a research backtest, not financial advice or a live trading system. Actual borrowing availability, liquidity and fills are not established; costs are assumptions. Data coverage, corporate actions, ticker identities, survivorship/delist omissions, membership reconstruction, benchmark proxy quality, finite samples and dependence remain relevant. Neither no-trade results nor lack of statistical significance are proof that an effect can never exist. See the working paper for the actual study findings.
