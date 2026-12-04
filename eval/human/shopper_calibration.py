"""Is the simulated shopper a believable ruler? Three teammates pick the top 3 for the same question and the same
10 listings the models see; agreement between people is the ceiling, 0.30 is chance (11/25; supplementary).

  export   10 groups (question + 10 listings) from development products, at most one per leaf category, in the
           order of the evaluation set. Texts are exactly what the shopper models read: first 700 characters,
           brand removed, the candidate order of the first shuffle. Writes
             survey.csv   group, question, label, text          (what the raters read)
             answers.csv  rater, group, question, pick1..pick3  (each rater fills three labels per group, alone)
             key.json     which label is which listing; keep it away from the raters
  score    reads the filled answers.csv, asks every model the same groups (same order, same seed) and reports
             people vs people         mean overlap of two raters' top 3 / 3   (ceiling)
             model vs majority        overlap of the model's top 3 with the raters' majority top 3 / 3,
                                      for the top-3 choice and for the pointwise scores (top 3 by mean score)
Pre-registered reading (notes 11/25): a model at 80% or more of the people-vs-people agreement is a believable
ruler; near 0.30 the shopper results are exploratory only. A strong model (--strong-model, e.g. gemma3:27b) is
reported next to the small ones, never instead of them.
    python -m eval.human.shopper_calibration export --from eval/results/facts_curve_<time> --split dev
    python -m eval.human.shopper_calibration score --key eval/human/calibration_<date>/key.json \\
        --answers eval/human/calibration_<date>/answers.csv --strong-model gemma3:27b
"""
import asyncio
import csv
import itertools
import json
import random
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from eval.common import arg_parser, card_from_item, items_from_args  # noqa: E402
from eval.exp_shopper_pointwise import load_listings  # noqa: E402
from eval.exp_shopper_v2 import ALL_MODELS, frozen_for  # noqa: E402
from backend import config, shopper  # noqa: E402
from backend.facts import usable_facts  # noqa: E402
from backend.textutil import listing_text  # noqa: E402

RATERS = ["rater1", "rater2", "rater3"]


def build_groups(items, listings, fixed, n_groups, version):
    groups, leaves = [], set()
    for item in items:
        fields = listings.get(item["item_id"], {}).get(version)
        if not fields:
            continue
        card = card_from_item(item)
        frozen = frozen_for(item, card, fixed)
        if frozen is None or frozen["leaf_category"] in leaves or not frozen["questions"]["final"]:
            continue
        leaves.add(frozen["leaf_category"])
        q = frozen["questions"]["final"][0]["question"]
        brand = usable_facts(card).get("brand")
        pool = [("OURS", shopper._candidate_text(listing_text(fields), brand, shopper.VISIBLE_CHARS))] + \
               [(c["asin"], shopper._candidate_text(c["text"], c.get("brand"), shopper.VISIBLE_CHARS))
                for c in frozen["candidates"]]
        seed = shopper._h(f"{q}|0")                   # the first candidate order of shopper.evaluate_lean
        order = list(range(len(pool)))
        random.Random(seed).shuffle(order)
        groups.append({"group": len(groups) + 1, "item": item["item_id"], "leaf": frozen["leaf_category"],
                       "question": q, "seed": seed, "ids": [pool[i][0] for i in order],
                       "texts": [pool[i][1] for i in order]})
        if len(groups) == n_groups:
            break
    return groups


