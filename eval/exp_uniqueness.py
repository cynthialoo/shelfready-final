"""Anti-homogenization (5.2) and the trade-off with the AI shopper (5.3).

Variants on the same products (paired):
  generic      the generated listing (facts + RAG, no optimization)
  shopper      5.1 only
  uniqueness   5.2 only
  both         5.1 then 5.2
Metrics per variant: mean similarity to the same ~20 competitors (main metric; relative drop vs generic),
max similarity, fact consistency (no must-fix fact problems), basic-fact retention, AI-shopper top-3 rate
(development split). Pairs for the human "more distinctive?" rating are written to distinctiveness_pairs.csv.
    python -m eval.exp_uniqueness --split test
"""
import csv
import random

from eval.common import arg_parser, card_from_item, items_from_args, run_async, save, start_run
from eval.stats import bootstrap_ci, paired_bootstrap
from backend import optimize, shopper, uniqueness
from backend.generate import generate_listing
from backend.platforms import load_profiles
from backend.review import MUST_FIX_FACT_RULES, review_listing
from backend.textutil import listing_text


async def one(card, profile, with_shopper=True):
    fields = await generate_listing(card, profile, seed=1)
    report = await review_listing(fields, profile, card)
    comp = uniqueness.find_competitors(card)
    frozen = {"shopper": shopper.setup(card) if with_shopper else None, "uniqueness": comp}
    variants = {"generic": (fields, report)}
    for mode in (("shopper", "uniqueness", "both") if with_shopper else ("uniqueness",)):
        r = await optimize.optimize(card, profile, fields, report, mode, "dev", frozen)
        variants[mode] = (r["fields"], r["report"])
    out = {}
    for name, (f, rep) in variants.items():
        sim = await uniqueness.similarity(listing_text(f), comp["competitors"])
        ev = await shopper.evaluate(f, card, frozen["shopper"], "dev") if with_shopper else {"top3_rate": None}
        out[name] = {"mean_sim": sim["mean"], "max_sim": sim["max"], "top3": ev["top3_rate"],
                     "fact_ok": not any(i["rule"] in MUST_FIX_FACT_RULES for i in rep["issues"]),
                     "retention": uniqueness.retained(fields, f, card)["retention"], "fields": f}
    out["synthetic"] = comp["synthetic"]
    out["backend"] = sim["backend"]
    return out


def main():
    ap = arg_parser(__doc__)
    ap.add_argument("--platform", default="amazon")
    ap.add_argument("--no-shopper", action="store_true",
                    help="only generic vs uniqueness rewrite (no AI-shopper setup or top-3 evaluation)")
    args = ap.parse_args()
    variants = ("generic", "uniqueness") if args.no_shopper else ("generic", "shopper", "uniqueness", "both")
    items = items_from_args(args)
    profile = load_profiles()[args.platform]
    out = start_run("uniqueness", vars(args))
    rows = []
    for i in items:
        try:
            rows.append({"item": i["item_id"], **run_async(one(card_from_item(i), profile, not args.no_shopper))})
        except Exception as e:                      # one bad model answer must not lose the whole run
            print(f"[uniqueness] {i['item_id']} failed: {e!r}")
    ids = [r["item"] for r in rows]
    summary = {"products": len(rows), "similarity_backend": rows[0]["backend"] if rows else None,
               "target": "mean similarity -20%, >=60% judged more distinctive, fact consistency >=95%"}
    for v in variants:
        drop = [(r["generic"]["mean_sim"] - r[v]["mean_sim"]) / r["generic"]["mean_sim"]
                for r in rows if r["generic"]["mean_sim"]]
        summary[v] = {"mean_similarity": bootstrap_ci([r[v]["mean_sim"] for r in rows], ids),
                      "relative_drop_vs_generic": bootstrap_ci(drop),
                      "fact_consistency": sum(r[v]["fact_ok"] for r in rows) / len(rows) if rows else None,
                      "retention": sum(r[v]["retention"] for r in rows) / len(rows) if rows else None,
                      "top3_dev": bootstrap_ci([r[v]["top3"] for r in rows], ids) if not args.no_shopper else None}
    if not args.no_shopper:
        summary["tradeoff_top3_both_minus_shopper"] = paired_bootstrap([r["shopper"]["top3"] for r in rows],
                                                                   [r["both"]["top3"] for r in rows], ids)
    save(out, [{k: v for k, v in r.items()} for r in rows], summary)
    rng = random.Random(3)
    with open(out / "distinctiveness_pairs.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["pair_id", "item", "left", "right", "left_version", "right_version"])
        for n, r in enumerate(rows):
            a, b = ("generic", "uniqueness") if rng.random() < 0.5 else ("uniqueness", "generic")
            w.writerow([n, r["item"], listing_text(r[a]["fields"]), listing_text(r[b]["fields"]), a, b])


if __name__ == "__main__":
    main()
