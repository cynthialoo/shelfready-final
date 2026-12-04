"""Clean the ABO answer key and freeze the evaluation set (dev/test split).

Input:  data/eval/abo100/products.json  (from sample_abo.py)
Output: data/eval/abo100/eval_set.json  with, per product:
  answer_key     cleaned ground truth used as the seller-confirmed fact card
  photo_fields   which answers are visible in a photo (color, material, product type) -> scored for extraction
  seller_fields  sizes/weights: given to the system as seller input, never scored as "read from the photo"
  split          dev (used while tuning prompts/thresholds) or test (only for final numbers), stratified by type
  cleaning_log   every change made to the raw ABO values, so the cleaning can be reviewed
Cleaning rules (all logged): a colour value that is really a material ("Aluminum") moves to material if that is
empty, else is dropped; a material that is the brand name ("Stone" for "Stone & Beam") is dropped;
placeholder values are dropped; values are trimmed. Review the log and fix rows by hand where needed.

    python data/scripts/build_eval_set.py --in data/eval/abo100/products.json --dev-share 0.3
Rows that already carry "split" (dev/test) keep it; --dev-share only splits rows without one.
"""
import argparse
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.facts import clean_value  # noqa: E402
from backend.textutil import COLORS, MATERIALS, find_terms  # noqa: E402


def clean(r: dict) -> tuple[dict, list[str]]:
    log = []
    key = {"product_name": r.get("name"), "brand": r.get("brand"), "model": r.get("model"),
           "color": r.get("color"), "material": r.get("material"), "dimensions": r.get("dimensions"),
           "weight": r.get("weight"), "category": (r.get("product_type") or "").replace("_", " ").title()}
    for k, v in list(key.items()):
        c = clean_value(v)
        if c != v:
            log.append(f"{k}: {v!r} -> {c!r} (placeholder/whitespace)")
        key[k] = c
    for k in ("color", "material"):                     # ABO codes such as "spun_polyester", "faux_leather"
        v = key[k]
        if v and "_" in v and " " not in v:
            key[k] = v.replace("_", " ")
            log.append(f"{k}: {v!r} -> {key[k]!r} (code to words)")
    color, material, brand = key["color"], key["material"], key["brand"] or ""
    if color and not find_terms(color, COLORS) and find_terms(color, MATERIALS):
        if not material:
            key["material"] = color
            log.append(f"color {color!r} is a material -> moved to material")
        else:
            log.append(f"color {color!r} is a material -> dropped")
        key["color"] = None
    if material and brand and material.lower() in brand.lower() and not find_terms(material, MATERIALS):
        log.append(f"material {material!r} looks like part of the brand {brand!r} -> dropped")
        key["material"] = None
    elif material and material.lower() in brand.lower().split():
        log.append(f"material {material!r} is a word of the brand {brand!r} -> please verify by hand")
    return key, log


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--in", dest="inp", default="data/eval/abo100/products.json")
    ap.add_argument("--out", default=None)
    ap.add_argument("--dev-share", type=float, default=0.3)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    src = Path(args.inp)
    rows = json.loads(src.read_text())
    by_type = defaultdict(list)
    for r in rows:
        by_type[r["product_type"]].append(r)
    rng = random.Random(args.seed)
    items, dev_n = [], 0
    for t, group in sorted(by_type.items()):
        rng.shuffle(group)
        n_dev = round(len(group) * args.dev_share)
        for i, r in enumerate(group):
            key, log = clean(r)
            # a split fixed upstream (make_abo100.py: products already used for tuning are dev) wins
            split = r["split"] if r.get("split") in ("dev", "test") else ("dev" if i < n_dev else "test")
            dev_n += split == "dev"
            items.append({"item_id": r["item_id"], "product_type": t, "split": split, "image_file": r.get("image_file"),
                          "image_dir": str(src.parent), "image_size": r.get("image_size", "small"),
                          "answer_key": key, "photo_fields": ["color", "material", "category"],
                          "seller_fields": ["dimensions", "weight", "model", "brand"],
                          "real_listing": {"title": r.get("name"), "bullets": r.get("bullets", [])},
                          "cleaning_log": log})
    out = Path(args.out or src.parent / "eval_set.json")
    out.write_text(json.dumps({"source": str(src), "seed": args.seed, "dev_share": args.dev_share,
                               "items": items}, indent=2, ensure_ascii=False))
    changed = sum(bool(i["cleaning_log"]) for i in items)
    print(f"{len(items)} items ({dev_n} dev, {len(items) - dev_n} test), {len(by_type)} product types; "
          f"{changed} items changed by cleaning -> {out}")


if __name__ == "__main__":
    main()
