"""Pointwise shopper scoring (11/25; supplementary; development products only). A second way to measure, next to
the held-out top-3 rate, which stays the main measure.

Why: the top-3 choice among 10 listings moved by 11 points when the same listing was measured twice. Here every
listing is rated alone on a 0-10 rubric (shopper.evaluate_pointwise), 3 draws at temperature 0.7 averaged, and
our listing is ranked among the 9 candidates by score. Main number: mean percentile (chance 0.5); also the
expected top-3 rate with ties split evenly (chance 0.3).
No listing is generated: the saved listings of earlier runs are read from their results folders
(exp_shopper_v2: variants base, v0, s1, s1b ...; exp_facts_curve: levels L0-L3). Candidates and questions are the
frozen ones of the current card, as everywhere else.
  --limit-chars 700,full   what the shopper reads of each listing (700 = as in the top-3 runs; full = everything)
  --retest                 a second, independent set of draws: the noise of this measure
  --control                also temperature 0 with one draw (deterministic; cannot be retested)
Pre-registered reading (notes 11/25): the measure is usable if the mean absolute per-product retest difference of
the percentile is clearly below that of the top-3 rate (target: half of 0.11) and no model puts 60% or more of
its scores on one value. If usable it is reported as a supplementary measure only.
Not part of eval/freeze_run.sh.
    python -m eval.exp_shopper_pointwise --split dev --from eval/results/shopper2_<time>,eval/results/facts_curve_<time> \\
        --compare base,v0,s1,s1b,L1,L3 --limit-chars 700,full --retest
"""
import json
import time
from pathlib import Path

from eval.common import FACT_LEVELS, arg_parser, card_at_level, card_from_item, items_from_args, run_async, save, start_run
from eval.exp_shopper_v2 import ALL_MODELS, frozen_for
from eval.stats import paired_bootstrap
from backend import shopper

FULL = 100_000


def load_listings(folders: list[str]) -> dict:
    """{item_id: {version name: fields}} from exp_shopper_v2 ("variants") and exp_facts_curve ("levels") results.
    A later folder wins when two folders hold the same version of a product."""
    out: dict = {}
    for folder in folders:
        for r in json.loads((Path(folder) / "results.json").read_text(encoding="utf-8")):
            for name, cell in {**r.get("variants", {}), **r.get("levels", {})}.items():
                if isinstance(cell, dict) and cell.get("fields"):
                    out.setdefault(r["item"], {})[name] = cell["fields"]
    return out


def limit_of(name: str) -> int:
    return FULL if name == "full" else int(name)


async def one(item, listings, frozen, args):
    t0 = time.time()
    row = {"item": item["item_id"], "leaf": frozen["leaf_category"], "versions": {}}
    for name in args.compare:
        if name not in listings:
            continue
        card = card_at_level(item, name) if name in FACT_LEVELS else card_from_item(item)
        cell = {"visible_v2": shopper.visible_facts_v2(listings[name], card)}
        for lim in args.limit_chars:
            kw = dict(max_questions=args.max_questions, limit=limit_of(lim))
            ev = await shopper.evaluate_pointwise(listings[name], card, frozen, "final", args.models,
                                                  samples=args.samples, temperature=args.temperature, **kw)
            c = {k: ev[k] for k in ("percentile", "p_top3", "score", "per_model", "most_common_score_share", "errors")}
            if args.retest:
                rt = await shopper.evaluate_pointwise(listings[name], card, frozen, "final", args.models,
                                                      samples=args.samples, temperature=args.temperature,
                                                      seed_salt="retest", **kw)
                c["retest_percentile"], c["retest_p_top3"] = rt["percentile"], rt["p_top3"]
            if args.control:
                ct = await shopper.evaluate_pointwise(listings[name], card, frozen, "final", args.models, samples=1,
                                                      temperature=0.0, **kw)
                c["control_t0"] = {"percentile": ct["percentile"], "p_top3": ct["p_top3"]}
            cell[lim] = c
        row["versions"][name] = cell
    row["seconds"] = round(time.time() - t0)
    return row


