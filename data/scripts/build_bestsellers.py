"""Offline step: find bestsellers and the attributes bestsellers mention most. The result is saved as JSON
and used as a reference for copy generation in week 2.

Usage:
    python data/scripts/build_bestsellers.py --category Appliances

Bestseller definition (a proxy): within one leaf category, top 5% by number of ratings AND average rating >= 4.3.
The number of ratings only approximates sales, and the data ends in 2023. State both limits in the report.

Common bestseller terms: compare title + features of bestsellers against other products and keep the
words and two-word phrases that bestsellers use clearly more often. Terms with digits (part numbers, sizes) and
brand names are dropped, and a term must appear in bestsellers of at least --min-brands different brands, so one
seller's boilerplate ("please check dimension") does not count.
"""
import argparse
import json
import re
from collections import Counter
from pathlib import Path

import pandas as pd

STOP = set("""a an and are as at be by for from in is it its of on or that the this to with you your our we will can not
all any has have more most no one only other so than up use used very 1 2 3 4 5 also about after again against allow
allows around because been before being below between both but did do does doing down during each either else ensure
even ever every few further get gets getting give go goes got had having here how however if into just keep let like
make makes making many may might much must need needs never new now off often once out over own per please put quite
really same see should since some still such sure take takes than that their them then there these they thing things
those through too under until upon via want was way were what when where whether which while who why within without
would yet great good best perfect add adds added providing provide provides get comes come""".split())
# seller boilerplate and policy words: not a style to copy (warranties and returns are claims anyway)
BOILERPLATE = set("""warranty warranties guarantee guaranteed satisfaction customer customers service returns return refund
money days year years sold separately ships shipping contact package packaging note instructions""".split())
UNITS = set("""inch inches in cm mm ft feet foot lb lbs pound pounds oz ounce ounces gallon gallons liter liters litre
dimensions dimension size sizes""".split())


def terms(text: str) -> set[str]:
    """Words and two-word phrases that appear in a text (counted once per product)."""
    words = [w for w in re.findall(r"[a-z][a-z0-9\-]+", text.lower()) if w not in STOP]
    return set(words) | {f"{a} {b}" for a, b in zip(words, words[1:])}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--category", default="Appliances")
    ap.add_argument("--min-group", type=int, default=100, help="only analyze leaf categories with at least this many products")
    ap.add_argument("--top-share", type=float, default=0.05)
    ap.add_argument("--min-rating", type=float, default=4.3)
    ap.add_argument("--min-brands", type=int, default=3)
    ap.add_argument("--dir", default="data/processed")
    ap.add_argument("--input", help="parquet file name in --dir (default meta_<category>.parquet)")
    args = ap.parse_args()

    df = pd.read_parquet(Path(args.dir) / (args.input or f"meta_{args.category}.parquet"))
    result = {}
    for leaf, group in df.groupby("leaf_category"):
        if len(group) < args.min_group:
            continue
        cutoff = group["rating_number"].quantile(1 - args.top_share)
        is_best = (group["rating_number"] >= cutoff) & (group["rating"] >= args.min_rating)
        best, rest = group[is_best], group[~is_best]
        if len(best) < 5:
            continue

        text = lambda r: r["title"] + " " + " ".join(r["features"])
        brand_of = lambda r: str(r.get("brand") or "").strip().lower()
        brand_words = {w for b in group.apply(brand_of, axis=1) for w in re.findall(r"[a-z][a-z0-9\-]+", b)}
        best_df = Counter(t for _, r in best.iterrows() for t in terms(text(r)))
        term_brands: dict[str, set] = {}
        for _, r in best.iterrows():
            for t in terms(text(r)):
                term_brands.setdefault(t, set()).add(brand_of(r) or r["asin"])
        rest_df = Counter(t for _, r in rest.iterrows() for t in terms(text(r)))

        scored = []
        for term, n in best_df.items():
            share_best = n / len(best)
            if share_best < 0.15:                       # mentioned by at least 15% of bestsellers
                continue
            if any(ch.isdigit() for ch in term) or any(w in brand_words for w in term.split()):
                continue                                # part numbers, sizes, brand names
            if any(w in BOILERPLATE or w in UNITS for w in term.split()):
                continue                                # seller boilerplate, policies, bare units
            if len(term_brands.get(term, ())) < args.min_brands:
                continue                                # one seller's boilerplate
            share_rest = (rest_df[term] + 1) / (len(rest) + 2)
            scored.append({"term": term, "bestseller_share": round(share_best, 3),
                           "other_share": round(share_rest, 3), "lift": round(share_best / share_rest, 2),
                           "n_brands": len(term_brands.get(term, ()))})
        scored.sort(key=lambda x: x["lift"], reverse=True)

        examples = best.sort_values("rating_number", ascending=False).head(100)   # pool for the closest examples
        result[leaf] = {
            "n_products": len(group),
            "n_bestsellers": len(best),
            "rating_number_cutoff": int(cutoff),
            "common_terms": scored[:20],
            "examples": [{"asin": r["asin"], "title": r["title"], "brand": r.get("brand"), "features": list(r["features"])[:5],
                          "rating": r["rating"], "rating_number": int(r["rating_number"])}
                         for _, r in examples.iterrows()],
        }

    out = Path(args.dir) / f"bestsellers_{args.category}.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Done: {len(result)} leaf categories -> {out}")
    for leaf, info in list(result.items())[:5]:
        print(f"  {leaf}: {info['n_bestsellers']} bestsellers; common terms: {', '.join(t['term'] for t in info['common_terms'][:6])}")


if __name__ == "__main__":
    main()
