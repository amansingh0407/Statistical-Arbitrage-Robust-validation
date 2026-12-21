"""Repair March 18, 2025 in separately stored Indian datasets."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
from statarb.nse_calendar_repair import run_repair

if __name__ == "__main__":
    result = run_repair(ROOT)
    sys.exit(int(result["status"] != "MEMBERSHIP_PRICE_AUDIT_COMPLETE_WITH_CAVEATS"))
