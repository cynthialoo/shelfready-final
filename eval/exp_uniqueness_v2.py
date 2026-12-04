"""Anti-homogenization, improvement round (11/21). Development products only (22 Home & Kitchen products, Amazon).

Why: the 5.2 target (mean whole-listing similarity -20%) did not move (-0.1%): within one leaf every listing is
about the same kind of product, so the whole-text embedding stays close whatever the bullets say. Added measures
(the original one is still reported, unchanged):
  centered_sim        similarity after removing the competitors' average embedding (what is left once the shared
                      topic is taken out); lower = more distinct
  jaccard3_mean/max   word 3-gram overlap with each competitor (lexical homogenization; JaccDiv-style)
  shared_3gram_share  share of our 3-grams that some competitor also uses
  generic_share       share of our bullets that fall in a claim cluster used by >= 50% of competitors
  rare_visible_share  confirmed facts that <= 30% of competitors state and that sit in the first 700 characters
Variants of the same generated listing: base; u0 = current 5.2 rewrite (generic bullets -> differentiators);
u1 = contrastive rewrite (writer is shown the claims and stock phrases everyone uses and the rare confirmed facts).
Each rewrite is checked and repaired like generation; new must-fix fact problems and basic-fact retention are counted.
Pre-registered decision: adopt u1 if centered_sim and generic_share both drop (95% CI below 0), retention >= 95%,
and 0 new must-fix problems.
    python -m eval.exp_uniqueness_v2 --setup data/eval/shopper_setup.json --split dev
Retest with more facts (11/25, supplementary, descriptive only; not part of eval/freeze_run.sh):
  --features 5              the fact card also holds the first 5 original bullets (level L3 of exp_facts_curve)
  --competitors-from-base   competitors are always retrieved with the current card (no bullets), so both runs
                            compare against the same 20 listings
  --variants base,u0        which variants to run
  --reseed                  the base listing is also generated with seed 2: the noise of generation itself
    python -m eval.exp_uniqueness_v2 --split dev --competitors-from-base --variants base,u0
    python -m eval.exp_uniqueness_v2 --split dev --competitors-from-base --variants base,u0 --features 5
The defaults reproduce the 11/21 run.
"""
import json
from pathlib import Path

from eval.common import arg_parser, card_at_level, card_from_item, items_from_args, run_async, save, start_run
from eval.stats import bootstrap_ci, paired_bootstrap
from backend import optimize, uniqueness
from backend.generate import generate_listing
from backend.platforms import load_profiles
from backend.review import review_listing

METRICS = ["mean_sim", "centered_sim", "jaccard3_mean", "jaccard3_max", "shared_3gram_share", "generic_share",
           "rare_visible_share"]
VARIANTS = ("base", "u0", "u1")


async def one(card, profile, leaf, variants=VARIANTS, search_card=None, reseed=False):
    search_card = search_card or card              # the card whose facts retrieve the competitors
    base = await generate_listing(card, profile, seed=1)
    report = await review_listing(base, profile, card)
    comp = uniqueness.find_competitors(search_card)
    if leaf and comp["leaf_category"] != leaf:      # use the frozen leaf of the shopper setup when they differ
        from backend import reference
        from backend.facts import feature_texts, usable_facts
        f = usable_facts(search_card)
        q = " ".join([f.get("product_name", ""), f.get("category", ""), *feature_texts(search_card)])
        comp["competitors"] = reference.find_similar(q, 20, exclude_title=f.get("product_name", ""), leaf_category=leaf)
        comp["leaf_category"] = leaf
    comps = comp["competitors"]
    list_field = next((f.key for f in profile.fields if f.is_list), None)
    out = {"leaf": comp["leaf_category"], "competitors": len(comps), "variants": {}}
    analysis = await uniqueness.analyze(base, card, profile, comp)
    for name in variants:
        try:
            if name == "base":
                fields, rep, new_bad = base, report, 0
            else:
                fields = (await uniqueness.rewrite(card, profile, base, analysis) if name == "u0"
                          else await uniqueness.rewrite_contrastive(card, profile, base, comps))
                fields, rep, extra = await optimize._check_and_repair(card, profile, report, fields, True)
                new_bad = extra["new_unsupported"]
        except Exception as e:                       # noqa: BLE001
            fields, rep, new_bad = base, report, 0
            out.setdefault("errors", []).append(f"{name}: {type(e).__name__}: {str(e)[:150]}")
        d = await uniqueness.distinctiveness(fields, card, comps, list(fields.get(list_field) or []))
        out["variants"][name] = {**d, "new_unsupported": new_bad, "must_fix": rep["must_fix"],
                                 "retention": uniqueness.retained(base, fields, card)["retention"],
                                 "changed": fields != base, "fields": fields}
    if reseed:      # the same card written again with another seed: how much the measures move by generation alone
        again = await generate_listing(card, profile, seed=2)
        d = await uniqueness.distinctiveness(again, card, comps, list(again.get(list_field) or []))
        out["base_seed2"] = {m: d[m] for m in METRICS}
    return out


