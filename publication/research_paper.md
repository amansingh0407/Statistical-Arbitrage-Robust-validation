INDEPENDENT QUANTITATIVE RESEARCH  |  WORKING PAPER


# Statistical arbitrage under robust validation


Distance, cointegration and adaptive Kalman pairs trading across Indian and U.S. equities


Aman Singh  |  2018-2025 empirical study


### Abstract


This study asks whether equity pairs can generate repeatable positive net returns after accounting for search multiplicity, transaction costs and temporal dependence. Three models share a chronology-aware portfolio ledger and reconstructed historical membership for Nifty 50 and S&P 500 equities. The design separates development (2018-2019), walk-forward validation (2020-2022) and a locked final holdout (2023-2025). Costs and model assumptions were frozen before Phase 3.


In the final holdout, 6 of six baseline portfolios had negative cumulative net returns and 0 of six primary null hypotheses of nonpositive mean return were rejected after Holm adjustment (6 with inference available). The baseline specifications closed 671 pair episodes; the BY-corrected cointegration and Kalman specifications closed 0. These outcomes are conditional on the tested models and free-data constraints, not a general proof about all forms of statistical arbitrage.


### Research design and headline evidence


| Stage | Baseline trades | Positive portfolios | Primary rejections |
| --- | --- | --- | --- |
| 2018-2019 | 435 | 1 / 6 | Exploratory |
| 2020-2022 | 666 | 0 / 6 | 0 / 6 |
| 2023-2025 | 671 | 0 / 6 | 0 / 6 |

Keywords: pairs trading; cointegration; Kalman filter; multiple testing; walk-forward validation; transaction costs.



---


## 1. Data and experimental design


Daily adjusted-price histories and volume are obtained through Yahoo Finance via yfinance. Constituent histories are reconstructed from documented historical source records and checked against current constituent snapshots. The study uses date-specific membership and identity screens rather than intentionally assigning current members to all past dates. Residual missing delisted histories, uncertain symbol continuity and incomplete membership records can still bias returns.


| Universe | Currency | Benchmark proxy | Min annual quote coverage |
| --- | --- | --- | --- |
| Nifty 50 | INR | NIFTYBEES | 97.97% |
| S&P 500 | USD | SPY | 80.73% |

The calendar is inferred from reference index sessions, not an independently complete exchange calendar. Adjusted ETF proxies are not official total-return indices. An NSE BhavCopy repair was documented for 2025-03-18. Coverage is the minimum annual quoted member-day fraction from the historical-membership audits, not proof of complete historical data.


### Chronological separation


| Research stage | India folds | USA folds | Use |
| --- | --- | --- | --- |
| 2018-2019 | 8 | 8 | Integration and exploration |
| 2020-2022 | 12 | 12 | Prespecified stress cases |
| 2023-2025 | 12 | 12 | Final one-attempt evaluation |

Each stage starts at fresh local-currency capital; returns are not a single eight-year compounded investment. Formation uses 252 closes, and nominal test blocks contain 63 sessions. Membership and median notional screens apply at formation. Rolling refits can use earlier sessions of the same evaluation period, but the protocol does not choose parameters using holdout outcomes.


Price panels were authenticated against the Phase 1 audit. Stage 3 files were frozen before smoke validation; the lock binds validation evidence to the holdout attempt. Prefix replay removes later sessions and checks earlier ledger/order results within numerical tolerance. This is a limited leakage audit, not an independent proof of correctness.



---


## 2. Strategy and execution methodology


### Formation and spread models


Distance selection follows the normalized-price matching idea in Gatev, Goetzmann and Rouwenhorst (2006) [1]. Eligible pairs are ranked by the sum of squared differences of prices normalized to the first formation close. The distance model trades normalized-price spread deviations with unit dollar hedging.


The static cointegration model first screens log prices for I(1) behavior using fixed-lag ADF tests, then applies Engle-Granger testing [2] to the distance-ranked candidate pool (up to 300). Raw p-value must be below .05 with a bounded positive OLS hedge coefficient. A maximum of five disjoint pairs is selected. The Kalman specification uses the same selected pairs, with a random-walk intercept and hedge coefficient, training calibration and pre-update innovations [3].


| Parameter | Fixed baseline |
| --- | --- |
| Formation / test | 252 closes / 63 sessions |
| Signal history / entry | 60 prior observations / 2 <= \|z\| < 4 |
| Exit / adverse stop / max holding | \|z\| crosses toward 0.25 / 4 / 30 sessions |
| Pair slots / candidate tests | 5 disjoint / 300 maximum |
| Gross target / order ceiling | 0.95x / 1.00x pretrade NAV |
| Starting capital | 1,000,000 local currency units |
| One-way cost / borrow / funding | 15 bps / 100 annual bps / 500 annual bps |

### Causality and ledger


