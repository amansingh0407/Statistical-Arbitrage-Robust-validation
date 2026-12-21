# March 18, 2025 India calendar repair

The historical membership coverage diagnostic detected 1 quoted member out of 50 on this date
despite otherwise high annual coverage. This was a real exchange session. Yahoo chart responses
for INFY, RELIANCE, TCS, HDFCBANK, ICICIBANK reproduced zero-volume flat OHLC records equal to
the previous close. NSE's official cash-market daily records show actual traded OHLC and volume.
The official index daily file confirms Nifty 50 open and close.

## Method

1. Verify original snapshot and historical-membership price panel SHA-256 hashes. Never overwrite
   them, their summaries, or their raw data. Verify bundled official source files and symbol map
   against the source manifest.
2. For each Indian price column, use the source-dated ticker/ISIN mapping when available, or
   the exact exchange ticker on all three consecutive sessions (March 17–19); require one EQ
   row, stable ISIN and valid officially traded OHLCV each day. No assumed merger successor.
3. Determine provider price-unit and adjusted-price factors solely from March 17 provider prices
   and official OHLC. Cross-check the factor against March 19 and adjusted open on both adjacent
   sessions; require relative agreement to 2 bps. A corporate action or unresolved ticker/scale
   disagreement fails the repair rather than using an arbitrary factor.
4. Replace March 18 with official exchange open, close and volume in the validated existing
   adjusted/provider price units. Volume is split-equivalent shares (official shares divided
   by provider price scale), preserving the close-times-volume traded-notional proxy. For the
   references use the official index OHLC and validated ETF repair. Do not use the March 19
   price to calculate the March 18 value: the following day is only an independent consistency
   check in retrospective data cleaning.
5. Mark rows that cannot be confirmed unavailable for this date; never forward-fill them.
   For other dates retain the original validated panels. Regenerate daily coverage, rolling
   252-session formation eligibility and annual coverage flags with the original floors unchanged.

New data: `data/processed/calendar_repaired/india/{membership,snapshot}/...`.
Source bytes and URL/hash manifest: `research/nse_calendar_repair_sources/`.
Audit and repaired-file hashes: `outputs/phase1_calendar_repair/`.
Use the corrected India price panels for Phase 2; US remains the existing original membership
dataset. If the revised membership coverage still fails, inspect the active-member repair audit.
This is a historical source-quality correction, not parameter tuning. No performance results
have been generated. Do not redistribute vendor/exchange source data without verifying rights.

Residual limitations: missing former/delisted securities (especially US 2018), historical membership
and ticker-identity uncertainty, omitted index-proxy sessions, adjusted-price approximations and actual
borrow/trading feasibility. A corrected engineering audit does not establish unbiased research results.
