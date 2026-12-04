"""Download product metadata for one Amazon Reviews 2023 category, keep the columns we need, save as parquet.

Usage (run from the repository root):
    python data/scripts/download_amazon_meta.py --category Appliances
    python data/scripts/download_amazon_meta.py --category Home_and_Kitchen --max-rows 150000

Notes:
- The file has one product per line as JSON (.jsonl). The script reads while downloading and stops after
  --max-rows lines, so large categories do not need the full multi-GB download. This takes products from
  the start of the file, which is not a random sample.
- Only products with a title and at least one feature are kept.
"""
import argparse
import json
from pathlib import Path

import httpx
import pandas as pd

URLS = [  # compressed copy first (about 5x smaller), then the uncompressed Hugging Face file
    "https://datarepo.eng.ucsd.edu/mcauley_group/data/amazon_2023/raw/meta_categories/meta_{category}.jsonl.gz",
    "https://huggingface.co/datasets/McAuley-Lab/Amazon-Reviews-2023/resolve/main/raw/meta_categories/meta_{category}.jsonl",
]


def clean(item: dict) -> dict | None:
    title = (item.get("title") or "").strip()
    features = [f.strip() for f in (item.get("features") or []) if f and f.strip()]
    if not title or not features:
        return None
    categories = item.get("categories") or []
    images = item.get("images") or []
    return {
        "asin": item.get("parent_asin"),
        "title": title,
        "brand": item.get("store"),
        "features": features,
        "description": " ".join(item.get("description") or [])[:800],
        "rating": item.get("average_rating"),
        "rating_number": item.get("rating_number") or 0,
        "price": str(item.get("price") or ""),
        "leaf_category": categories[-1] if categories else item.get("main_category"),
        "categories": categories,
        "details": json.dumps(item.get("details") or {}, ensure_ascii=False)[:600],
        "image_url": (images[0].get("large") or images[0].get("thumb")) if images else None,
    }


def stream_lines(url: str):
    """Lines of a remote .jsonl or .jsonl.gz file, read while downloading."""
    import zlib
    with httpx.stream("GET", url, follow_redirects=True, timeout=120) as resp:
        resp.raise_for_status()
        if url.endswith(".gz"):
            d, buf = zlib.decompressobj(16 + zlib.MAX_WBITS), b""
            for chunk in resp.iter_bytes():
                buf += d.decompress(chunk)
                *lines, buf = buf.split(b"\n")
                yield from (x.decode("utf-8", "replace") for x in lines)
            if buf:
                yield buf.decode("utf-8", "replace")
        else:
            yield from resp.iter_lines()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--category", default="Appliances")
    ap.add_argument("--max-rows", type=int, default=100_000, help="stop after reading this many lines")
    ap.add_argument("--per-leaf", type=int, default=0,
                    help="keep at most this many products per leaf category (0 = no cap), the best rated first")
    ap.add_argument("--min-ratings", type=int, default=0, help="skip products with fewer ratings while reading")
    ap.add_argument("--out-dir", default="data/processed")
    ap.add_argument("--leaves", default="", help="keep only these leaf categories (comma separated), all of them")
    ap.add_argument("--light", action="store_true", help="drop description and details (smaller, for bestsellers)")
    ap.add_argument("--out-suffix", default="", help="meta_<category><suffix>.parquet, so a filtered download does "
                                                     "not replace the reference data")
    args = ap.parse_args()
    keep_leaves = {x.strip() for x in args.leaves.split(",") if x.strip()}

    rows, seen, per_leaf = [], 0, {}
    for template in URLS:
        url = template.format(category=args.category)
        print(f"Downloading {url}", flush=True)
        try:
            for line in stream_lines(url):
                if not line:
                    continue
                seen += 1
                row = clean(json.loads(line))
                if row and keep_leaves and row["leaf_category"] not in keep_leaves:
                    row = None
                if row and args.light:
                    row["description"], row["details"] = "", ""
                if row and row["rating_number"] >= args.min_ratings:
                    leaf = row["leaf_category"]
                    if args.per_leaf:
                        per_leaf.setdefault(leaf, []).append(row)
                        if len(per_leaf[leaf]) > 2 * args.per_leaf:      # keep memory small: trim to the best rated
                            per_leaf[leaf] = sorted(per_leaf[leaf], key=lambda r: -r["rating_number"])[:args.per_leaf]
                    else:
                        rows.append(row)
                if seen % 50_000 == 0:
                    kept = sum(len(v) for v in per_leaf.values()) if args.per_leaf else len(rows)
                    print(f"  read {seen} lines, kept {kept} products", flush=True)
                if seen >= args.max_rows:
                    break
            break
        except (httpx.HTTPError, OSError) as e:
            if seen:
                print(f"  stopped early after {seen} lines: {e}", flush=True)
                break
            print(f"  failed: {e}; trying the next source", flush=True)
    if args.per_leaf:
        rows = [r for v in per_leaf.values() for r in sorted(v, key=lambda r: -r["rating_number"])[:args.per_leaf]]

    out = Path(args.out_dir) / f"meta_{args.category}{args.out_suffix}.parquet"
    out.parent.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(rows)
    df.to_parquet(out, index=False)
    print(f"Done: read {seen} lines, kept {len(df)} products in {df['leaf_category'].nunique()} leaf categories "
          f"-> {out} ({out.stat().st_size / 1e6:.1f} MB)")
    print(df["leaf_category"].value_counts().head(10))


if __name__ == "__main__":
    main()
