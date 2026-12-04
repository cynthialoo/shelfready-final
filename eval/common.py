"""Shared helpers for the evaluation scripts (run from the repository root, e.g. python -m eval.exp_copy).

Every run writes eval/results/<experiment>_<timestamp>/ with:
  run.json      code version, mode, models, prompt version, settings, data source, sample counts
  results.json  per-item raw results (inputs, outputs, checks)
  summary.json  the metrics with sample sizes and intervals
Synthetic or demo runs are labelled in run.json ("demo_or_synthetic": true) and must not be reported as results.
"""
import asyncio
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend import config, reference  # noqa: E402
from backend.facts import ALL_FIELDS, FactCard, FactValue, FeatureItem  # noqa: E402

RESULTS = ROOT / "eval" / "results"


def git_commit() -> Optional[str]:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, stderr=subprocess.DEVNULL).decode().strip()
    except Exception:
        return None


def start_run(name: str, settings: dict) -> Path:
    out = RESULTS / f"{name}_{time.strftime('%Y%m%d-%H%M%S')}"
    out.mkdir(parents=True, exist_ok=True)
    meta = {
        "experiment": name, "started": time.strftime("%Y-%m-%dT%H:%M:%S"), "commit": git_commit(),
        "mode": config.MODE, "image_backend": config.IMAGE_BACKEND,
        "models": {"vision": config.VISION_MODEL, "text": config.TEXT_MODEL, "judge": config.JUDGE_MODEL,
                   "shopper_dev": config.SHOPPER_DEV_MODELS, "shopper_holdout": config.SHOPPER_HOLDOUT_MODEL,
                   "embed": config.EMBED_MODEL},
        "max_repairs": config.MAX_REPAIRS, "reference_data": reference.dataset()["source"],
        "demo_or_synthetic": config.MODE == "demo" or reference.dataset()["synthetic"],
        "settings": settings, "python": sys.version.split()[0],
    }
    (out / "run.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    print(f"[{name}] writing to {out}")
    if meta["demo_or_synthetic"]:
        print(f"[{name}] NOTE: demo mode or synthetic reference data. Use only to test the script.")
    return out


def save(out: Path, results, summary: dict) -> None:
    (out / "results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False, default=str))
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False, default=str))
    print(json.dumps(summary, indent=2, ensure_ascii=False, default=str)[:3000])


def load_eval_set(path: Optional[str] = None, split: Optional[str] = None, limit: Optional[int] = None) -> list[dict]:
    """eval_set.json from data/scripts/build_eval_set.py; falls back to the 30-item abo30 products.json."""
    candidates = [Path(path)] if path else [ROOT / "data/eval/abo100/eval_set.json", ROOT / "data/eval/abo30/products.json"]
    for p in candidates:
        if p.exists():
            items = json.loads(p.read_text())
            if isinstance(items, dict):
                items = items["items"]
            items = [i if "answer_key" in i else legacy_item(i) for i in items]
            if split:
                items = [i for i in items if i.get("split") == split]
            print(f"eval set: {p} ({len(items)} items{', split ' + split if split else ''})")
            return items[:limit] if limit else items
    raise FileNotFoundError("No evaluation set. Run data/scripts/sample_abo.py and data/scripts/build_eval_set.py.")


def legacy_item(r: dict) -> dict:
    """abo30 products.json row -> eval item (no cleaning; for smoke tests)."""
    return {"item_id": r["item_id"], "product_type": r["product_type"], "split": "test",
            "image_file": r.get("image_file"), "image_dir": "data/eval/abo30",
            "answer_key": {"product_name": r["name"], "brand": r.get("brand"), "color": r.get("color"),
                           "material": r.get("material"), "dimensions": r.get("dimensions"), "weight": r.get("weight"),
                           "model": r.get("model"), "category": r.get("product_type", "").replace("_", " ").title()},
            "real_listing": {"title": r["name"], "bullets": r.get("bullets", [])}}


