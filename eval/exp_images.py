"""Image experiments.

Main image (per platform): background purity, fill ratio, size/aspect, rule pass rate.
Scene image: the three methods on the same products/prompts/seeds:
  img2img | controlnet | paste (ours: background only + original pixels pasted back)
  -> DINOv2/CLIP similarity of the product region, ΔE00, OCR text match (or not applicable), pass rate.
Generated images are saved under the run folder for the human preference test. With IMAGE_BACKEND=demo the
backgrounds are placeholders: use that only to test the script.
    IMAGE_BACKEND=diffusers DEVICE=mps python -m eval.exp_images --split test --limit 20
"""
import json
import statistics
import time
from pathlib import Path

from eval.common import ROOT, arg_parser, card_from_item, image_bytes, items_from_args, run_async, save, start_run
from eval.stats import bootstrap_ci, wilson
from backend import config, fidelity, images, scene
from backend.platforms import load_profiles


def main():
    ap = arg_parser(__doc__)
    ap.add_argument("--methods", default="img2img,controlnet,paste")
    ap.add_argument("--prompt", default="a softly lit kitchen counter, natural light, shallow depth of field",
                    help='"auto": one background prompt per product from its facts (scene.scene_prompts)')
    ap.add_argument("--prompts", help="JSON file {item_id: prompt}; products not in it use --prompt")
    ap.add_argument("--seeds", default="0")
    args = ap.parse_args()
    items = items_from_args(args)
    profiles = load_profiles()
    out = start_run("images", vars(args))
    (out / "scenes").mkdir(exist_ok=True)
    rows, missing = [], 0
    for item in items:
        data = image_bytes(item)
        if data is None:
            missing += 1
            continue
        row = {"item": item["item_id"], "main": {}, "scene": {}}
        for pid in args.platforms.split(","):
            rule = profiles[pid].main_image
            try:
                img, _, info = images.make_main_image(data, rule)
                chk = images.check_main_image(img, rule)
                row["main"][pid] = {"status": chk["status"], **chk["metrics"],
                                    "hard": [i["rule"] for i in chk["issues"] if i["level"] == "hard"]}
            except ValueError as e:
                row["main"][pid] = {"status": "error", "error": str(e)}
        fixed = json.loads(Path(args.prompts).read_text(encoding="utf-8")) if args.prompts else {}
        prompt = fixed.get(item["item_id"]) or (run_async(scene.scene_prompts(card_from_item(item), n=1))[0]
                                                 if args.prompt == "auto" else args.prompt)
        row["prompt"] = prompt
        for method in args.methods.split(","):
            for seed in map(int, args.seeds.split(",")):
                t0 = time.perf_counter()
                img, meta = scene.generate_scene(data, method, prompt, seed=seed)
                seconds = round(time.perf_counter() - t0, 1)
                print(f"  {item['item_id']} {method} seed {seed}: {seconds} s", flush=True)
                fid = fidelity.compare(meta.pop("_canvas"), img, meta.pop("_mask"))
                name = f"{item['item_id']}_{method}_{seed}.png"
                img.save(out / "scenes" / name)
                c = fid.get("checks", {})
                row["scene"][f"{method}:{seed}"] = {
                    "method": method, "file": name, "passed": fid.get("passed"), "seconds": seconds,
                    "similarity": c.get("similarity", {}).get("score"), "sim_backend": c.get("similarity", {}).get("backend"),
                    "delta_e": c.get("delta_e", {}).get("score"), "ocr": c.get("ocr", {}).get("score"),
                    "ocr_status": c.get("ocr", {}).get("status")}
        rows.append(row)
    summary = {"products": len(rows), "missing_images": missing, "image_backend": config.IMAGE_BACKEND, "main": {},
               "scene": {}}
    for pid in args.platforms.split(","):
        ok = sum(r["main"].get(pid, {}).get("status") == "green" for r in rows)
        summary["main"][pid] = {"pass_rate": wilson(ok, len(rows)), "passed": ok,
                                "fill_ratio": bootstrap_ci([r["main"][pid].get("fill_ratio", 0) for r in rows if pid in r["main"]])}
    for method in args.methods.split(","):
        recs = [v for r in rows for k, v in r["scene"].items() if v["method"] == method]
        ids = [r["item"] for r in rows for k, v in r["scene"].items() if v["method"] == method]
        ocr = [v["ocr"] for v in recs if v["ocr"] is not None]
        summary["scene"][method] = {
            "images": len(recs), "pass_rate": wilson(sum(bool(v["passed"]) for v in recs), len(recs)),
            "similarity": bootstrap_ci([v["similarity"] for v in recs], ids),
            "delta_e": bootstrap_ci([v["delta_e"] for v in recs], ids),
            "ocr_match": bootstrap_ci(ocr) if ocr else "not applicable / not checked",
            # the first image of a method also loads (and on first use downloads) the model: left out of the median
            "seconds_median_after_first": statistics.median([v["seconds"] for v in recs[1:]]) if len(recs) > 1 else None,
            "seconds_first": recs[0]["seconds"] if recs else None,
            "note": "paste: product pixels are copied back; high similarity is by construction. "
                    "Use the human preference test for edges, shadow and scene quality." if method == "paste" else None}
    save(out, rows, summary)


if __name__ == "__main__":
    main()
