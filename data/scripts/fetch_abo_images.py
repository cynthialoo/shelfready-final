"""Download the main images of the products already in an evaluation set (products.json), without sampling again.

    python data/scripts/fetch_abo_images.py --set data/eval/abo30 --size original

Uses the ABO image index (images.csv.gz, about 6 MB) to find each main_image_id; images go to <set>/images/.
"""
import argparse
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sample_abo import BASE, download  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", default="data/eval/abo30")
    ap.add_argument("--raw-dir", default="data/raw/abo")
    ap.add_argument("--size", default="original", choices=["small", "original"])
    args = ap.parse_args()
    out = Path(args.set)
    items = json.loads((out / "products.json").read_text(encoding="utf-8"))
    items = items["items"] if isinstance(items, dict) else items
    index = pd.read_csv(download(f"{BASE}/images/metadata/images.csv.gz", Path(args.raw_dir) / "images.csv.gz"))
    index = index.set_index("image_id")
    ok = 0
    for it in items:
        image_id, dest = it.get("main_image_id"), out / (it.get("image_file") or f"images/{it['item_id']}.jpg")
        if image_id not in index.index:
            print(f"  {it['item_id']}: image {image_id} not in the index")
            continue
        try:
            download(f"{BASE}/images/{args.size}/{index.loc[image_id, 'path']}", dest)
            ok += 1
        except Exception as e:  # noqa: BLE001
            print(f"  {it['item_id']}: {e}")
    print(f"Done: {ok}/{len(items)} images in {out / 'images'}")


if __name__ == "__main__":
    main()
