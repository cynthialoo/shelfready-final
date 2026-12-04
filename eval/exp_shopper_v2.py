"""AI shopper, improvement round (11/21). Development products only (the 22 Home & Kitchen products of abo100 dev);
the freeze run repeats the winner on the test split.

What changed against eval/exp_shopper.py (11/20):
  - lean evaluation (only the top-3 labels are asked for; ~3x faster), 2 fixed candidate orders, 3 held-out questions,
    models llama3.1:8b + gemma3:4b (development) and mistral:7b (held-out)
  - test-retest: the unchanged listing is measured a second time on an independent set of candidate orders, so the
    noise of the measurement itself is known before any difference is read
  - variants of the SAME generated listing:
      base       the listing as generated (facts + bestseller examples + checks)
      v0         11/20 method: question-aware rewrite (development questions; no not-chosen reasons in lean mode)
      s1         front-loading, no model: bullets ordered by the shoppers' wording + a spec bullet from the card
      s2         E-GEO feature instruction (intent, own selling points, concrete specs, scannable, factual)
      s1b        (11/25, supplementary, only with --variants) front-loading corrected: bullets ordered by meaning,
                 no bullet removed, specs in both unit systems (shopper.frontload_semantic)
      s3         instruction found by the meta-optimizer (step "meta"; GEPA / E-GEO-style reflection, train products
                 and development questions/models only)
    every rewritten listing is checked and repaired like generation; new must-fix fact problems are counted.
Pre-registered decision (notes 11/21): adopt a variant only if, on held-out questions with all 3 models, its paired
change vs base is > 0 with the 95% interval above -1 pp, mistral alone is not worse than base, and it adds 0 new
must-fix fact problems. Otherwise keep the current method and report the result as it is.
    python -m eval.exp_shopper_v2 variants --setup data/eval/shopper_setup.json --split dev
    python -m eval.exp_shopper_v2 meta --run eval/results/shopper2_<time>
"""
import asyncio
import json
import time
from pathlib import Path

from eval.common import ROOT, arg_parser, card_from_item, items_from_args, run_async, save, start_run
from eval.stats import paired_bootstrap, sign_test
from backend import config, optimize, shopper
from backend.generate import generate_listing
from backend.platforms import load_profiles
from backend.review import review_listing
from backend.textutil import listing_text

DEV_MODELS = ["llama3.1:8b", "gemma3:4b"]
ALL_MODELS = DEV_MODELS + ["mistral:7b"]
VARIANTS = ["base", "v0", "s1", "s2"]


def frozen_for(item, card, fixed):
    leaf = fixed["leaf_by_item"].get(item["item_id"])
    if not leaf:
        return None
    return shopper.setup(card, leaf=leaf, questions=fixed["questions_by_leaf"][leaf])


async def build_variant(name, card, profile, base, base_report, frozen, instruction=None):
    dev_q = [q["question"] for q in frozen["questions"]["dev"][:4]]
    if name == "base":
        return base, base_report, 0
    if name == "s1":
        fields = shopper.frontload(base, card, profile, dev_q)
    elif name == "s1b":                             # 11/25: corrected front-loading (not in the default variants)
        fields = await shopper.frontload_semantic(base, card, profile, dev_q)
    elif name == "v0":
        fields = await shopper.rewrite(card, profile, base, [], questions=dev_q)
    else:
        fields = await shopper.rewrite_with_instruction(card, profile, base, instruction or shopper.EGEO_NOTE, dev_q)
    fields, report, extra = await optimize._check_and_repair(card, profile, base_report, fields, True)
    return fields, report, extra["new_unsupported"]


async def one(item, card, profile, frozen, args, variants, instructions):
    t0 = time.time()
    base = await generate_listing(card, profile, seed=1)
    base_report = await review_listing(base, profile, card)
    row = {"item": item["item_id"], "leaf": frozen["leaf_category"],
           "questions": {k: [q["question"] for q in v[: args.max_questions]] for k, v in frozen["questions"].items()},
           "variants": {}}
    for name in variants:
        try:
            fields, report, new_bad = await build_variant(name, card, profile, base, base_report, frozen,
                                                          instructions.get(name))
        except Exception as e:                       # noqa: BLE001  a broken rewrite counts as "unchanged"
            fields, report, new_bad = base, base_report, 0
            row.setdefault("errors", []).append(f"{name}: {type(e).__name__}: {str(e)[:150]}")
        ev = await shopper.evaluate_lean(fields, card, frozen, "final", ALL_MODELS, args.max_questions, args.shuffles)
        row["variants"][name] = {"final": ev["top3_rate"], "per_model": ev["per_model"], "new_unsupported": new_bad,
                                 "must_fix": report["must_fix"], "visible": shopper.visible_facts(fields, card),
                                 "fields": fields, "eval_errors": ev["errors"]}
        if name == "base" and args.retest:
            rt = await shopper.evaluate_lean(fields, card, frozen, "final", ALL_MODELS, args.max_questions,
                                             args.shuffles, seed_salt="retest")
            row["retest"] = {"final": rt["top3_rate"], "per_model": rt["per_model"]}
    row["seconds"] = round(time.time() - t0)
    return row


