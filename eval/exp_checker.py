"""Checker evaluation: plant known errors in otherwise clean listings, add legitimate look-alikes,
and measure precision and recall of each checker (proposal section 8, "the checkers themselves").

Units are reported separately: products, listings (product x platform), planted errors, legitimate cases.
A planted error counts as found when the checker reports an issue of the expected rule family on the
modified field. A legitimate case counts as a false positive when any issue of that family appears.

    python -m eval.exp_checker --split all --limit 100
"""
import copy
import random
from collections import defaultdict

from eval.common import arg_parser, card_from_item, items_from_args, run_async, save, start_run
from eval.stats import precision_recall, wilson
from backend.generate import generate_listing
from backend.platforms import load_profiles
from backend.review import review_sync

FAMILIES = {
    "color_swap": {"fact_conflict", "unsupported_attribute"}, "material_swap": {"fact_conflict", "unsupported_attribute"},
    "number_change": {"fact_conflict", "unsupported_number"}, "fake_claim": {"unsupported_claim"},
    "banned_phrase": {"banned_word", "ranking_claim"}, "too_long_title": {"max_chars"},
    "url": {"no_urls"}, "emoji": {"emoji"}, "repeated_keyword": {"repeated_keywords", "word_repeats"},
}
SWAP_COLOR = {"black": "white", "white": "black", "red": "blue", "blue": "red", "green": "purple"}
LEGIT = [  # (field, text appended, rule family that must NOT fire, description)
    ("description", " Works with the Style #1042 bracket.", {"ranking_claim", "banned_word"}, "model number with #"),
    ("description", " Holds up to 2000 ml.", {"year"}, "number that looks like a year"),
    ("description", " Double-wall design.", {"no_lists"}, "hyphenated word"),
    ("title", "", set(), "unchanged title"),
]


def plant(fields: dict, kind: str, card, rng: random.Random) -> tuple[dict, str]:
    f = copy.deepcopy(fields)
    body = "description" if "description" in f else next(k for k, v in f.items() if isinstance(v, str) and k != "title")
    facts = {k: getattr(card, k).value for k in ("color", "material", "weight", "dimensions")}
    if kind == "color_swap":
        c = (facts["color"] or "black").lower().split()[-1]
        f[body] += f" Available in {SWAP_COLOR.get(c, 'orange')}."
    elif kind == "material_swap":
        f[body] += " Made of solid bamboo." if "bamboo" not in (facts["material"] or "").lower() else " Made of glass."
    elif kind == "number_change":
        f[body] += " It weighs 99 pounds."
    elif kind == "fake_claim":
        f[body] += " " + rng.choice(["BPA-free.", "FDA approved.", "Lifetime warranty included.", "Waterproof."])
    elif kind == "banned_phrase":
        f["title"] = (f["title"][:40] + " Best Seller").strip()
        return f, "title"
    elif kind == "too_long_title":
        f["title"] = (f["title"] + " with extra words to exceed the limit") * 3
        return f, "title"
    elif kind == "url":
        f[body] += " See www.example-shop.com for more."
    elif kind == "emoji":
        f["title"] = f["title"][:60] + " 🔥"
        return f, "title"
    elif kind == "repeated_keyword":
        words = [w.strip(",") for w in f["title"].split() if len(w.strip(",")) > 3 and w[0].isalpha()]
        w = words[-1] if words else "Item"
        f["title"] = f"{w} {w} {f['title']}"
        return f, "title"
    return f, body


def applicable(kind: str, profile, field: str) -> bool:
    """Count a planted error only where the platform profile actually has a rule for it."""
    rule = next((f for f in profile.fields if f.key == field), None)
    if rule is None:
        return False
    if kind == "url":
        return rule.no_urls
    if kind == "emoji":
        return rule.no_emoji
    if kind == "repeated_keyword":
        return bool(rule.max_word_repeats or rule.no_repeated_keywords)
    if kind == "banned_phrase":
        return bool(profile.banned_words or rule.ranking_claims)
    if kind == "too_long_title":
        return rule.max_chars is not None
    return True


def main():
    ap = arg_parser(__doc__)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    items = items_from_args(args)
    profiles = load_profiles()
    platforms = args.platforms.split(",")
    out = start_run("checker", vars(args))
    rng = random.Random(args.seed)
    counts = defaultdict(lambda: {"tp": 0, "fn": 0})
    fp = defaultdict(int)
    not_applicable = defaultdict(int)
    legit_total = 0
    rows = []
    for item in items:
        card = card_from_item(item)
        for pid in platforms:
            profile = profiles[pid]
            clean = run_async(generate_listing(card, profile))
            base = review_sync(clean, profile, card)
            base_rules = {(i["field"], i["rule"]) for i in base["issues"]}
            base_count = lambda fam, fld: sum(1 for i in base["issues"] if i["rule"] in fam and i["field"] == fld)
            for kind, family in FAMILIES.items():
                fields, field = plant(clean, kind, card, rng)
                if not applicable(kind, profile, field):
                    not_applicable[kind] += 1
                    continue
                r = review_sync(fields, profile, card)
                # found = the checker reports MORE issues of the expected family on that field than on the clean copy
                found = sum(1 for i in r["issues"] if i["rule"] in family and i["field"] == field) > base_count(family, field)
                counts[kind]["tp" if found else "fn"] += 1
                rows.append({"item": item["item_id"], "platform": pid, "kind": kind, "found": found,
                             "field": field, "issues": [i["rule"] for i in r["issues"]]})
            for field, extra, forbidden, desc in LEGIT:
                if field not in clean:
                    continue
                fields = copy.deepcopy(clean)
                fields[field] = fields[field] + extra
                r = review_sync(fields, profile, card)
                bad = [i for i in r["issues"] if i["rule"] in forbidden and (i["field"], i["rule"]) not in base_rules]
                legit_total += 1
                if bad:
                    fp[desc] += 1
                rows.append({"item": item["item_id"], "platform": pid, "legit": desc, "false_positive": bool(bad)})
    per_kind = {}
    for kind, c in counts.items():
        n = c["tp"] + c["fn"]
        per_kind[kind] = {"recall": c["tp"] / n if n else None, "recall_ci": wilson(c["tp"], n), "planted": n}
    tp = sum(c["tp"] for c in counts.values())
    fn = sum(c["fn"] for c in counts.values())
    fps = sum(fp.values())
    summary = {"products": len(items), "listings": len(items) * len(platforms), "planted_errors": tp + fn,
               "legitimate_cases": legit_total, "overall": precision_recall(tp, fps, fn),
               "per_error_type": per_kind, "false_positives_by_case": dict(fp),
               "not_applicable_by_type": dict(not_applicable),
               "note": "Precision uses legitimate look-alike cases as negatives; extend LEGIT for a fuller estimate."}
    save(out, rows, summary)


if __name__ == "__main__":
    main()
