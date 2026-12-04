"""AI shopper experiment (5.1): top-3 rate before vs after the rewrite.

Protocol:
  1. For each product: freeze candidates (9 similar products) and questions; split questions dev/held-out.
  2. Development: rewrite using development questions and models only.
  3. Final (--final): evaluate original and rewritten listings on HELD-OUT questions with the development
     models AND the held-out model. Report the held-out model separately.
  4. Unit of analysis for intervals is the product (cluster bootstrap over products); a product's trials
     (questions x orders x models) are not independent samples.
Also counts new unsupported statements introduced by the rewrite (target: 0) and the "style-only" control:
the same rewrite step with no facts added, to see whether gains come from information or from wording.
    python -m eval.exp_shopper --split test --final
"""
import json
from pathlib import Path

from eval.common import arg_parser, card_from_item, items_from_args, run_async, save, start_run
from eval.stats import paired_bootstrap, sign_test
from backend import optimize, shopper
from backend.generate import generate_listing
from backend.platforms import load_profiles
from backend.review import review_listing


def covered(frozen: dict, fixed_leaf: bool = False) -> tuple[bool, str]:
    """A product is in the experiment only when the reference data has a real comparison set for it."""
    q = frozen["questions"]
    if frozen.get("synthetic"):
        return False, "synthetic reference data"
    if frozen.get("candidates_same_leaf", 0) < 9:
        return False, f"only {frozen.get('candidates_same_leaf', 0)} candidates in leaf {frozen['leaf_category']}"
    if frozen.get("questions_same_leaf", 0) < 4 or not q["dev"] or not q["final"]:
        return False, f"only {frozen.get('questions_same_leaf', 0)} shopper questions for {frozen['leaf_category']}"
    if not fixed_leaf and frozen.get("top_similarity", 0) < 0.08:      # within one leaf, shared words weigh little in TF-IDF
        return False, f"no close products (top similarity {frozen.get('top_similarity', 0):.2f})"
    return True, ""


async def one(card, profile, final: bool, max_questions: int, frozen: dict):
    fields = await generate_listing(card, profile, seed=1)
    report = await review_listing(fields, profile, card)
    stage = await optimize.run_shopper(card, profile, fields, report, frozen, "dev", max_questions=max_questions)
    res = {"dev_before": stage["before"]["top3_rate"], "dev_after": stage["after"]["top3_rate"],
           "added": [m["label"] for m in stage["diagnosis"]["missing"]], "new_unsupported": stage["new_unsupported"],
           "per_model_dev": {"before": stage["before"]["per_model"], "after": stage["after"]["per_model"]}}
    if final:
        b = await shopper.evaluate(fields, card, frozen, split="final", max_questions=max_questions)
        a = await shopper.evaluate(stage["fields"], card, frozen, split="final", max_questions=max_questions)
        res.update({"final_before": b["top3_rate"], "final_after": a["top3_rate"],
                    "final_top1_before": b["top1_rate"], "final_top1_after": a["top1_rate"],
                    "per_model_final": {"before": b["per_model"], "after": a["per_model"]}})
    res["synthetic"] = frozen["synthetic"]
    res["leaf_category"] = frozen["leaf_category"]
    res["questions"] = {k: [x["question"] for x in v[:max_questions]] for k, v in frozen["questions"].items()}
    res["fields_before"], res["fields_after"] = fields, stage["fields"]
    res["missing_facts"] = stage["diagnosis"]["missing"]
    return res


