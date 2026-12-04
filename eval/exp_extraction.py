"""Fact-card extraction from photos: accuracy of the photo fields against the cleaned answer key.

Only photo-visible fields are scored (product type, color, material). Sizes and weights are seller inputs
and are not extracted from photos by design. "Empty" (the model abstained) is counted separately from wrong.
Use --image-dir to compare small (256 px) and large images of the same products.
    python -m eval.exp_extraction --split test --limit 30
"""
from eval.common import ROOT, arg_parser, image_bytes, items_from_args, run_async, save, start_run
from eval.stats import wilson
from backend.facts import extract_fact_card
from backend.factcheck import _colors_of, _materials_of
from backend.textutil import tokens


def judge(field: str, truth, pred) -> str:
    if not pred:
        return "empty"
    if not truth:
        return "no_truth"
    if field == "color":
        t, p = _colors_of(truth), _colors_of(pred)
        return "right" if t and p and t & p else "wrong" if t and p else "unscorable"
    if field == "material":
        t, p = _materials_of(truth), _materials_of(pred)
        return "right" if t and p and t & p else "wrong" if t and p else "unscorable"
    return "right" if set(tokens(truth)) & set(tokens(pred)) else "wrong"


def main():
    ap = arg_parser(__doc__)
    ap.add_argument("--image-dir", default=None, help="override the folder the images are read from")
    args = ap.parse_args()
    items = items_from_args(args)
    out = start_run("extraction", vars(args))
    rows = []
    for item in items:
        if args.image_dir:
            item = {**item, "image_dir": args.image_dir}
        data = image_bytes(item)
        if data is None:
            continue
        card = run_async(extract_fact_card([data], "", item["answer_key"].get("brand") or "", ""))
        k = item["answer_key"]
        res = {f: judge(f, k.get(f if f != "product_type" else "category"),
                        getattr(card, f if f != "product_type" else "product_name").value)
               for f in ("color", "material", "product_type")}
        rows.append({"item": item["item_id"], "result": res, "pred": card.model_dump(),
                     "invented_seller_fields": [f for f in ("dimensions", "weight", "capacity") if getattr(card, f).value]})
    summary = {"products": len(rows)}
    for f in ("color", "material", "product_type"):
        vals = [r["result"][f] for r in rows]
        scored = [v for v in vals if v in ("right", "wrong")]
        summary[f] = {"accuracy_on_scored": wilson(sum(v == "right" for v in scored), len(scored)),
                      "right": vals.count("right"), "wrong": vals.count("wrong"), "empty": vals.count("empty"),
                      "unscorable": vals.count("unscorable")}
    summary["products_with_invented_sizes"] = sum(bool(r["invented_seller_fields"]) for r in rows)
    save(out, rows, summary)


if __name__ == "__main__":
    main()
