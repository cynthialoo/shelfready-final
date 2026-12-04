"""Analyzes the pairwise survey.

Input: one CSV per rater (same columns as survey.csv, answers "left"/"right"), plus key.csv.
Output per question: Bradley-Terry strengths of ours / baseline / real, win rate of ours with a Wilson interval,
inter-rater agreement (Krippendorff's alpha, nominal), and Spearman correlation between the BT ranking of
items and an automatic metric (optional --auto CSV with columns item,version,score).
Distinctiveness target: >= 60% of judgements prefer ours over the baseline on Q3.
    python -m eval.human.analyze_pairwise --key key.csv --answers rater1.csv rater2.csv ...
"""
import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from eval.stats import bradley_terry, krippendorff_alpha_nominal, spearman, wilson  # noqa: E402

QUESTIONS = ["Q1_trust", "Q2_click", "Q3_distinctive"]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--key", required=True)
    ap.add_argument("--answers", nargs="+", required=True)
    ap.add_argument("--auto", default=None, help="CSV item,version,score for the Spearman check")
    args = ap.parse_args()
    key = {r["pair_id"]: r for r in csv.DictReader(open(args.key))}
    raters = [list(csv.DictReader(open(p))) for p in args.answers]
    summary = {"raters": len(raters), "pairs": len(key)}
    for q in QUESTIONS:
        pairs, by_pair = [], defaultdict(list)
        wins = defaultdict(lambda: [0, 0])
        for rows in raters:
            for r in rows:
                ans = (r.get(q) or "").strip().lower()
                k = key.get(r["pair_id"])
                if ans not in ("left", "right") or not k:
                    by_pair[r["pair_id"]].append(None)
                    continue
                win = k["left_version"] if ans == "left" else k["right_version"]
                lose = k["right_version"] if ans == "left" else k["left_version"]
                pairs.append((win, lose))
                by_pair[r["pair_id"]].append(ans)
                for v in (win, lose):
                    other = lose if v == win else win
                    wins[(v, other)][0] += v == win
                    wins[(v, other)][1] += 1
        bt = bradley_terry(pairs) if pairs else {}
        res = {"judgements": len(pairs), "bradley_terry": bt,
               "ranking": sorted(bt, key=lambda v: -bt[v]),
               "agreement_krippendorff_alpha": krippendorff_alpha_nominal(by_pair)}
        for other in ("baseline", "real"):
            k, n = wins[("ours", other)]
            res[f"ours_beats_{other}"] = {"rate": k / n if n else None, "ci": wilson(k, n), "n": n}
        summary[q] = res
    if args.auto:
        auto = {(r["item"], r["version"]): float(r["score"]) for r in csv.DictReader(open(args.auto))}
        human = defaultdict(lambda: [0, 0])
        for rows in raters:
            for r in rows:
                k = key.get(r["pair_id"])
                ans = (r.get("Q1_trust") or "").lower()
                if not k or ans not in ("left", "right"):
                    continue
                for side in ("left", "right"):
                    human[(k["item"], k[f"{side}_version"])][0] += ans == side
                    human[(k["item"], k[f"{side}_version"])][1] += 1
        common = [x for x in human if x in auto]
        summary["spearman_human_vs_auto"] = spearman([human[x][0] / human[x][1] for x in common],
                                                     [auto[x] for x in common])
    summary["distinctiveness_target_met"] = (summary["Q3_distinctive"]["ours_beats_baseline"]["rate"] or 0) >= 0.6
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
