"""Source-verified retrospective repair for an isolated Yahoo data outage.

Never edits original price files; does not use next-day data to compute the repaired price.
"""
from __future__ import annotations

import json
import shutil
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

from .historical_membership import availability
from .pipeline import write_panel
from .utils import digest, now_utc, read_yaml, write_csv, write_json

PREV, DAY, NEXT = map(pd.Timestamp, ("2025-03-17", "2025-03-18", "2025-03-19"))
DATES = (PREV, DAY, NEXT)
FIELDS = ("adj_close", "adj_open", "provider_close", "volume")
PRICE_NAMES = ("OpnPric", "HghPric", "LwPric", "ClsPric")
TOL = 0.0002  # 2 basis points relative bridge-factor tolerance


def close_enough(a, b, tolerance=TOL):
    return bool(np.isfinite(a) and np.isfinite(b) and a > 0 and b > 0 and abs(a / b - 1) <= tolerance)


def source_data(folder: Path):
    meta = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    for name, info in meta["files"].items():
        if digest(folder / name) != info["sha256"]:
            raise ValueError(f"Repair source checksum mismatch: {name}")
    books = {}
    for day in DATES:
        path = folder / f"nse_bhavcopy_{day:%Y%m%d}.zip"
        with zipfile.ZipFile(path) as z:
            csvs = [n for n in z.namelist() if n.endswith(".csv")]
            if len(csvs) != 1:
                raise ValueError(f"Unexpected archive: {path.name}")
            with z.open(csvs[0]) as f:
                df = pd.read_csv(f, dtype={"ISIN": str, "TckrSymb": str, "SctySrs": str})
        if not (pd.to_datetime(df.TradDt).dt.normalize() == day).all():
            raise ValueError(f"Wrong official report date: {path.name}")
        df = df[df.SctySrs.eq("EQ")].copy()
        # Do not collapse duplicates or substitute non-EQ series.
        books[day] = df
    mapping = pd.read_csv(folder / "india_symbol_map.csv", dtype=str, keep_default_na=False)
    mapping["first"] = pd.to_datetime(mapping.first_traded, errors="coerce")
    mapping["last"] = pd.to_datetime(mapping.last_traded, errors="coerce")
    index = pd.read_csv(folder / "nse_index_20250318.csv")
    idx = index[index["Index Name"].eq("Nifty 50")]
    if len(idx) != 1 or pd.to_datetime(idx.iloc[0]["Index Date"], dayfirst=True) != DAY:
        raise ValueError("Wrong Nifty index record")
    return books, mapping, idx.iloc[0], meta


def match_official(symbol: str, books: dict, mapping: pd.DataFrame):
    """Resolve a unique dated exchange ticker and ISIN on all three dates."""
    name = symbol.removesuffix(".NS")
    out, mapped = {}, []
    for day in DATES:
        candidates = mapping[(mapping.current_or_last_symbol == name) &
                             (mapping["first"].isna() | (mapping["first"] <= day)) &
                             (mapping["last"].isna() | (mapping["last"] >= day)) &
                             (mapping["isin"].str.len() > 0)]
        df = books[day]
        if not candidates.empty:
            accepted = set(zip(candidates.symbol, candidates["isin"]))
            match = df[[tuple(row) in accepted for row in zip(df.TckrSymb, df.ISIN)]]
            method = "dated_symbol_and_isin"
        else:
            # NIFTYBEES ETF and other unlisted aliases: exact name plus ISIN continuity.
            match = df[df.TckrSymb.eq(name)]
            method = "exact_ticker_and_isin_continuity"
        if len(match) != 1:
            raise ValueError(f"{day.date()}: ambiguous or absent official EQ row ({len(match)})")
        rec = match.iloc[0]
        values = [float(rec[c]) for c in PRICE_NAMES]
        if not np.isfinite(values).all() or min(values) <= 0:
            raise ValueError("Invalid official OHLC")
        op, hi, lo, cl = values
        if hi < max(op, lo, cl) or lo > min(op, hi, cl):
            raise ValueError("Invalid official OHLC order")
        if not np.isfinite(float(rec.TtlTradgVol)) or rec.TtlTradgVol <= 0:
            raise ValueError("No positive official volume")
        out[day] = rec
        mapped.append(method)
    if len({r.ISIN for r in out.values()}) != 1:
        raise ValueError("ISIN changes across the three-day correction window")
    return out, "/".join(sorted(set(mapped)))


