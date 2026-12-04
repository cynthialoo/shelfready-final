"""Fact-count curve (11/25; supplementary analysis after the improvement round; development products only).

Question: is the AI-shopper top-3 rate low because the fact card holds too little information?
The same products get fact cards at several levels (eval.common.card_at_level):
    L0  product name + category + one spec        L1  the current evaluation card (the "base" of exp_shopper_v2)
    L2  L1 + first 2 original bullets             L3  L1 + first 5 original bullets (main comparison: L3 vs L1)
Controlled: candidates and questions are fixed from the L1 card for every level (shopper.setup puts the selling
points into its retrieval query, so they would otherwise change with the level). The bestseller examples used at
generation may change with the facts, as in the product.
Each level: Amazon listing (seed 1) -> checks -> automatic repair when the checks find a must-fix problem (as the
web app does) -> three shoppers on held-out questions (same settings as exp_shopper_v2). The checks of the listing
as generated are kept next to the checks of the final listing ("as_generated"). --no-repair measures the listing as
generated (the "base" of exp_shopper_v2 is not repaired; the two agree whenever L1 has no must-fix problem).
L1 and L3 are measured twice (independent candidate orders) to know the measurement noise.
Walmart: listing generated, checked and repaired the same way (description length against the word minimum); no shopper.
Change log: the repair step was added on 11/24 after a 2-product trial (L3 of one product wrote centimeters as
inches; the checks caught it, but the unrepaired text went to the shoppers). No 22-product run existed yet.
Pre-registered reading (report/notes.md, 2026-11-25): "more facts help" only if the L3 - L1 change is > 0, its 95%
interval is above 0, the change is larger than the measurement noise (the largest absolute bound of the 95% interval
of the L1 retest difference, a mean over the same products), mistral alone is not worse (change >= 0), and the
final L3 listings have no more must-fix fact problems than L1 (the count before repair is reported as well).
Otherwise report that adding facts did not reliably raise the rate. summary["decision"] applies the rule; it also
shows the stricter per-product reading (change > mean absolute per-product retest difference) for transparency.
A product whose top-3 rate is missing at either level (every shopper call failed) is left out of that comparison.
Not part of eval/freeze_run.sh.
    python -m eval.exp_facts_curve --split dev --setup data/eval/shopper_setup.json --levels L1,L3
    python -m eval.exp_facts_curve --split dev --levels L0,L2 --resume eval/results/facts_curve_<time>
"""
import json
import time
from pathlib import Path

from eval.common import (FACT_LEVELS, arg_parser, card_at_level, card_from_item, items_from_args, restating_bullets,
                         run_async, save, start_run)
from eval.exp_shopper_v2 import ALL_MODELS, frozen_for
from eval.stats import paired_bootstrap, sign_test
from backend import optimize, shopper
from backend.facts import feature_texts, usable_facts
from backend.generate import generate_listing
from backend.platforms import load_profiles
from backend.repair import repair_listing
from backend.review import review_listing

RETEST_LEVELS = {"L1", "L3"}
HOLDOUT = "mistral:7b"


def n_facts_ui(card) -> int:
    """Confirmed facts counted like the web page's completeness hint (review.completeness): all confirmed fields,
    brand/model/category included, plus selling points. Used to translate the curve into a recommended number."""
    return len(usable_facts(card)) + len(feature_texts(card))


def n_useful_facts(card) -> int:
    """Facts a shopper can use: confirmed attributes without brand/model/category, plus selling points."""
    return len([k for k in usable_facts(card) if k not in shopper.SKIP_FACTS]) + len(feature_texts(card))


def _checks(report) -> dict:
    return {"must_fix": report["must_fix"], "fact_errors": optimize._fact_errors(report), "score": report["score"]}


async def checked_listing(card, profile, repair: bool):
    """Generate (seed 1), check and, like the web app, repair when a must-fix problem is found.
    Returns the final fields and report, the checks of the listing as generated, and what the repair did."""
    fields = await generate_listing(card, profile, seed=1)
    report = await review_listing(fields, profile, card)
    as_generated, did = _checks(report), None
    if repair and report["must_fix"]:
        r = await repair_listing(card, profile, fields, report)
        fields, report = r["fields"], r["report"]
        did = {"status": r.get("status"), "attempts": r.get("attempts"), "chosen_attempt": r.get("chosen_attempt")}
    return fields, report, as_generated, did