Signals use the prior residual window before adding the current observation. A close signal leads to the next valid common adjusted open, not a same-close execution. The ledger tracks cash, marked holdings, paired exits, transaction fees, short carrying costs and negative cash financing. No fill is invented when either quote is unavailable. Missing closing marks are carried for accounting only and reported.


The hedged notional ratio approximates a log-price coefficient in dollar exposure units. Portfolio gross marked exposure can drift above the order ceiling and net exposure need not be zero. Borrow availability, market impact, dividends implicit in adjusted prices, funding terms and exact actual execution are not verified.



---


## 3. Development and validation


Development results are exploratory and were not optimized into the final configuration. The same engine and frozen baseline assumptions were used in both markets. Gross cost-addback returns add daily costs to the realized return stream; they are not separately simulated zero-cost portfolios.


| Market / model | Dev gross* | Dev net | Val net | Val Sharpe | Val drawdown |
| --- | --- | --- | --- | --- | --- |
| India / Distance | 4.09% | -1.05% | -1.72% | -0.07 | -8.07% |
| India / Cointegration | 0.80% | -3.46% | -11.38% | -0.58 | -15.08% |
| India / Kalman filter | -1.37% | -5.45% | -10.62% | -0.72 | -13.04% |
| United States / Distance | 3.01% | -1.58% | -11.81% | -1.58 | -11.88% |
| United States / Cointegration | 5.17% | -0.22% | -2.16% | -0.12 | -11.03% |
| United States / Kalman filter | 5.65% | 0.18% | -9.70% | -0.85 | -12.77% |

*Gross is same-trade cost addback. Net return and drawdown are compounded-period path statistics; Sharpe is annualized with assumed zero risk-free rate.


### Cost sensitivity: actual reruns


| Market / model | 5 bps | 15 bps | 30 bps | 60 bps |
| --- | --- | --- | --- | --- |
| India / Distance | 2.77% | -1.72% | -8.09% | -19.63% |
| India / Cointegration | -7.68% | -11.38% | -16.64% | -26.26% |
| India / Kalman filter | -6.56% | -10.62% | -16.39% | -26.83% |
| United States / Distance | -7.30% | -11.81% | -18.16% | -29.54% |
| United States / Cointegration | 2.48% | -2.16% | -8.74% | -20.60% |
| United States / Kalman filter | -5.07% | -9.70% | -16.21% | -27.88% |

Positive-return portfolios at 5, 15, 30 and 60 bps were 2, 0, 0 and 0 of six, respectively. The cost comparison changes actual traded cash and future sizing, so it is distinct from the gross diagnostic. High annual borrowing costs and fixed parameter/risk variations are retained even where they perform worse.



---


## 4. Robustness and multiplicity


Validation includes one-factor reruns at entry z=1.5 and 2.5, history lengths 40 and 90, annual borrowing cost 500 bps, and three fixed-seed matched universes with a maximum of 40 stocks per fold. These comparisons probe sensitivity to assumption changes and search breadth; they do not select a winner or support an additional primary hypothesis.


| Market / model | Baseline | Parameter min/max* | Matched min/max |
| --- | --- | --- | --- |
| India / Distance | -1.72% | -7.06% / 6.10% | -10.55% / 2.50% |
| India / Cointegration | -11.38% | -13.68% / -4.92% | -7.61% / -6.00% |
| India / Kalman filter | -10.62% | -21.01% / -3.48% | -18.61% / -4.42% |
| United States / Distance | -11.81% | -13.95% / -8.11% | -9.66% / -0.96% |
| United States / Cointegration | -2.16% | -10.91% / 0.94% | -16.18% / -1.15% |
| United States / Kalman filter | -9.70% | -12.69% / -5.44% | -16.98% / -7.42% |

*Entry, z-window and borrow cases, not transaction cost reruns. Ranges are descriptive, not uncertainty intervals.


### Pair-level false discovery control


The additional BY specification [4] adjusts the formation cointegration p-values at 5% across all eligible pairs, including those omitted by the distance or I(1) screens (assigned p=1). This is a conservative diagnostic for dependence under valid marginal tests; selection effects, structural breaks and finite-sample test validity remain limitations. The adjustment is per formation and market, not across every fold of the entire study.


| Stage / market | Raw selected* | BY selected* | Raw trades* | BY trades* |
| --- | --- | --- | --- | --- |
| 2020-2022 / India | 120 | 0 | 205 | 0 |
| 2020-2022 / United States | 120 | 8 | 236 | 5 |
| 2023-2025 / India | 120 | 0 | 215 | 0 |
| 2023-2025 / United States | 120 | 0 | 244 | 0 |

*Cointegration and Kalman model instances summed: a shared selected pair can be counted twice. No trading and zero NAV return do not establish successful trading performance.



---


## 5. Locked final holdout results


