"""Copy experiment (proposal section 8): three arms with the same model and inputs.

  zero_shot   generic prompt with the seller's text only (no fact card, rules or examples)
  facts_norag confirmed fact card + platform profile, no bestseller references, no checks (opt-in: shows what the
              bestseller references add; compare with facts_rag)
  facts_rag   confirmed fact card + platform profile + RAG examples, no checks
  full        facts_rag + checks + repair (first generation + at most MAX_REPAIRS attempts)
Also reports first-round pass rate per platform (target >= 90%) and cross-platform consistency.

Metrics (unit: listing = product x platform, unless noted):
  rule_pass        no hard platform-rule violation
  must_fix_free    no must-fix problem (rules + facts)
  unsupported_rate unsupported statements / statements checked (statement = field or list item with a finding
                   or a fact reference); also exported for a human audit sample (audit.csv)
  attribute_accuracy  attribute mentions that agree with the fact card / attribute mentions found
    python -m eval.exp_copy --split test
"""
import csv
import time

from eval.common import arg_parser, card_from_item, items_from_args, run_async, save, start_run
from eval.stats import bootstrap_ci, wilson
from backend import config
from backend.factcheck import consistency
from backend.generate import generate_listing, generate_zero_shot
from backend.platforms import load_profiles
from backend.repair import repair_listing
from backend.review import MUST_FIX_FACT_RULES, review_listing

UNSUPPORTED = {"unsupported_number", "unsupported_attribute", "unsupported_claim", "judge_unsupported"}


def seller_text(item: dict) -> str:
    k = item["answer_key"]
    return ", ".join(f"{a}: {b}" for a, b in k.items() if b)


def metrics(fields: dict, report: dict) -> dict:
    issues = report["issues"]
    statements = max(1, len(report.get("fact_refs", {})))
    conflicts = sum(1 for i in issues if i["rule"] == "fact_conflict")
    mentions = conflicts + sum(1 for refs in report.get("fact_refs", {}).values() for _ in refs)
    return {"rule_pass": not any(i["level"] == "hard" and i.get("category") == "compliance" for i in issues),
            "must_fix_free": report["must_fix"] == 0,
            "unsupported": sum(1 for i in issues if i["rule"] in UNSUPPORTED), "statements": statements,
            "attribute_mentions": mentions, "attribute_conflicts": conflicts, "score": report["score"]}


async def run_item(item, profiles, platforms, arms):
    card = card_from_item(item)
    out = {}
    for pid in platforms:
        profile = profiles[pid]
        res = {}
        t0 = time.time()
        if "zero_shot" in arms and config.MODE != "demo":
            f = await generate_zero_shot(seller_text(item), profile, seed=1)
            res["zero_shot"] = {"fields": f, **metrics(f, await review_listing(f, profile, card))}
        if "facts_norag" in arms:
            t2 = time.time()
            f0 = await generate_listing(card, profile, seed=1, use_rag=False)
            res["facts_norag"] = {"fields": f0, **metrics(f0, await review_listing(f0, profile, card)),
                                  "seconds": round(time.time() - t2, 2)}
        f = await generate_listing(card, profile, seed=1)
        r = await review_listing(f, profile, card)
        res["facts_rag"] = {"fields": f, **metrics(f, r), "seconds": round(time.time() - t0, 2)}
        if "full" in arms:
            t1 = time.time()
            rep = await repair_listing(card, profile, f, r) if r["must_fix"] else {"fields": f, "report": r, "attempts": 0,
                                                                                 "status": "passed"}
            res["full"] = {"fields": rep["fields"], **metrics(rep["fields"], rep["report"]), "attempts": rep["attempts"],
                           "status": rep["status"], "seconds": round(time.time() - t1, 2)}
        out[pid] = res
    for arm in arms:
        listings = {pid: out[pid][arm]["fields"] for pid in platforms if arm in out[pid]}
        out.setdefault("_consistency", {})[arm] = len(consistency(listings)) == 0 if len(listings) > 1 else None
    return out


def main():
    ap = arg_parser(__doc__)
    ap.add_argument("--arms", default="zero_shot,facts_rag,full")
    args = ap.parse_args()
    items = items_from_args(args)
    profiles = load_profiles()
    platforms = args.platforms.split(",")
    arms = args.arms.split(",")
    out = start_run("copy", vars(args))
    rows, failed = [], []
    for n, item in enumerate(items, 1):
        print(f"  {n}/{len(items)} {item['item_id']}")
        try:
            rows.append({"item": item["item_id"], "result": run_async(run_item(item, profiles, platforms, arms))})
        except Exception as e:                       # one bad model answer must not lose the whole run
            print(f"  {item['item_id']} failed: {e!r}"[:300])
            failed.append({"item": item["item_id"], "error": repr(e)[:300]})
    summary = {"products": len(rows), "failed_products": failed, "platforms": platforms,
               "note": "zero_shot is skipped in demo mode (no model)." if config.MODE == "demo" else None}
    audit = []
    for arm in arms:
        recs = [(r["item"], pid, r["result"][pid][arm]) for r in rows for pid in platforms if arm in r["result"][pid]]
        if not recs:
            continue
        groups = [i for i, _, _ in recs]
        s = {"listings": len(recs)}
        for key in ("rule_pass", "must_fix_free"):
            k = sum(m[key] for _, _, m in recs)
            s[key] = {"rate": k / len(recs), "ci": wilson(k, len(recs))}
        s["unsupported_rate"] = sum(m["unsupported"] for _, _, m in recs) / max(1, sum(m["statements"] for _, _, m in recs))
        mentions = sum(m["attribute_mentions"] for _, _, m in recs)
        s["attribute_accuracy"] = 1 - sum(m["attribute_conflicts"] for _, _, m in recs) / mentions if mentions else None
        s["score"] = bootstrap_ci([m["score"] for _, _, m in recs], groups)
        s["per_platform_rule_pass"] = {pid: sum(m["rule_pass"] for _, p, m in recs if p == pid) /
                                       max(1, sum(1 for _, p, _ in recs if p == pid)) for pid in platforms}
        cons = [r["result"]["_consistency"].get(arm) for r in rows if r["result"]["_consistency"].get(arm) is not None]
        s["cross_platform_consistent"] = sum(cons) / len(cons) if cons else None
        if arm == "full":
            s["mean_repair_attempts"] = sum(m.get("attempts", 0) for _, _, m in recs) / len(recs)
            s["needs_manual_review"] = sum(m.get("status") == "needs_review" for _, _, m in recs) / len(recs)
        summary[arm] = s
        for item_id, pid, m in recs[:: max(1, len(recs) // 40)]:      # ~40 listings per arm for the human audit
            audit.append({"arm": arm, "item": item_id, "platform": pid,
                          "text": " | ".join(v if isinstance(v, str) else " / ".join(v) for v in m["fields"].values()),
                          "human_unsupported_statements": "", "human_attribute_errors": ""})
    save(out, rows, summary)
    with open(out / "audit.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(audit[0]) if audit else ["arm"])
        w.writeheader()
        w.writerows(audit)
    print(f"Human audit sample: {out / 'audit.csv'}")


if __name__ == "__main__":
    main()
