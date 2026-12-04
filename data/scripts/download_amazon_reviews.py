"""Download reviews for the products in a processed Amazon Reviews 2023 metadata file.

Only reviews of products that are in data/processed/meta_<Category>.parquet are kept, at most --per-product
per product, so the file stays small. Reads the category file as a stream and stops after --max-rows lines.
    python data/scripts/download_amazon_reviews.py --category Home_and_Kitchen --max-rows 3000000
"""
import argparse
import json
from collections import Counter
from pathlib import Path

import httpx
import pandas as pd

URL = "https://huggingface.co/datasets/McAuley-Lab/Amazon-Reviews-2023/resolve/main/raw/review_categories/{category}.jsonl"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--category", default="Appliances")
    ap.add_argument("--max-rows", type=int, default=2_000_000)
    ap.add_argument("--per-product", type=int, default=30)
    ap.add_argument("--dir", default="data/processed")
    args = ap.parse_args()
    meta = pd.read_parquet(Path(args.dir) / f"meta_{args.category}.parquet", columns=["asin"])
    wanted = set(meta["asin"])
    kept, per, seen = [], Counter(), 0
    url = URL.format(category=args.category)
    print(f"Downloading {url} (keeping reviews of {len(wanted)} products)")
    with httpx.stream("GET", url, follow_redirects=True, timeout=120) as resp:
        resp.raise_for_status()
        for line in resp.iter_lines():
            if not line:
                continue
            seen += 1
            r = json.loads(line)
            asin = r.get("parent_asin")
            if asin in wanted and per[asin] < args.per_product and r.get("text"):
                kept.append({"asin": asin, "rating": r.get("rating"), "text": (r.get("title", "") + ". " + r["text"])[:1000]})
                per[asin] += 1
            if seen % 200_000 == 0:
                print(f"  read {seen} lines, kept {len(kept)} reviews")
            if seen >= args.max_rows:
                break
    out = Path(args.dir) / f"reviews_{args.category}.jsonl"
    out.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in kept) + "\n")
    print(f"Done: {len(kept)} reviews for {len(per)} products -> {out}")


if __name__ == "__main__":
    main()