def repaired_quote(before: pd.Series, after: pd.Series, records: dict) -> dict:
    """Use PREV factors for calculation and NEXT only as a stability check."""
    prior, today, following = (records[d] for d in DATES)
    # Price provider splits and adjusted-dividend scales are separate.
    provider_factor = float(before["provider_close"]) / float(prior.ClsPric)
    adj_factor = float(before["adj_close"]) / float(prior.ClsPric)
    after_provider = float(after["provider_close"]) / float(following.ClsPric)
    after_adj = float(after["adj_close"]) / float(following.ClsPric)
    before_open = float(before["adj_open"]) / float(prior.OpnPric)
    after_open = float(after["adj_open"]) / float(following.OpnPric)
    if not all([close_enough(provider_factor, after_provider),
                close_enough(adj_factor, after_adj),
                close_enough(adj_factor, before_open), close_enough(adj_factor, after_open)]):
        raise ValueError("Adjacent official-price scaling unstable; no inferred repair")
    if not (float(before["volume"]) > 0 and float(after["volume"]) > 0):
        raise ValueError("Adjacent provider quote is not demonstrably traded")
    return {"adj_open": float(today.OpnPric) * adj_factor,
            "adj_high": float(today.HghPric) * adj_factor,
            "adj_low": float(today.LwPric) * adj_factor,
            "adj_close": float(today.ClsPric) * adj_factor,
            "provider_close": float(today.ClsPric) * provider_factor,
            # Scale shares inversely to preserve close-times-volume notional proxy.
            "volume": float(today.TtlTradgVol) / provider_factor,
            "provider_factor": provider_factor, "adjusted_factor": adj_factor,
            "official_close": float(today.ClsPric), "official_volume": float(today.TtlTradgVol)}


def read_verified(root: Path, source: Path, hashes: dict):
    frames = {}
    for name, expected in hashes.items():
        if digest(source / name) != expected:
            raise ValueError(f"Original panel checksum mismatch: {name}")
    for field in FIELDS:
        df = pd.read_csv(source / f"{field}.csv.gz", index_col=0, parse_dates=True)
        if not all(d in df.index for d in DATES):
            raise ValueError(f"Missing correction window in {field}")
        if not df.index.is_monotonic_increasing or df.index.has_duplicates or df.columns.has_duplicates:
            raise ValueError(f"Invalid axes: {field}")
        if frames and (not df.index.equals(frames["adj_close"].index) or not df.columns.equals(frames["adj_close"].columns)):
            raise ValueError("Panel axes differ")
        frames[field] = df
    return frames


def repair_equities(frames: dict, books, mapping):
    """Correct one date across available symbol columns. Clear uncertain quotes only on that date."""
    rows = []
    for s in frames["adj_close"].columns:
        before = pd.Series({f: frames[f].at[PREV, s] for f in FIELDS})
        after = pd.Series({f: frames[f].at[NEXT, s] for f in FIELDS})
        old = {f"original_{f}": frames[f].at[DAY, s] for f in FIELDS}
        row = {"symbol": s, **old}
        try:
            records, method = match_official(s, books, mapping)
            fixed = repaired_quote(before, after, records)
            for field in FIELDS:
                frames[field].at[DAY, s] = fixed[field]
            row.update(status="RECONSTRUCTED_FROM_NSE", exchange_symbol=records[DAY].TckrSymb,
                       isin=records[DAY].ISIN, match_method=method, **fixed)
        except (ValueError, KeyError, TypeError, ZeroDivisionError) as exc:
            for field in FIELDS:
                frames[field].at[DAY, s] = np.nan
            row.update(status="UNAVAILABLE_ON_REPAIR_DATE", reason=str(exc))
        rows.append(row)
    return pd.DataFrame(rows)