def main():
    ap = arg_parser(__doc__)
    ap.add_argument("--platform", default="amazon")
    ap.add_argument("--final", action="store_true", help="also run held-out questions and the held-out model")
    ap.add_argument("--max-questions", type=int, default=6)
    ap.add_argument("--max-products", type=int, default=0, help="stop after this many covered products")
    ap.add_argument("--resume", help="results folder of a run that stopped: continue it")
    ap.add_argument("--setup", help="JSON with leaf_by_item and questions_by_leaf (data/eval/shopper_setup.json)")
    args = ap.parse_args()
    fixed = json.loads(Path(args.setup).read_text(encoding="utf-8")) if args.setup else None
    items = items_from_args(args)
    profile = load_profiles()[args.platform]
    if args.resume:                      # continue a run that stopped: keep its rows, skip their products
        out = Path(args.resume)
        prev = json.loads((out / "summary.json").read_text(encoding="utf-8"))
        rows = json.loads((out / "results.json").read_text(encoding="utf-8"))
        excluded = [e for e in prev.get("excluded", []) if e.get("reason") != "error"]
    else:
        out = start_run("shopper", vars(args))
        rows, excluded = [], []
    done = {r["item"] for r in rows} | {e["item"] for e in excluded}
    for k, item in enumerate(items, 1):
        if item["item_id"] in done:
            continue
        card = card_from_item(item)
        if fixed:
            leaf = fixed["leaf_by_item"].get(item["item_id"])
            if not leaf:
                excluded.append({"item": item["item_id"], "product_type": item.get("product_type"),
                                 "reason": "no matching Home_and_Kitchen leaf category in the reference data"})
                print(f"  {k}/{len(items)} {item['item_id']} excluded: no matching leaf", flush=True)
                continue
            frozen = shopper.setup(card, leaf=leaf, questions=fixed["questions_by_leaf"][leaf])
        else:
            frozen = shopper.setup(card)
        ok, why = covered(frozen, fixed_leaf=bool(fixed))
        if not ok:
            excluded.append({"item": item["item_id"], "product_type": item.get("product_type"), "reason": why})
            print(f"  {k}/{len(items)} {item['item_id']} excluded: {why}", flush=True)
            continue
        print(f"  {k}/{len(items)} {item['item_id']} ({frozen['leaf_category']})", flush=True)
        try:
            res = run_async(one(card, profile, args.final, args.max_questions, frozen))
        except Exception as e:           # one product's failure must not end the whole run
            excluded.append({"item": item["item_id"], "product_type": item.get("product_type"), "reason": "error",
                             "error": f"{type(e).__name__}: {str(e)[:200]}"})
            print(f"  {k}/{len(items)} {item['item_id']} failed: {type(e).__name__}", flush=True)
            continue
        rows.append({"item": item["item_id"], "product_type": item.get("product_type"), **res})
        save(out, rows, {"partial": True, "products_done": len(rows), "excluded": excluded})
        if args.max_products and len(rows) >= args.max_products:
            break
    if not rows:
        save(out, rows, {"products": 0, "excluded": excluded})
        print("No product is covered by the reference data.")
        return
    ids = [r["item"] for r in rows]
    summary = {"products": len(rows), "target": "+15 percentage points top-3, no new unsupported statements",
               "dev": paired_bootstrap([r["dev_before"] for r in rows], [r["dev_after"] for r in rows], ids),
               "new_unsupported_total": sum(r["new_unsupported"] for r in rows),
               "products_with_additions": sum(bool(r["added"]) for r in rows),
               "excluded": excluded,
               "chance_top3": 0.3}
    mean = lambda xs: round(sum(xs) / len(xs), 3)
    summary["top3_rate"] = {"dev_before": mean([r["dev_before"] for r in rows]),
                            "dev_after": mean([r["dev_after"] for r in rows])}
    if args.final:
        summary["top3_rate"].update({"final_before": mean([r["final_before"] for r in rows]),
                                     "final_after": mean([r["final_after"] for r in rows])})
        per_model = {}
        for r in rows:
            for when in ("before", "after"):
                for m, v in r["per_model_final"][when].items():
                    per_model.setdefault(m, {"role": v["role"], "before": [], "after": []})[when].append(v["top3_rate"])
        summary["final_by_model"] = {m: {"role": v["role"], "before": mean(v["before"]), "after": mean(v["after"])}
                                     for m, v in per_model.items()}
    if args.final:
        summary["final_heldout"] = paired_bootstrap([r["final_before"] for r in rows], [r["final_after"] for r in rows], ids)
        summary["final_sign_test"] = sign_test([r["final_before"] for r in rows], [r["final_after"] for r in rows])
    save(out, rows, summary)


if __name__ == "__main__":
    main()
