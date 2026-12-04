"""Formal evaluation set abo100: 22 dev products (the Home & Kitchen products of abo30, already used for tuning)
+ 78 new test products sampled from all 16 ABO listing files.

Step 1 (select, no network):
    python data/scripts/make_abo100.py select --candidates data/raw/abo/candidates_16files.json
  writes data/eval/abo100/selection.json. Test products: Home & Kitchen product types only (ALLOW; lamps and light
  fixtures are left out because the Home_and_Kitchen reference data has no lighting leaves), complete attributes,
  not in abo30, at most --per-type per type, shuffled with a fixed seed.
Step 2 (download, needs the ABO bucket):
    python data/scripts/make_abo100.py download
  downloads the ORIGINAL-size main image of all 100 products (dev ones too, so dev and test images match) and writes
  data/eval/abo100/products.json. Then:
    python data/scripts/build_eval_set.py --in data/eval/abo100/products.json   (keeps the dev/test split)
"""
import argparse
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data/eval/abo100"
DEV_IDS = ["B07RQMRZH6", "B073P17SZZ", "B073P5124R", "B073P648NH", "B07B4MD55M", "B07B3XXD3P", "B07HZ782JC",
           "B07HPQ7HB5", "B07B4GXZNW", "B0744P71Y9", "B07B4SC7VT", "B07LC8L9V5", "B07B4WGHF2", "B0719STLRW",
           "B084T7TZDG", "B08F2G7JMZ", "B07DBB1NJ1", "B08GL2HM1Z", "B07FFQMLK9", "B07SX8KYL3", "B07B7B21QY",
           "B07BG61THW"]
ALLOW = """CHAIR SOFA HOME_FURNITURE_AND_DECOR RUG TABLE WALL_ART HOME_BED_AND_BATH HOME HEADBOARD BED PLANTER OTTOMAN
STOOL_SEATING FURNITURE DESK PILLOW CABINET KITCHEN FLAT_SHEET SHELF HOME_MIRROR FURNITURE_COVER DRESSER DRINKING_CUP
BEAN_BAG_CHAIR BED_FRAME SAUTE_FRY_PAN BENCH CLOCK JAR STORAGE_BOX CLOTHES_RACK STORAGE_HOOK FLATWARE BASKET
DISHWARE_PLACE_SETTING CURTAIN DUTCH_OVENS TOWEL_HOLDER STORAGE_BAG PLACEMAT VASE TOILET_PAPER_HOLDER CANDLE_HOLDER
TRASH_CAN POT_HOLDER DISHWARE_BOWL DISHWARE_PLATE DRYING_RACK KITCHEN_KNIFE BAKING_PAN CANDLE LAUNDRY_HAMPER""".split()


def select(args):
    cands = json.loads(Path(args.candidates).read_text())["rows"]
    abo30 = {r["item_id"]: r for r in json.loads((ROOT / "data/eval/abo30/products.json").read_text())}
    dev = [{**abo30[i], "split": "dev"} for i in DEV_IDS]
    # renewed (refurbished) listings and "others" as the material are not usable as a seller's fact card
    pool = [r for r in cands if r["product_type"] in ALLOW and r["item_id"] not in abo30
            and "renewed" not in r["name"].lower() and r["material"].strip().lower() not in ("others", "other")]
    seen, uniq = set(), []
    for r in pool:                                       # the same item can appear in two listing files
        if r["item_id"] not in seen:
            seen.add(r["item_id"])
            uniq.append(r)
    random.Random(args.seed).shuffle(uniq)
    picked, per_type, names = [], {}, set()
    for r in uniq:
        key = " ".join(r["name"].lower().split()[:5])     # skip colour/size variants of a picked product
        if per_type.get(r["product_type"], 0) >= args.per_type or key in names:
            continue
        picked.append({**r, "split": "test"})
        per_type[r["product_type"]] = per_type.get(r["product_type"], 0) + 1
        names.add(key)
        if len(picked) == args.n_test:
            break
    OUT.mkdir(parents=True, exist_ok=True)
    meta = {"seed": args.seed, "per_type": args.per_type, "candidates": args.candidates, "allow": ALLOW,
            "dev": len(dev), "test": len(picked), "test_types": per_type}
    (OUT / "selection.json").write_text(json.dumps({"meta": meta, "rows": dev + picked}, indent=2, ensure_ascii=False))
    print(f"{len(dev)} dev + {len(picked)} test products, {len(per_type)} test product types -> {OUT}/selection.json")


def download(args):
    import pandas as pd
    sys.path.insert(0, str(ROOT / "data/scripts"))
    from sample_abo import BASE, download as fetch
    rows = json.loads((OUT / "selection.json").read_text())["rows"]
    images = pd.read_csv(fetch(f"{BASE}/images/metadata/images.csv.gz", ROOT / "data/raw/abo/images.csv.gz")
                         ).set_index("image_id")
    kept = []
    for r in rows:
        if r["main_image_id"] not in images.index:
            print(f"  no image index entry for {r['item_id']}, skipped")
            continue
        rel = images.loc[r["main_image_id"], "path"]
        r["image_file"] = f"images/{r['item_id']}.jpg"
        try:
            fetch(f"{BASE}/images/original/{rel}", OUT / r["image_file"])
            r["image_size"] = "original"
        except Exception as e:                            # noqa: BLE001
            print(f"  original image failed for {r['item_id']} ({e}); small image instead")
            fetch(f"{BASE}/images/small/{rel}", OUT / r["image_file"])
            r["image_size"] = "small"
        kept.append(r)
    (OUT / "products.json").write_text(json.dumps(kept, indent=2, ensure_ascii=False))
    print(f"{len(kept)} products with images -> {OUT}/products.json")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("step", choices=["select", "download"])
    ap.add_argument("--candidates", default="data/raw/abo/candidates_16files.json")
    ap.add_argument("--n-test", type=int, default=78)
    ap.add_argument("--per-type", type=int, default=3)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    select(args) if args.step == "select" else download(args)


if __name__ == "__main__":
    main()