| Market / model | Net return | Sharpe | Max drawdown | Trades |
| --- | --- | --- | --- | --- |
| India / Distance | -6.30% | -0.61 | -8.95% | 108 |
| India / Cointegration | -10.01% | -0.82 | -13.75% | 103 |
| India / Kalman filter | -9.41% | -1.01 | -12.34% | 112 |
| United States / Distance | -3.38% | -0.84 | -4.42% | 104 |
| United States / Cointegration | -8.14% | -0.67 | -11.32% | 123 |
| United States / Kalman filter | -11.00% | -1.19 | -11.73% | 121 |

*Figure: India baseline holdout net portfolio paths (see the PDF and interactive dashboard).*


*Figure: United States baseline holdout net portfolio paths (see the PDF and interactive dashboard).*


Figures 1-2. Each line is the original locked daily net NAV rebased to a return from initial capital. The two markets use different local currencies. The BY-corrected variants are reported separately rather than silently combined with baseline paths.



---


## 6. Inference, limitations and conclusion


### Primary hypothesis family


We use the circular block resampling approach [5] with 4,000 replications, 20-session primary blocks and 60-session sensitivity blocks. Resampling synchronized within-market daily net returns preserves local serial dependence imperfectly; it does not rerun selection or re-estimate underlying prices. Annualized arithmetic mean and Sharpe intervals are marginal percentile intervals. A null-centered one-sided mean-return test asks whether expected daily net return exceeds zero; Holm [6] adjusts the six baseline tests per stage.


| Market / model | Ann. mean | 95% mean CI | Holm p | Available / reject |
| --- | --- | --- | --- | --- |
| India / Distance | -2.15% | -5.86% to 1.45% | 1.000 | Yes / No |
| India / Cointegration | -3.50% | -8.54% to 1.35% | 1.000 | Yes / No |
| India / Kalman filter | -3.31% | -7.12% to 0.12% | 1.000 | Yes / No |
| United States / Distance | -1.14% | -2.52% to 0.25% | 1.000 | Yes / No |
| United States / Cointegration | -2.76% | -7.39% to 1.88% | 1.000 | Yes / No |
| United States / Kalman filter | -3.85% | -7.40% to -0.49% | 1.000 | Yes / No |

Unavailable inference: 2020-2022 / India / Distance. Unavailable tests are assigned p=1 for family correction. Lack of rejection is not proof that the null is true or that profitable strategies cannot exist.


### Interpretation and limitations


The locked holdout had 0 of six adjusted rejections for positive mean returns and 6 negative baseline returns. The study's conditional evidence does not support declaring a general tradable advantage on the basis of an apparently attractive gross return or an isolated prespecified sensitivity case.


Free-source coverage, reverse reconstruction of constituents, omitted delisted data, proxy calendars and adjusted-price execution can bias results. Short borrow and costs are modeled rather than observed; no capacity or live-feasibility claim follows. Sparse trades and short periods limit statistical power. Prior-benchmark regimes, ex-post quote coverage and a stale-mark haircut are descriptive diagnostics, not independent executable strategies.



---


## 7. Reproducibility and references


The companion offline dashboard and CSV exports contain all baseline and prespecified sensitivity summaries, the final corrected hypotheses, and aggregate daily portfolio paths. The original Phase 1-3 code, outputs and locked protocol are not modified by publication. Underlying vendor-price data and individual trade logs are not redistributed in this publication bundle.


| Evidence | SHA-256 prefix (full hash in release manifest) |
| --- | --- |
| Study protocol | 6564b6f1502f01f58e39331c7443b0c1 |
| Validation summary | 93e31be622ef5eb3105ca4777a344f40 |
| Holdout lock | 9501e787d274fc549397971ad0d53a57 |
| Holdout summary | e7e5d93065fbc957c2d7d6074661ef05 |

Reproduce publication with python run_phase4.py using the existing, completed study and matching frozen environment. Never repeat the final holdout to improve a result. See research/phase2_protocol.md and research/phase3_protocol.md for exact implementation settings.


### References


[1] Gatev, E., Goetzmann, W. N., & Rouwenhorst, K. G. (2006). Pairs trading: Performance of a relative-value arbitrage rule. Review of Financial Studies, 19(3), 797-827. doi:10.1093/rfs/hhj020.


[2] Engle, R. F., & Granger, C. W. J. (1987). Co-integration and error correction: Representation, estimation, and testing. Econometrica, 55(2), 251-276.


[3] Kalman, R. E. (1960). A new approach to linear filtering and prediction problems. Journal of Basic Engineering, 82(1), 35-45. doi:10.1115/1.3662552.


[4] Benjamini, Y., & Yekutieli, D. (2001). The control of the false discovery rate in multiple testing under dependency. Annals of Statistics, 29(4), 1165-1188. doi:10.1214/aos/1013699998.


[5] Politis, D. N., & Romano, J. P. (1992). A circular block-resampling procedure for stationary data. In Exploring the Limits of Bootstrap (pp. 263-270). Wiley.


[6] Holm, S. (1979). A simple sequentially rejective multiple test procedure. Scandinavian Journal of Statistics, 6(2), 65-70.


Independent working paper; not peer reviewed. Methods and results are for research demonstration, not a recommendation to trade.

