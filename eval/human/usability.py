"""Usability study analysis (5-8 volunteers): time for two platforms' listings, manual vs ShelfReady, and SUS.

Input CSV columns: participant, order (manual_first|tool_first), manual_minutes, tool_minutes,
manual_fix_minutes, tool_fix_minutes, manual_quality_ok, tool_quality_ok, sus1..sus10
  - *_fix_minutes: time spent correcting problems found afterwards (counted in the total)
  - *_quality_ok: 1 if the result met the same checklist (both platforms' required fields, no fact errors)
Target: total time reduced by >= 70% at equal quality.
    python -m eval.human.usability --csv usability.csv
"""
import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from eval.stats import bootstrap_ci, sign_test, sus_score  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--csv", required=True)
    args = ap.parse_args()
    rows = list(csv.DictReader(open(args.csv)))
    manual = [float(r["manual_minutes"]) + float(r.get("manual_fix_minutes") or 0) for r in rows]
    tool = [float(r["tool_minutes"]) + float(r.get("tool_fix_minutes") or 0) for r in rows]
    both_ok = [r for r, m, t in zip(rows, manual, tool) if r.get("manual_quality_ok") == "1" and r.get("tool_quality_ok") == "1"]
    reduction = [(m - t) / m for m, t in zip(manual, tool) if m > 0]
    sus = [sus_score([int(r[f"sus{i}"]) for i in range(1, 11)]) for r in rows if r.get("sus1")]
    summary = {
        "participants": len(rows),
        "orders": {o: sum(r["order"] == o for r in rows) for o in ("manual_first", "tool_first")},
        "manual_minutes": bootstrap_ci(manual), "tool_minutes": bootstrap_ci(tool),
        "time_reduction": bootstrap_ci(reduction), "target_reduction": 0.70,
        "pairs_with_equal_quality": len(both_ok), "sign_test": sign_test(tool, manual),
        "sus": bootstrap_ci(sus) if sus else None,
        "note": "Small sample: report the interval, not only the mean.",
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