def repair_references(source: Path, books, mapping, official_index):
    ref = pd.read_csv(source / "references.csv.gz", header=[0, 1], index_col=0, parse_dates=True)
    if not all(d in ref.index for d in DATES):
        raise ValueError("Reference panel lacks correction dates")
    rows = []
    for s in ["^NSEI", "NIFTYBEES.NS"]:
        if s not in ref.columns.get_level_values(0):
            raise ValueError(f"Missing reference {s}")
        if s == "^NSEI":
            fixed = {"adj_open": float(official_index["Open Index Value"]),
                    "adj_high": float(official_index["High Index Value"]),
                    "adj_low": float(official_index["Low Index Value"]),
                    "adj_close": float(official_index["Closing Index Value"]),
                    "provider_close": float(official_index["Closing Index Value"]),
                    "volume": float(official_index["Volume"])}
            method = "official_index_values"
        else:
            records, method = match_official(s, books, mapping)
            fixed = repaired_quote(ref.loc[PREV, s], ref.loc[NEXT, s], records)
        for f in ("adj_open", "adj_high", "adj_low", "adj_close", "provider_close", "volume"):
            if (s, f) in ref.columns:
                ref.loc[DAY, (s, f)] = fixed[f]
        rows.append({"symbol": s, "status": "RECONSTRUCTED_FROM_NSE", "match_method": method, **fixed})
    return ref, pd.DataFrame(rows)


def read_mask(path: Path, columns) -> pd.DataFrame:
    frame = pd.read_csv(path, index_col=0, parse_dates=True)
    if not frame.isin([0, 1]).all().all() or not frame.columns.equals(columns):
        raise ValueError(f"Invalid membership mask: {path.name}")
    return frame.astype(bool)


def membership_qa(frames, source, dest, report, cfg):
    symbols = frames["adj_close"].columns
    nominal = read_mask(source / "membership_mask.csv.gz", symbols)
    tradable = read_mask(source / "tradable_spell_mask.csv.gz", symbols)
    screen = read_mask(source / "membership_identity_screen_mask.csv.gz", symbols)
    if not (nominal.index.equals(tradable.index) and nominal.index.equals(screen.index) and DAY in nominal.index):
        raise ValueError("Membership mask date mismatch")
    quoted, eligible = availability(frames, nominal, tradable, cfg["research"]["train_days"], cfg["data"]["min_training_coverage"])
    eligible = eligible & screen
    for name, df in [("quoted_member_mask", quoted), ("formation_eligible_mask", eligible)]:
        write_panel(df.astype("uint8"), dest / f"{name}.csv.gz")
    for name in ("membership_mask", "tradable_spell_mask", "membership_identity_screen_mask"):
        shutil.copyfile(source / f"{name}.csv.gz", dest / f"{name}.csv.gz")
    daily = pd.DataFrame({"date": nominal.index, "members": nominal.sum(axis=1).values,
        "tradable_spells": tradable.sum(axis=1).values, "quoted_members": quoted.sum(axis=1).values,
        "formation_eligible": eligible.sum(axis=1).values, "screened_members": screen.sum(axis=1).values})
    daily["quoted_fraction"] = daily.quoted_members / daily.tradable_spells
    write_csv(daily, report / "repaired_daily_membership_coverage.csv")
    yearly, issues = [], []
    for year, group in daily.groupby(daily.date.dt.year):
        row = {"year": int(year), "sessions": len(group), "min_members": int(group.members.min()),
               "max_members": int(group.members.max()),
               "member_day_quote_coverage": float(group.quoted_members.sum() / group.tradable_spells.sum()),
               "min_daily_quote_coverage": float(group.quoted_fraction.min()),
               "secondary_identity_screen_fraction": float(group.screened_members.sum() / group.tradable_spells.sum()),
               "min_formation_eligible": int(group.formation_eligible.min()),
               "year_end_formation_eligible": int(group.formation_eligible.iloc[-1])}
        if row["member_day_quote_coverage"] < .80 or row["min_daily_quote_coverage"] < .65 or row["min_formation_eligible"] < 10:
            issues.append(f"{year}: historical coverage below original engineering floor")
        yearly.append(row)
    write_csv(pd.DataFrame(yearly), report / "repaired_yearly_membership_coverage.csv")
    target = daily[daily.date.eq(DAY)].iloc[0].to_dict()
    target["date"] = DAY.date().isoformat()
    return issues, yearly, target, nominal.loc[DAY]


