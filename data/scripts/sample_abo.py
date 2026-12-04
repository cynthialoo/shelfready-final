"""Sample evaluation products from the ABO dataset: download their main images and save their
ground-truth attributes.

Usage:
    python data/scripts/sample_abo.py                                   # 30 products, small images (week 1)
    python data/scripts/sample_abo.py --n 100 --files 6 --per-type 4 --image-size original --out-dir data/eval/abo100
    then: python data/scripts/build_eval_set.py

What it does:
1. Downloads 2 listing metadata files (about 5 MB each) and the image index images.csv.gz (about 6 MB).
2. Keeps only products that have an English name, color, material, dimensions, weight and a main image.
3. Stratified sampling by product type (at most 3 per type), 30 in total. The random seed is fixed, so results are reproducible.
4. Downloads the 30 small main images one by one (no need for the 3 GB image archive).
"""
import argparse
import gzip
import json
import random
from pathlib import Path

import httpx
import pandas as pd

BASE = "https://amazon-berkeley-objects.s3.amazonaws.com"


def download(url: str, dest: Path) -> Path:
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        print(f"Downloading {url}")
        with httpx.stream("GET", url, timeout=120, follow_redirects=True) as r:
            r.raise_for_status()
            with open(dest, "wb") as f:
                for chunk in r.iter_bytes():
                    f.write(chunk)
    return dest


def english(values) -> str | None:
    """ABO attributes are multilingual lists; take the English one."""
    for v in values or []:
        if str(v.get("language_tag", "en_US")).startswith("en") and v.get("value"):
            return str(v["value"]).strip()
    return None


def dims(d) -> str | None:
    try:
        return " x ".join(f"{d[k]['value']:.1f}" for k in ("length", "width", "height")) + f" {d['length']['unit']}"
    except (KeyError, TypeError):
        return None


def parse(item: dict) -> dict | None:
    weight = (item.get("item_weight") or [{}])[0]
    row = {
        "item_id": item.get("item_id"),
        "product_type": (item.get("product_type") or [{}])[0].get("value"),
        "name": english(item.get("item_name")),
        "brand": english(item.get("brand")),
        "color": english(item.get("color")),
        "material": english(item.get("material")),
        "dimensions": dims(item.get("item_dimensions")),
        "weight": f"{weight['value']:.2f} {weight['unit']}" if weight.get("value") else None,
        "model": (item.get("model_number") or [{}])[0].get("value"),
        "bullets": [b["value"] for b in item.get("bullet_point") or [] if str(b.get("language_tag", "")).startswith("en")],
        "main_image_id": item.get("main_image_id"),
    }
    needed = ["item_id", "product_type", "name", "color", "material", "dimensions", "weight", "main_image_id"]
    return row if all(row[k] for k in needed) else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--files", type=int, default=2, help="how many listing files to read (16 exist, 0-f)")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--raw-dir", default="data/raw/abo")
    ap.add_argument("--out-dir", default="data/eval/abo30")
    ap.add_argument("--per-type", type=int, default=3, help="at most this many products per product type")
    ap.add_argument("--image-size", default="small", choices=["small", "original"],
                    help="small = max 256 px; original = full resolution (for material reading and image tests)")
    ap.add_argument("--types", default="", help="comma-separated product types to keep (e.g. to match the "
                                                "categories of the Amazon Reviews reference data)")
    ap.add_argument("--list-types", default="", help="only write the complete-attribute candidate pool and its "
                                                     "product-type counts to this JSON file, then stop (no sampling)")
    args = ap.parse_args()
    raw, out = Path(args.raw_dir), Path(args.out_dir)

    rows = []
    for i in "0123456789abcdef"[: args.files]:
        path = download(f"{BASE}/listings/metadata/listings_{i}.json.gz", raw / f"listings_{i}.json.gz")
        with gzip.open(path, "rt", encoding="utf-8") as f:
            for line in f:
                if row := parse(json.loads(line)):
                    rows.append(row)
    print(f"Products with complete attributes: {len(rows)}")

    images = pd.read_csv(download(f"{BASE}/images/metadata/images.csv.gz", raw / "images.csv.gz")).set_index("image_id")
    rows = [r for r in rows if r["main_image_id"] in images.index]
    if args.list_types:
        counts = pd.Series([r["product_type"] for r in rows]).value_counts()
        Path(args.list_types).parent.mkdir(parents=True, exist_ok=True)
        Path(args.list_types).write_text(json.dumps({"files": args.files, "complete_rows": len(rows),
                                                     "type_counts": counts.to_dict(), "rows": rows},
                                                    ensure_ascii=False), encoding="utf-8")
        print(f"{len(rows)} complete rows, {len(counts)} product types -> {args.list_types}")
        print(counts.head(40))
        return
    if args.types:
        keep = {t.strip().upper() for t in args.types.split(",")}
        rows = [r for r in rows if r["product_type"] in keep]

    # Stratified sampling: shuffle, take at most 3 per product type, until we have n
    random.Random(args.seed).shuffle(rows)
    picked, per_type = [], {}
    for r in rows:
        if per_type.get(r["product_type"], 0) < args.per_type:
            picked.append(r)
            per_type[r["product_type"]] = per_type.get(r["product_type"], 0) + 1
        if len(picked) == args.n:
            break

    for r in picked:
        rel = images.loc[r["main_image_id"], "path"]
        r["image_file"] = f"images/{r['item_id']}.jpg"
        try:
            download(f"{BASE}/images/{args.image_size}/{rel}", out / r["image_file"])
        except httpx.HTTPError as e:
            print(f"  could not download {r['item_id']} ({e}); trying the small image")
            download(f"{BASE}/images/small/{rel}", out / r["image_file"])
        r["image_size"] = args.image_size

    out.mkdir(parents=True, exist_ok=True)
    (out / "products.json").write_text(json.dumps(picked, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Done: {len(picked)} products, {len(per_type)} product types -> {out}/products.json")
    print(pd.Series([r["product_type"] for r in picked]).value_counts().head(10))


if __name__ == "__main__":
    main()