def card_from_item(item: dict, features: bool = False, max_features: int = 5) -> FactCard:
    """The seller-confirmed fact card for an eval item (answer key = what the seller confirmed).
    features=True adds the first max_features original bullets as seller-confirmed selling points."""
    k = item["answer_key"]
    card = FactCard()
    for key, value in k.items():
        if value and hasattr(card, key) and key != "key_features":
            setattr(card, key, FactValue(value=str(value), source="seller", confirmed=True))
    if features:
        card.key_features = [FeatureItem(text=b, source="seller", confirmed=True)
                             for b in item.get("real_listing", {}).get("bullets", [])[:max_features] if b]
    return card


FACT_LEVELS = {"L0": None, "L1": 0, "L2": 2, "L3": 5}     # number of original bullets added to the current card
L0_KEEP = {"product_name", "category"}
L0_SPEC_ORDER = ["dimensions", "material", "color", "weight"]


_RESTATE_LABEL = re.compile(r"\s*(product\s+)?(colou?r|size|dimensions?|material|brand|weight|model)\b[^:]{0,20}:", re.I)


def restating_bullets(item: dict, level: str) -> list[str]:
    """Original bullets used at this level that restate (sometimes contradict) an attribute the card already has:
    a "Size:/Colour:/Material:/Brand:" label, or two or more of the numbers of the dimensions. They are NOT
    removed (a real seller repeats specs too); experiments record them so results can be read with and without
    these products."""
    n = FACT_LEVELS[level] or 0
    dims = {float(x) for x in re.findall(r"\d+(?:\.\d+)?", str(item["answer_key"].get("dimensions") or ""))}
    out = []
    for b in [b for b in item.get("real_listing", {}).get("bullets", []) if b][:n]:
        nums = {float(x) for x in re.findall(r"\d+(?:\.\d+)?", b)}
        if _RESTATE_LABEL.match(b) or len(dims & nums) >= 2:
            out.append(b)
    return out


def card_at_level(item: dict, level: str) -> FactCard:
    """Fact card with less or more information than the current evaluation card (fact-count curve, 11/25).
    L0  product name + category + the first available of dimensions, material, color, weight
    L1  the current evaluation card (attributes only; identical to card_from_item(item))
    L2  L1 + the first 2 original bullets      L3  L1 + the first 5 original bullets
    Bullets are taken in the original order and count as facts the seller confirmed."""
    n = FACT_LEVELS[level]
    if n is None:
        card = card_from_item(item)
        spec = next((k for k in L0_SPEC_ORDER if getattr(card, k).value), None)
        for k in ALL_FIELDS:
            if k not in L0_KEEP and k != spec:
                setattr(card, k, FactValue())
        return card
    return card_from_item(item, features=n > 0, max_features=n)


def image_bytes(item: dict) -> Optional[bytes]:
    if not item.get("image_file"):
        return None
    p = ROOT / item.get("image_dir", "data/eval/abo100") / item["image_file"]
    return p.read_bytes() if p.exists() else None


def run_async(coro):
    return asyncio.run(coro)


def arg_parser(description: str):
    import argparse
    ap = argparse.ArgumentParser(description=description)
    ap.add_argument("--eval-set", default=None, help="path to eval_set.json (default: data/eval/abo100)")
    ap.add_argument("--split", default="test", help="dev | test | all")
    ap.add_argument("--items", default=None, help="comma-separated item ids (overrides --split/--limit)")
    ap.add_argument("--limit", type=int, default=None, help="use only the first N items (pre-registered subset)")
    ap.add_argument("--platforms", default="amazon,walmart,custom_shop")
    return ap


def items_from_args(args) -> list[dict]:
    items = load_eval_set(args.eval_set, None if args.split == "all" else args.split, args.limit
                          if not getattr(args, "items", None) else None)
    if getattr(args, "items", None):                   # --items B07...,B08...: exactly these products, in this order
        want = [x.strip() for x in args.items.split(",") if x.strip()]
        by_id = {i["item_id"]: i for i in items}
        items = [by_id[w] for w in want if w in by_id]
    return items


os.environ.setdefault("PYTHONHASHSEED", "0")