def summarize(rows, variants):
    ids = [r["item"] for r in rows]
    mean = lambda xs: round(sum(xs) / len(xs), 4) if xs else None
    out = {"products": len(rows), "models": ALL_MODELS, "chance_top3": 0.3, "decision_rule":
           "adopt only if held-out change > 0, 95% CI lower bound > -1 pp, mistral not worse, 0 new must-fix"}
    base = [r["variants"]["base"]["final"] for r in rows]
    for v in variants:
        if not all(v in r["variants"] for r in rows):
            continue
        vals = [r["variants"][v]["final"] for r in rows]
        mis_b = [r["variants"]["base"]["per_model"].get("mistral:7b") or 0 for r in rows]
        mis_v = [r["variants"][v]["per_model"].get("mistral:7b") or 0 for r in rows]
        out[v] = {"top3_heldout": mean(vals), "mistral": mean(mis_v),
                  "by_model": {m: mean([r["variants"][v]["per_model"].get(m) or 0 for r in rows]) for m in ALL_MODELS},
                  "new_unsupported_total": sum(r["variants"][v]["new_unsupported"] for r in rows),
                  "visible_fact_share": mean([r["variants"][v]["visible"]["share"] or 0 for r in rows])}
        if v != "base":
            out[v]["change_vs_base"] = paired_bootstrap(base, vals, ids)
            out[v]["mistral_change_vs_base"] = paired_bootstrap(mis_b, mis_v, ids)
            out[v]["sign_test"] = sign_test(base, vals)
    if all("retest" in r for r in rows):
        rt = [r["retest"]["final"] for r in rows]
        out["retest"] = {"base_again_mean": mean(rt), "difference": paired_bootstrap(base, rt, ids),
                         "mean_abs_product_difference": mean([abs(a - b) for a, b in zip(base, rt)]),
                         "note": "same listing, independent candidate orders: the measurement noise"}
    return out


def cmd_variants(args):
    fixed = json.loads(Path(args.setup).read_text(encoding="utf-8"))
    items = items_from_args(args)
    profile = load_profiles()[args.platform]
    variants = args.variants.split(",")
    if args.resume:
        out = Path(args.resume)
        rows = json.loads((out / "results.json").read_text(encoding="utf-8"))
    else:
        out = start_run("shopper2", vars(args))
        rows = []
    done = {r["item"] for r in rows}
    for k, item in enumerate(items, 1):
        if item["item_id"] in done:
            continue
        card = card_from_item(item)
        frozen = frozen_for(item, card, fixed)
        if frozen is None:
            continue
        print(f"  {k}/{len(items)} {item['item_id']} ({frozen['leaf_category']})", flush=True)
        try:
            rows.append(run_async(one(item, card, profile, frozen, args, variants, {})))
        except Exception as e:                       # noqa: BLE001
            print(f"  {item['item_id']} failed: {type(e).__name__}: {str(e)[:200]}", flush=True)
            continue
        save(out, rows, {"partial": True, "products_done": len(rows)})
    save(out, rows, summarize(rows, variants))


async def score_instruction(instruction, products, profile, args):
    """Average development top-3 rate (development questions, development models) of an instruction on products."""
    scores, examples = [], []
    for p in products:
        try:
            fields, _, _ = await build_variant("s3", p["card"], profile, p["base"], p["report"], p["frozen"], instruction)
        except Exception:                            # noqa: BLE001
            fields = p["base"]
        ev = await shopper.evaluate_lean(fields, p["card"], p["frozen"], "dev", args.meta_models, 4, args.shuffles)
        scores.append(ev["top3_rate"] or 0)
        examples.append({"leaf": p["frozen"]["leaf_category"], "before": p["dev_base"], "after": ev["top3_rate"] or 0,
                         "questions": [q["question"] for q in p["frozen"]["questions"]["dev"][:4]],
                         "copy": listing_text(fields)})
    return sum(scores) / len(scores), examples