def main():
    ap = arg_parser(__doc__)
    ap.add_argument("--platform", default="amazon")
    ap.add_argument("--setup", default="data/eval/shopper_setup.json")
    ap.add_argument("--features", choices=["none", "5"], default="none",
                    help="5: add the first 5 original bullets to the fact card (default none = current card)")
    ap.add_argument("--competitors-from-base", action="store_true",
                    help="retrieve competitors with the current card (no bullets) whatever --features is")
    ap.add_argument("--variants", default=",".join(VARIANTS))
    ap.add_argument("--reseed", action="store_true",
                    help="also generate the base listing with seed 2 and report how far the measures move (noise)")
    args = ap.parse_args()
    variants = [v for v in args.variants.split(",") if v in VARIANTS]
    if "base" not in variants:
        variants.insert(0, "base")
    fixed = json.loads(Path(args.setup).read_text(encoding="utf-8"))
    items = [i for i in items_from_args(args) if i["item_id"] in fixed["leaf_by_item"]]
    profile = load_profiles()[args.platform]
    out = start_run("uniqueness2", vars(args))
    rows = []
    for k, item in enumerate(items, 1):
        print(f"  {k}/{len(items)} {item['item_id']}", flush=True)
        try:
            card = card_at_level(item, "L3" if args.features == "5" else "L1")
            search_card = card_from_item(item) if args.competitors_from_base else None
            r = run_async(one(card, profile, fixed["leaf_by_item"][item["item_id"]], variants, search_card,
                              args.reseed))
        except Exception as e:                       # noqa: BLE001
            print(f"  {item['item_id']} failed: {e!r}"[:200], flush=True)
            continue
        rows.append({"item": item["item_id"], **r})
        save(out, rows, {"partial": True, "products_done": len(rows)})
    ids = [r["item"] for r in rows]
    summary = {"products": len(rows), "backend": rows[0]["variants"]["base"]["backend"] if rows else None,
               "decision_rule": "adopt u1 if centered_sim and generic_share drop (CI below 0), retention >= 95%, 0 new must-fix"}
    for v in variants:
        s = {m: bootstrap_ci([r["variants"][v][m] or 0 for r in rows], ids) for m in METRICS}
        s["changed"] = sum(r["variants"][v]["changed"] for r in rows)
        s["new_unsupported_total"] = sum(r["variants"][v]["new_unsupported"] for r in rows)
        s["retention_mean"] = round(sum(r["variants"][v]["retention"] for r in rows) / max(1, len(rows)), 3)
        if v != "base":
            s["change_vs_base"] = {m: paired_bootstrap([r["variants"]["base"][m] or 0 for r in rows],
                                                       [r["variants"][v][m] or 0 for r in rows], ids) for m in METRICS}
        summary[v] = s
    if rows and all("base_seed2" in r for r in rows):
        summary["generation_noise"] = {
            m: {"mean_abs_product_difference": round(sum(abs((r["base_seed2"][m] or 0) - (r["variants"]["base"][m] or 0))
                                                         for r in rows) / len(rows), 4),
                "difference": paired_bootstrap([r["variants"]["base"][m] or 0 for r in rows],
                                               [r["base_seed2"][m] or 0 for r in rows], ids)} for m in METRICS}
        summary["generation_noise"]["note"] = "same card, seed 2 instead of seed 1; read u0 changes against this"
    save(out, rows, summary)


if __name__ == "__main__":
    main()