def summarize(rows, args):
    mean = lambda xs: round(sum(xs) / len(xs), 4) if xs else None
    present = [n for n in args.compare if any(n in r["versions"] for r in rows)]
    baseline = next((n for n in present if all(n in r["versions"] for r in rows)), None)
    out = {"products": len(rows), "models": args.models, "samples": args.samples, "temperature": args.temperature,
           "chance": {"percentile": 0.5, "p_top3": 0.3}, "baseline": baseline,
           "reading_rule": "usable if the retest difference of the percentile is clearly below 0.11 (target: half) "
                           "and no model has 60% or more of its scores on one value; supplementary measure only"}
    for lim in args.limit_chars:
        block = {}
        for name in present:
            have = [r for r in rows if name in r["versions"]]
            cells = [r["versions"][name][lim] for r in have]
            s = {"products": len(have), "percentile": mean([c["percentile"] or 0 for c in cells]),
                 "p_top3": mean([c["p_top3"] or 0 for c in cells]), "score": mean([c["score"] or 0 for c in cells]),
                 "by_model": {m: mean([c["per_model"].get(m) or 0 for c in cells]) for m in args.models},
                 "most_common_score_share": {m: mean([c["most_common_score_share"].get(m) or 0 for c in cells])
                                             for m in args.models}}
            if all(c.get("retest_percentile") is not None for c in cells) and cells:
                a, b = [c["percentile"] or 0 for c in cells], [c["retest_percentile"] or 0 for c in cells]
                s["retest"] = {"mean_abs_product_difference": mean([abs(x - y) for x, y in zip(a, b)]),
                               "difference": paired_bootstrap(a, b, [r["item"] for r in have]),
                               "p_top3_mean_abs_product_difference": mean(
                                   [abs((c["p_top3"] or 0) - (c["retest_p_top3"] or 0)) for c in cells])}
            if all("control_t0" in c for c in cells) and cells:
                s["control_t0_percentile"] = mean([c["control_t0"]["percentile"] or 0 for c in cells])
            if baseline and name != baseline:
                both = [r for r in have if baseline in r["versions"]]
                ids = [r["item"] for r in both]
                for key in ("percentile", "p_top3"):
                    s[f"{key}_change_vs_{baseline}"] = paired_bootstrap(
                        [r["versions"][baseline][lim][key] or 0 for r in both],
                        [r["versions"][name][lim][key] or 0 for r in both], ids)
            block[name] = s
        out[f"limit_{lim}"] = block
    return out


def main():
    ap = arg_parser(__doc__)
    ap.add_argument("--from", dest="folders", required=True, help="comma-separated results folders with saved listings")
    ap.add_argument("--compare", default="base,v0,s1,s1b,L1,L3", help="versions to score; missing ones are skipped")
    ap.add_argument("--setup", default="data/eval/shopper_setup.json")
    ap.add_argument("--models", default=",".join(ALL_MODELS))
    ap.add_argument("--limit-chars", default="700", help="comma-separated: 700 and/or full")
    ap.add_argument("--max-questions", type=int, default=3)
    ap.add_argument("--samples", type=int, default=3)
    ap.add_argument("--temperature", type=float, default=0.7)
    ap.add_argument("--retest", action="store_true")
    ap.add_argument("--control", action="store_true")
    ap.add_argument("--resume")
    args = ap.parse_args()
    for key in ("compare", "models", "limit_chars"):
        setattr(args, key, [x.strip() for x in getattr(args, key).split(",") if x.strip()])
    listings = load_listings([f.strip() for f in args.folders.split(",") if f.strip()])
    fixed = json.loads(Path(args.setup).read_text(encoding="utf-8"))
    items = [i for i in items_from_args(args) if i["item_id"] in listings]
    if args.resume:
        out = Path(args.resume)
        rows = json.loads((out / "results.json").read_text(encoding="utf-8"))
    else:
        out = start_run("shopper_pointwise", vars(args))
        rows = []
    done = {r["item"] for r in rows}
    for k, item in enumerate(items, 1):
        if item["item_id"] in done:
            continue
        frozen = frozen_for(item, card_from_item(item), fixed)
        if frozen is None:
            continue
        print(f"  {k}/{len(items)} {item['item_id']} ({', '.join(n for n in args.compare if n in listings[item['item_id']])})",
              flush=True)
        try:
            rows.append(run_async(one(item, listings[item["item_id"]], frozen, args)))
        except Exception as e:                       # noqa: BLE001
            print(f"  {item['item_id']} failed: {type(e).__name__}: {str(e)[:200]}", flush=True)
            continue
        save(out, rows, {"partial": True, "products_done": len(rows)})
    save(out, rows, summarize(rows, args))


if __name__ == "__main__":
    main()
