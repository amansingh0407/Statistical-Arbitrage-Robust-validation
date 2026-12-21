"""Manual import of the original published source document if an endpoint is blocked."""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
from statarb.universe import parse_snapshot
from statarb.utils import atomic_text, digest, now_utc, read_yaml, write_csv, write_json


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--market", choices=["india", "usa"], required=True)
    p.add_argument("--file", type=Path, required=True)
    p.add_argument("--source-url", default=None)
    args = p.parse_args()
    m = args.market
    folder = ROOT / "data" / "universes"
    csv = folder / f"{m}.snapshot.csv"
    meta = folder / f"{m}.snapshot.json"
    if csv.exists() or meta.exists():
        p.error("Snapshot already exists. Preserve it; never replace it silently.")
    cfg = read_yaml(ROOT / "configs" / f"{m}.yaml")
    content = args.file.read_text(encoding="utf-8-sig")
    df = parse_snapshot(content, m)
    if not cfg["snapshot_min_count"] <= len(df) <= cfg["snapshot_max_count"]:
        p.error(f"Unexpected constituent count: {len(df)}")
    src = folder / f"{m}.source.{'csv' if m == 'india' else 'html'}"
    atomic_text(src, content)
    write_csv(df, csv)
    write_json(meta, {"mode": "snapshot", "survivorship_bias": True, "source": args.source_url or "user-provided source document",
        "retrieved_at_utc": now_utc(), "date_note": "Import time, not necessarily publication time",
        "count": len(df), "sha256": digest(csv), "source_sha256": digest(src)})
    print(f"Imported {len(df)} symbols into {csv}")


if __name__ == "__main__":
    main()