def run_repair(root: Path):
    """Preserve prior audits and panels; write corrected research-stage copies."""
    folder = root / "research" / "nse_calendar_repair_sources"
    books, mapping, index, provenance = source_data(folder)
    cfg = read_yaml(root / "configs" / "experiment.yaml")
    report = root / "outputs" / "phase1_calendar_repair"
    report.mkdir(parents=True, exist_ok=True)
    membership = json.loads((root / "outputs" / "phase1_membership" / "india" / "summary.json").read_text(encoding="utf-8"))
    usa = json.loads((root / "outputs" / "phase1_membership" / "usa" / "summary.json").read_text(encoding="utf-8"))
    snapshot = json.loads((root / "outputs" / "phase1" / "india" / "summary.json").read_text(encoding="utf-8"))
    if membership["status"] not in ("MEMBERSHIP_PRICE_AUDIT_REVIEW_REQUIRED", "MEMBERSHIP_PRICE_AUDIT_COMPLETE_WITH_CAVEATS"):
        raise ValueError("Missing historical-membership audit")
    source_paths = {
        "membership": root / membership["processed_dir"],
        "snapshot": root / "data" / "processed" / "india" / f"{snapshot['start']}_{snapshot['end_exclusive']}",
    }
    hashes = {"membership": membership["panel_hashes"], "snapshot": snapshot["panel_hashes"]}
    repaired = {}
    for mode, src in source_paths.items():
        print(f"[india/{mode}] verifying original panel hashes and matching NSE daily files", flush=True)
        frames = read_verified(root, src, hashes[mode])
        recs = repair_equities(frames, books, mapping)
        out = root / "data" / "processed" / "calendar_repaired" / "india" / mode / src.name
        for field, df in frames.items():
            write_panel(df, out / f"{field}.csv.gz")
        refs, ref_recs = repair_references(src, books, mapping, index)
        write_panel(refs, out / "references.csv.gz")
        write_csv(recs, report / f"{mode}_equity_repairs.csv")
        write_csv(ref_recs, report / f"{mode}_reference_repairs.csv")
        info = {"processed_dir": str(out.relative_to(root)), "symbols": len(recs),
                "reconstructed": int(recs.status.eq("RECONSTRUCTED_FROM_NSE").sum()),
                "unavailable": int(recs.status.eq("UNAVAILABLE_ON_REPAIR_DATE").sum())}
        if mode == "membership":
            issues, yearly, target, active = membership_qa(frames, src, out, report, cfg)
            chosen = recs[recs.symbol.isin(active.index[active])]
            write_csv(chosen, report / "active_membership_repairs.csv")
            info.update(issues=issues, yearly_coverage=yearly, repaired_day_coverage=target)
            info["status"] = "MEMBERSHIP_PRICE_AUDIT_REVIEW_REQUIRED" if issues else "MEMBERSHIP_PRICE_AUDIT_COMPLETE_WITH_CAVEATS"
        info["panel_hashes"] = {p.name:digest(p) for p in sorted(out.glob("*.csv.gz"))}
        repaired[mode] = info
        print(f"[india/{mode}] reconstructed {info['reconstructed']}/{info['symbols']} symbols; {info['unavailable']} left unavailable", flush=True)
    result = {"date": DAY.date().isoformat(), "completed_at_utc": now_utc(),
        "status": repaired["membership"]["status"], "india": repaired,
        "usa": {"status": usa["status"], "processed_dir": usa["processed_dir"],
                "min_annual_member_day_quote_coverage": usa["min_annual_member_day_quote_coverage"]},
        "source_manifest_sha256": digest(folder / "manifest.json"), "tolerance_relative": TOL,
        "warning": "Source-verified retrospective correction; unverified rows remain missing. Original data untouched. Residual delisted-price and membership/borrow limitations remain."}
    write_json(report / "summary.json", result)
    print(f"India repaired day: {repaired['membership']['repaired_day_coverage']}", flush=True)
    print(f"Results: {report / 'summary.json'}")
    return result