def cmd_meta(args):
    """Prompt meta-optimization on train products (development questions and models only), then the best
    instruction is applied to every product and measured on held-out questions with all models (variant s3)."""
    out = Path(args.run)
    rows = json.loads((out / "results.json").read_text(encoding="utf-8"))
    fixed = json.loads(Path(args.setup).read_text(encoding="utf-8"))
    profile = load_profiles()[args.platform]
    items = {i["item_id"]: i for i in items_from_args(args)}
    ids = sorted(r["item"] for r in rows)
    train_ids = [i for i in ids if shopper._h(i) % 2 == 0][: args.train]
    products = []
    for i in train_ids:
        card = card_from_item(items[i])
        frozen = frozen_for(items[i], card, fixed)
        base = run_async(generate_listing(card, profile, seed=1))
        report = run_async(review_listing(base, profile, card))
        dev = run_async(shopper.evaluate_lean(base, card, frozen, "dev", args.meta_models, 4, args.shuffles))
        products.append({"card": card, "frozen": frozen, "base": base, "report": report, "dev_base": dev["top3_rate"] or 0})
    base_score = sum(p["dev_base"] for p in products) / len(products)
    current = shopper.EGEO_NOTE
    score, examples = run_async(score_instruction(current, products, profile, args))
    history = [{"instruction": current, "score": score}]
    print(f"[meta] base {base_score:.3f}; E-GEO instruction {score:.3f}", flush=True)
    best = dict(history[0])
    for it in range(args.iterations):
        cand = run_async(shopper.propose_instruction(best["instruction"], history, examples))
        s, ex = run_async(score_instruction(cand, products, profile, args))
        history.append({"instruction": cand, "score": s})
        print(f"[meta] iteration {it + 1}: {s:.3f}  {cand[:160]}", flush=True)
        if s > best["score"]:
            best, examples = {"instruction": cand, "score": s}, ex
    meta = {"train_items": train_ids, "base_dev_score": base_score, "history": history, "best": best,
            "models": args.meta_models}
    (out / "meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    for r in rows:                                   # apply the best instruction to every product (variant s3)
        if "s3" in r["variants"]:
            continue
        item = items[r["item"]]
        card = card_from_item(item)
        frozen = frozen_for(item, card, fixed)

        class A:                                     # the per-product runner reads these settings
            max_questions, shuffles, retest = args.max_questions, args.shuffles, False
        try:
            r3 = run_async(one(item, card, profile, frozen, A, ["s3"], {"s3": best["instruction"]}))
            r["variants"]["s3"] = r3["variants"]["s3"]
        except Exception as e:                       # noqa: BLE001
            print(f"  {r['item']} s3 failed: {e!r}"[:200], flush=True)
            continue
        print(f"  s3 {r['item']} done", flush=True)
        save(out, rows, {"partial": True, "meta": meta})
    summary = summarize(rows, VARIANTS + ["s3"])
    summary["meta"] = {k: v for k, v in meta.items() if k != "history"} | {
        "history": [{"score": h["score"], "instruction": h["instruction"]} for h in history]}
    save(out, rows, summary)


def main():
    ap = arg_parser(__doc__)
    ap.add_argument("step", choices=["variants", "meta"])
    ap.add_argument("--platform", default="amazon")
    ap.add_argument("--setup", default="data/eval/shopper_setup.json")
    ap.add_argument("--variants", default=",".join(VARIANTS))
    ap.add_argument("--max-questions", type=int, default=3)
    ap.add_argument("--shuffles", type=int, default=2)
    ap.add_argument("--no-retest", dest="retest", action="store_false")
    ap.add_argument("--resume")
    ap.add_argument("--run", help="meta: the shopper2 results folder to extend")
    ap.add_argument("--train", type=int, default=8)
    ap.add_argument("--iterations", type=int, default=2)
    ap.add_argument("--meta-models", default="llama3.1:8b")
    args = ap.parse_args()
    args.meta_models = args.meta_models.split(",") if isinstance(args.meta_models, str) else args.meta_models
    cmd_variants(args) if args.step == "variants" else cmd_meta(args)


if __name__ == "__main__":
    main()