def cmd_export(args):
    listings = load_listings([f.strip() for f in args.folders.split(",") if f.strip()])
    fixed = json.loads(Path(args.setup).read_text(encoding="utf-8"))
    groups = build_groups(items_from_args(args), listings, fixed, args.groups, args.version)
    if not groups:
        sys.exit(f"No groups: the folders hold no '{args.version}' listings for these products.")
    out = Path(args.out or f"eval/human/calibration_{time.strftime('%Y-%m-%d')}")
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "survey.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["group", "question", "label", "text"])
        for g in groups:
            for i, t in enumerate(g["texts"]):
                w.writerow([g["group"], g["question"], shopper.LABELS[i], t])
    with open(out / "answers.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["rater", "group", "question", "pick1", "pick2", "pick3"])
        for r in RATERS:
            for g in groups:
                w.writerow([r, g["group"], g["question"], "", "", ""])
    (out / "key.json").write_text(json.dumps({"mode": config.MODE, "version": args.version, "groups": groups},
                                             indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"{len(groups)} groups -> {out / 'survey.csv'} (raters read this), {out / 'answers.csv'} (raters fill "
          f"three labels per group, alone). Key: {out / 'key.json'} (keep it away from the raters).")


def read_answers(path, groups):
    n = {g["group"]: len(g["texts"]) for g in groups}
    picks: dict = {}
    for row in csv.DictReader(open(path, encoding="utf-8-sig")):
        try:
            gid = int(row["group"])
        except (KeyError, ValueError):
            continue
        labels = [str(row.get(k) or "").strip().upper()[:1] for k in ("pick1", "pick2", "pick3")]
        labels = [x for x in dict.fromkeys(labels) if x in shopper.LABELS[: n.get(gid, 0)]]
        if labels:
            picks.setdefault(gid, {})[row["rater"].strip()] = labels
    return picks


def majority(rater_picks: dict) -> list[str]:
    """Labels by number of raters who picked them (ties: the label a rater ranked higher first), top 3."""
    count = Counter(x for p in rater_picks.values() for x in p)
    rank = {x: min(p.index(x) for p in rater_picks.values() if x in p) for x in count}
    return sorted(count, key=lambda x: (-count[x], rank[x], x))[:3]


def overlap(a, b) -> float:
    return len(set(a) & set(b)) / 3


async def model_top3(model, g, samples, temperature):
    out = await shopper.ask_lean(model, g["question"], g["texts"], g["seed"])
    scores = []
    for i, t in enumerate(g["texts"]):
        d = [await shopper.ask_score(model, g["question"], t, shopper._h(f"{g['question']}|{g['ids'][i]}|{s}"),
                                     temperature) for s in range(samples)]
        scores.append(sum(d) / len(d))
    by_score = sorted(range(len(scores)), key=lambda i: (-scores[i], i))[:3]
    return out["top3"], [shopper.LABELS[i] for i in by_score]


def cmd_score(args):
    key = json.loads(Path(args.key).read_text(encoding="utf-8"))
    groups = key["groups"]
    picks = read_answers(args.answers, groups)
    groups = [g for g in groups if len(picks.get(g["group"], {})) >= 2]
    if not groups:
        sys.exit("No group has answers from two or more raters yet.")
    mean = lambda xs: round(sum(xs) / len(xs), 4) if xs else None
    pairs = [overlap(a, b) for g in groups for a, b in itertools.combinations(picks[g["group"]].values(), 2)]
    human = mean(pairs)
    maj = {g["group"]: majority(picks[g["group"]]) for g in groups}
    models = [m.strip() for m in args.models.split(",") if m.strip()] + ([args.strong_model] if args.strong_model else [])
    summary = {"groups": len(groups), "raters_per_group": mean([len(picks[g["group"]]) for g in groups]),
               "chance": 0.3, "people_vs_people": human, "mode": config.MODE,
               "our_listing_in_majority_top3": mean([float(shopper.LABELS[g["ids"].index("OURS")] in maj[g["group"]])
                                                    for g in groups]),
               "reading_rule": "a model at 80% or more of people_vs_people is a believable ruler; near 0.30 the "
                               "shopper results are exploratory only", "models": {}}
    rows = []
    for m in models:
        choice, point = [], []
        for g in groups:
            try:
                top3, by_score = asyncio.run(model_top3(m, g, args.samples, args.temperature))
            except Exception as e:                   # noqa: BLE001
                print(f"  {m} group {g['group']} failed: {type(e).__name__}: {str(e)[:150]}", flush=True)
                continue
            choice.append(overlap(top3, maj[g["group"]]))
            point.append(overlap(by_score, maj[g["group"]]))
            rows.append({"model": m, "group": g["group"], "majority": maj[g["group"]], "top3": top3,
                         "pointwise_top3": by_score})
        summary["models"][m] = {"groups": len(choice), "top3_choice_vs_majority": mean(choice),
                                "pointwise_vs_majority": mean(point),
                                "share_of_people_agreement": round(mean(choice) / human, 3) if choice and human else None,
                                "strong_model": m == args.strong_model}
    out = Path(args.answers).parent
    (out / "calibration_results.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    (out / "calibration_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False))


def main():
    ap = arg_parser(__doc__)
    ap.add_argument("step", choices=["export", "score"])
    ap.add_argument("--from", dest="folders", help="export: results folder(s) with saved listings")
    ap.add_argument("--version", default="L1", help="export: which saved listing is ours (L1, or base of exp_shopper_v2)")
    ap.add_argument("--setup", default="data/eval/shopper_setup.json")
    ap.add_argument("--groups", type=int, default=10)
    ap.add_argument("--out")
    ap.add_argument("--key")
    ap.add_argument("--answers")
    ap.add_argument("--models", default=",".join(ALL_MODELS))
    ap.add_argument("--strong-model", default=None)
    ap.add_argument("--samples", type=int, default=3)
    ap.add_argument("--temperature", type=float, default=0.7)
    ap.set_defaults(split="dev")
    args = ap.parse_args()
    if args.step == "export":
        if not args.folders:
            ap.error("export needs --from <results folder>")
        cmd_export(args)
    else:
        if not (args.key and args.answers):
            ap.error("score needs --key and --answers")
        cmd_score(args)


if __name__ == "__main__":
    main()