async def one_level(item, level, frozen, amazon, walmart, args):
    t0 = time.time()
    card = card_at_level(item, level)
    fields, report, as_generated, repair = await checked_listing(card, amazon, args.repair)
    ev = await shopper.evaluate_lean(fields, card, frozen, "final", args.models, args.max_questions, args.shuffles)
    row = {"n_facts": n_useful_facts(card), "n_facts_ui": n_facts_ui(card), "restating_bullets": restating_bullets(item, level),
           "visible_v2": shopper.visible_facts_v2(fields, card), "top3": ev["top3_rate"], "per_model": ev["per_model"], **_checks(report),
           "as_generated": as_generated, "repair": repair,
           "visible": shopper.visible_facts(fields, card), "fields": fields, "eval_errors": ev["errors"]}
    if args.retest and level in RETEST_LEVELS:
        rt = await shopper.evaluate_lean(fields, card, frozen, "final", args.models, args.max_questions,
                                         args.shuffles, seed_salt="retest")
        row["retest_top3"] = rt["top3_rate"]
    if walmart is not None:
        wf, wr, w_gen, w_repair = await checked_listing(card, walmart, args.repair)
        row["walmart"] = {"desc_words": len(str(wf.get("description") or "").split()),
                          "min_words_ok": not any(i.get("rule") == "min_words" for i in wr["issues"]),
                          **_checks(wr), "as_generated": w_gen, "repair": w_repair, "fields": wf}
    row["seconds"] = round(time.time() - t0)
    return row


def summarize(rows, levels, models=ALL_MODELS):
    mean = lambda xs: round(sum(xs) / len(xs), 4) if xs else None
    out = {"products": len(rows), "models": models, "chance_top3": 0.3, "reference_level": "L1",
           "reading_rule": "more facts help only if L3 - L1 > 0, 95% CI above 0, larger than the measurement noise "
                           "(largest absolute bound of the L1 retest-difference CI), mistral not worse, no more "
                           "must-fix fact problems than L1 (final listings); see decision"}
    for lv in levels:
        have = [r for r in rows if lv in r["levels"]]
        if not have:
            continue
        cells = [r["levels"][lv] for r in have]
        s = {"products": len(have), "n_facts_mean": mean([c["n_facts"] for c in cells]),
             "n_facts_ui_mean": mean([c["n_facts_ui"] for c in cells if c.get("n_facts_ui") is not None]),
             "top3_heldout": mean([c["top3"] for c in cells if c["top3"] is not None]),
             "top3_missing": sum(1 for c in cells if c["top3"] is None),
             "by_model": {m: mean([c["per_model"].get(m) or 0 for c in cells]) for m in models},
             "fact_errors_total": sum(c["fact_errors"] for c in cells),
             "fact_errors_as_generated_total": sum(c.get("as_generated", c)["fact_errors"] for c in cells),
             "listings_repaired": sum(1 for c in cells if c.get("repair")),
             "must_fix_total": sum(c["must_fix"] for c in cells), "score_mean": mean([c["score"] for c in cells]),
             "visible_fact_share": mean([c["visible"]["share"] or 0 for c in cells])}
        wal = [c["walmart"] for c in cells if "walmart" in c]
        if wal:
            s["walmart"] = {"desc_words_mean": mean([w["desc_words"] for w in wal]),
                            "min_words_ok_share": mean([1.0 if w["min_words_ok"] else 0.0 for w in wal]),
                            "fact_errors_total": sum(w["fact_errors"] for w in wal),
                            "score_mean": mean([w["score"] for w in wal])}
        rt = [(r, c) for r, c in zip(have, cells) if c.get("retest_top3") is not None and c["top3"] is not None]
        if rt and len(rt) == len(cells) - s["top3_missing"]:
            a, b = [c["top3"] for _, c in rt], [c["retest_top3"] for _, c in rt]
            s["retest"] = {"again_mean": mean(b), "difference": paired_bootstrap(a, b, [r["item"] for r, _ in rt]),
                           "mean_abs_product_difference": mean([abs(x - y) for x, y in zip(a, b)]),
                           "note": "same listing, independent candidate orders: the measurement noise"}
        if lv != "L1":
            both = [r for r in have if "L1" in r["levels"]]
            measured = [r for r in both if r["levels"]["L1"]["top3"] is not None and r["levels"][lv]["top3"] is not None]
            s["products_compared"] = len(measured)
            if measured:
                ids = [r["item"] for r in measured]
                a = [r["levels"]["L1"]["top3"] for r in measured]
                b = [r["levels"][lv]["top3"] for r in measured]
                held = [r for r in measured if r["levels"]["L1"]["per_model"].get(HOLDOUT) is not None
                        and r["levels"][lv]["per_model"].get(HOLDOUT) is not None]
                ma = [r["levels"]["L1"]["per_model"][HOLDOUT] for r in held]
                mb = [r["levels"][lv]["per_model"][HOLDOUT] for r in held]
                s["change_vs_L1"] = paired_bootstrap(a, b, ids)
                s["mistral_change_vs_L1"] = paired_bootstrap(ma, mb, [r["item"] for r in held]) if held else None
                s["sign_test_vs_L1"] = sign_test(a, b)
                clean = [r for r in measured if not r["levels"][lv].get("restating_bullets")]
                if 0 < len(clean) < len(measured):   # the same comparison without products whose bullets restate specs
                    s["change_vs_L1_without_restating_bullets"] = paired_bootstrap(
                        [r["levels"]["L1"]["top3"] for r in clean], [r["levels"][lv]["top3"] for r in clean],
                        [r["item"] for r in clean])
                s["fact_errors_vs_L1"] = (sum(r["levels"][lv]["fact_errors"] for r in both)
                                          - sum(r["levels"]["L1"]["fact_errors"] for r in both))
                gen = lambda c: c.get("as_generated", c)["fact_errors"]
                s["fact_errors_as_generated_vs_L1"] = (sum(gen(r["levels"][lv]) for r in both)
                                                       - sum(gen(r["levels"]["L1"]) for r in both))
        out[lv] = s
    if "L1" in out and "L3" in out:
        out["decision"] = decide(out["L1"], out["L3"])
    return out


