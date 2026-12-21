# Phase 1 upgrade — historical membership

Primary research candidate: calendar sessions from 2018-01-01 through 2025-12-31.
Original 2010–2025 current-snapshot dataset remains intact and exploratory only.
Price history before 2018 can serve as 252-session formation warm-up. Model development
and settings remain distinct from the locked 2023–25 holdout. Main validation dates
and coverage must be confirmed after audit, before strategy returns are viewed.

## Source evidence

Bundled source bytes, SHA-256 manifest, source URLs and upstream license texts are in
`research/membership_sources/`. All files are factual data or attributed source documentation.
Source snapshots were retrieved on 2026-12-21; these retrospectively reconstruct historical
effective membership dates, not data known to the researcher in 2018.

* **India:** [Marketcalls India Index PIT Universe](https://github.com/marketcalls/india-index-pit-universe),
  NIFTY50 membership spells and event/validation tables. Source reports archived-constituent
  reconciliation and 2015–2026 coverage. Use conservative common start 2018; exact event
  completeness is not independently certified. Use source-documented current or last
  symbol for price queries (not a merger-successor substitution). Temporary DUMMY
  entries are included in nominal counts but never selected for trades during that spell.
* **US:** [fja05680/sp500](https://github.com/fja05680/sp500), historical membership snapshots.
  Carry each effective snapshot forward until the next change. Date-specific membership
  is based on original snapshot symbols and normalized Yahoo syntax. The source itself
  warns of historical ticker conventions and missing delisted series.
* **US cross-check:** [lawcal/sp500-components-history](https://github.com/lawcal/sp500-components-history),
  date-added, date-removed and creation dates. Year-end difference lists and Jaccard
  overlaps are diagnostics, not a second official ground truth; source date conventions
  and ticker mappings can disagree. For US formation eligibility, conservatively require the
  ticker to also appear in the secondary date-specific list (and agree with the current
  snapshot CIK where available). Exclusions are counted separately. This screen reduces
  obvious ticker ambiguity but does not validate Yahoo's historical security identity.

Both sources are community reconstructions. No historical sectors are assigned when
not provided reliably. No ticker-history substitution is guessed, no missing prices are
filled, and no claims of fully point-in-time prices or unbiased historical membership
are made. US security identity is ticker-only and must be reviewed, especially
for changed/reused tickers. Historical/noncurrent symbols that Yahoo cannot recover
are reported, including member-day quote coverage rather than just download counts.
Availability is likely nonrandom and remains a potential survivorship bias.

## Coverage and handoff

The script verifies the original snapshot matrix checksums, reads those matrices without
editing them, acquires supplemental ticker histories in a separate cache, and produces
new panels under `data/processed/membership/`. It aligns prices to the same reference
index calendar used in Phase 1 and does not fill missing sessions. Original Indian omitted
calendar dates remain an explicit limitation; test calendar sensitivity later.

- Nominal membership uses inclusive valid_from / exclusive valid_to.
- Tradable spell excludes only source-marked placeholder intervals.
- Member-day quote coverage requires adjusted open, adjusted close and positive volume.
- Formation eligibility requires as-of membership, tradable spell, at least 95% of
  252 historical closes, a current valid close and positive current volume.
  US formation additionally applies the conservative secondary membership/CIK screen.
  It does not consult future price observations or future membership changes.
- Engineering flag: annual quoted member-day coverage >=80%, minimum daily coverage
  >=65%, and at least 10 formation-eligible symbols per session. These low thresholds
  are sanity checks, NOT evidence that missing data is innocuous. The final study must
  evaluate selection effects, failed ticker identities, delistings and execution gaps.
- Never drop a stock merely because it ceases to have future data; in Phase 2, handle
  removed positions and missing exits explicitly with documented assumptions.

Output: `outputs/phase1_membership/<market>/` and combined summary.
Price data already downloaded by the user stays unchanged. Supplemental failures are
cached as explicit failed attempts rather than silently retried; `--retry-failed`
can retry after a network outage. No strategy or return measurement is performed here.
