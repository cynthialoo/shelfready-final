"""Retry experiment: 0 repairs vs at most 3 repairs (first generation + up to MAX_REPAIRS).

Reports final must-fix-free rate, mean attempts, time, manual-review rate, and how many listings improved.
Unit: listing (product x platform). Same first generation is used for both arms (paired).
    python -m eval.exp_retry --split test
"""
import time

from eval.common import arg_parser, card_from_item, items_from_args, run_async, save, start_run
from eval.stats import sign_test, wilson
from backend.generate import generate_listing
from backend.platforms import load_profiles
from backend.repair import repair_listing
from backend.review import review_listing


async def one(card, profile, max_repairs):
    f = await generate_listing(card, profile, seed=1)
    r = await review_listing(f, profile, card)
    t0 = time.time()
    rep = await repair_listing(card, profile, f, r, max_repairs=max_repairs)
    return {"first_must_fix": r["must_fix"], "final_must_fix": rep["report"]["must_fix"], "attempts": rep["attempts"],
            "status": rep["status"], "seconds": round(time.time() - t0, 2),
            "rounds": [{"attempt": x["attempt"], "must_fix": x["report"]["must_fix"]} for x in rep["rounds"]]}


def main():
    ap = arg_parser(__doc__)
    ap.add_argument("--max-repairs", type=int, default=3)
    args = ap.parse_args()
    items = items_from_args(args)
    profiles = load_profiles()
    out = start_run("retry", vars(args))
    rows = []
    for item in items:
        card = card_from_item(item)
        for pid in args.platforms.split(","):
            r0 = run_async(one(card, profiles[pid], 0))
            r3 = run_async(one(card, profiles[pid], args.max_repairs))
            rows.append({"item": item["item_id"], "platform": pid, "zero": r0, "max": r3})
    n = len(rows)
    ok0 = sum(r["zero"]["final_must_fix"] == 0 for r in rows)
    ok3 = sum(r["max"]["final_must_fix"] == 0 for r in rows)
    needed = [r for r in rows if r["max"]["first_must_fix"] > 0]
    summary = {
        "listings": n,
        "pass_rate_0_repairs": {"rate": ok0 / n if n else None, "ci": wilson(ok0, n)},
        f"pass_rate_max_{args.max_repairs}_repairs": {"rate": ok3 / n if n else None, "ci": wilson(ok3, n)},
        "listings_needing_repair": len(needed),
        "mean_attempts_when_needed": sum(r["max"]["attempts"] for r in needed) / len(needed) if needed else 0,
        "mean_repair_seconds_when_needed": sum(r["max"]["seconds"] for r in needed) / len(needed) if needed else 0,
        "manual_review_rate": sum(r["max"]["status"] == "needs_review" for r in rows) / n if n else None,
        "paired_sign_test_on_must_fix_count": sign_test([-r["zero"]["final_must_fix"] for r in rows],
                                                        [-r["max"]["final_must_fix"] for r in rows]),
    }
    save(out, rows, summary)


if __name__ == "__main__":
    main()