def decide(l1: dict, l3: dict) -> dict:
    """The pre-registered reading of L3 vs L1 (report/notes.md, 2026-11-25), criterion by criterion."""
    ch, rt, mi = l3.get("change_vs_L1"), l1.get("retest"), l3.get("mistral_change_vs_L1")
    if not ch or not rt:
        return {"verdict": "incomplete", "why": "needs L1 and L3 with the L1 retest"}
    noise = max(abs(rt["difference"]["low"]), abs(rt["difference"]["high"]))
    crit = {"change_above_0": ch["estimate"] > 0,
            "ci_above_0": ch["low"] > 0,
            "larger_than_noise": ch["estimate"] > noise,
            "mistral_not_worse": mi is not None and mi["estimate"] >= 0,
            "no_more_fact_errors": l3.get("fact_errors_vs_L1", 1) <= 0}
    return {"verdict": "more facts help" if all(crit.values()) else "adding facts did not reliably raise the rate",
            "criteria": crit, "change": ch, "noise_bound": round(noise, 4),
            "per_product_reading": {"mean_abs_product_difference": rt["mean_abs_product_difference"],
                                    "change_larger": ch["estimate"] > rt["mean_abs_product_difference"],
                                    "note": "stricter, shown for transparency; not the pre-registered criterion"}}


def main():
    ap = arg_parser(__doc__)
    ap.add_argument("--setup", default="data/eval/shopper_setup.json")
    ap.add_argument("--levels", default="L1,L3", help="comma-separated, from L0,L1,L2,L3")
    ap.add_argument("--max-questions", type=int, default=3)
    ap.add_argument("--shuffles", type=int, default=2)
    ap.add_argument("--no-retest", dest="retest", action="store_false")
    ap.add_argument("--no-walmart", dest="walmart", action="store_false")
    ap.add_argument("--no-repair", dest="repair", action="store_false",
                    help="measure the listing as generated (no automatic repair of must-fix problems)")
    ap.add_argument("--models", default=",".join(ALL_MODELS),
                    help="shopper models; a separate run with one strong model (e.g. gemma3:27b) is the calibration "
                         "check: does the direction of L3 - L1 agree with the small models?")
    ap.add_argument("--resume", help="results folder to extend (finished product/level pairs are skipped)")
    args = ap.parse_args()
    args.models = [m.strip() for m in args.models.split(",") if m.strip()]
    levels = [x.strip() for x in args.levels.split(",") if x.strip()]
    unknown = [x for x in levels if x not in FACT_LEVELS]
    if unknown:
        ap.error(f"unknown level(s) {unknown}; choose from {list(FACT_LEVELS)}")
    fixed = json.loads(Path(args.setup).read_text(encoding="utf-8"))
    items = items_from_args(args)
    profiles = load_profiles()
    amazon, walmart = profiles["amazon"], profiles["walmart"] if args.walmart else None
    if args.resume:
        out = Path(args.resume)
        rows = json.loads((out / "results.json").read_text(encoding="utf-8"))
    else:
        out = start_run("facts_curve", vars(args))
        rows = []
    by_item = {r["item"]: r for r in rows}
    all_levels = sorted({lv for r in rows for lv in r["levels"]} | set(levels))
    for k, item in enumerate(items, 1):
        frozen = frozen_for(item, card_from_item(item), fixed)       # candidates and questions from L1, all levels
        if frozen is None:
            continue
        row = by_item.get(item["item_id"])
        if row is None:
            row = {"item": item["item_id"], "leaf": frozen["leaf_category"], "levels": {},
                   "questions": [q["question"] for q in frozen["questions"]["final"][: args.max_questions]]}
        for lv in levels:
            if lv in row["levels"]:
                continue
            print(f"  {k}/{len(items)} {item['item_id']} {lv}", flush=True)
            try:
                row["levels"][lv] = run_async(one_level(item, lv, frozen, amazon, walmart, args))
            except Exception as e:                       # noqa: BLE001
                print(f"  {item['item_id']} {lv} failed: {type(e).__name__}: {str(e)[:200]}", flush=True)
                continue
            if item["item_id"] not in by_item:
                by_item[item["item_id"]] = row
                rows.append(row)
            save(out, rows, {"partial": True, "products_done": len(rows)})
    save(out, rows, summarize(rows, all_levels, args.models))


if __name__ == "__main__":
    main()
