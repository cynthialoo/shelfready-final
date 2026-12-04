"""Build the reference data the app and the experiments use (RAG examples, AI shopper candidates and
questions, uniqueness competitors and reviews), and a coverage table for the evaluation set.

Inputs (from the download scripts), any number of categories:
  data/processed/meta_<Category>.parquet, reviews_<Category>.jsonl, questions_<Category>.jsonl
Outputs:
  data/processed/reference/products.jsonl, reviews.jsonl, questions.jsonl
  data/eval/coverage.csv   per eval product: matched leaf category, #few-shot examples, #shopper candidates
                           (need 9), #competitors (need ~20), #reviews, #recommendation questions, usable yes/no
Products that are not covered must be reported as excluded from 5.1/5.2, not filled with unrelated products.
    python data/scripts/build_reference.py --categories Home_and_Kitchen,Appliances
"""
import argparse
import csv
import json
import os
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]


def assign_question_leaves(questions: list[dict], products: list[dict], min_products: int = 9,
                           min_similarity: float = 0.12) -> list[dict]:
    """The question files only know the top category (Home_and_Kitchen). Give each question the leaf category of
    its product when that product is in the reference data, else the leaf whose products it is most similar to
    (TF-IDF over leaf name + titles), when that is clear enough. Others keep the top category."""
    sys.path.insert(0, str(ROOT))
    from backend.textutil import SparseIndex
    by_asin = {p["asin"]: p.get("leaf_category") for p in products}
    groups: dict[str, list[str]] = {}
    for p in products:
        if p.get("leaf_category"):
            groups.setdefault(p["leaf_category"], []).append(p["title"])
    leaves = [k for k, v in groups.items() if len(v) >= min_products]
    if not leaves:
        return questions
    index = SparseIndex([k + " " + " ".join(groups[k][:60]) for k in leaves])   # weights from the products only
    for q in questions:
        if by_asin.get(q.get("asin")) in leaves:
            q["leaf_category"], q["leaf_source"] = by_asin[q["asin"]], "asin"
        elif q.get("kind") == "recommendation":       # only these are used by the AI shopper
            row = index.scores(q["question"])
            j = int(row.argmax())
            if row[j] >= min_similarity:
                q["leaf_category"], q["leaf_source"] = leaves[j], f"text {row[j]:.2f}"
    n = sum(q.get("leaf_source") is not None for q in questions)
    print(f"questions with a leaf category: {n}/{len(questions)}")
    return questions


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--categories", default="Appliances")
    ap.add_argument("--dir", default="data/processed")
    ap.add_argument("--min-ratings", type=int, default=5, help="drop products with fewer ratings (noise)")
    ap.add_argument("--eval-set", default="data/eval/abo100/eval_set.json")
    args = ap.parse_args()
    d = Path(args.dir)
    out = d / "reference"
    out.mkdir(parents=True, exist_ok=True)
    products, reviews, questions = [], [], []
    for cat in args.categories.split(","):
        meta = d / f"meta_{cat}.parquet"
        if meta.exists():
            df = pd.read_parquet(meta)
            df = df[df["rating_number"].fillna(0) >= args.min_ratings]
            for _, r in df.iterrows():
                products.append({"asin": r["asin"], "title": r["title"], "brand": r.get("brand"),
                                 "features": list(r["features"])[:8], "description": (r.get("description") or "")[:800],
                                 "leaf_category": r.get("leaf_category"), "price": r.get("price"),
                                 "rating": r.get("rating"), "rating_number": int(r.get("rating_number") or 0),
                                 "source_category": cat})
        for name, target in (("reviews", reviews), ("questions", questions)):
            p = d / f"{name}_{cat}.jsonl"
            if p.exists():
                target += [json.loads(x) for x in p.read_text(encoding="utf-8").split("\n") if x.strip()]
    questions = assign_question_leaves(questions, products)
    for name, rows in (("products", products), ("reviews", reviews), ("questions", questions)):
        (out / f"{name}.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False, default=str) for x in rows) + "\n")
        print(f"{name}: {len(rows)}")

    ev_path = ROOT / args.eval_set
    if not ev_path.exists():
        print(f"No eval set at {ev_path}; skipping the coverage table.")
        return
    os.environ["REFERENCE_DIR"] = str(d)
    sys.path.insert(0, str(ROOT))
    from backend import reference  # noqa: E402  (reads REFERENCE_DIR at call time)
    from backend import config
    config.REFERENCE_DIR = str(d)
    reference._load.cache_clear()
    from eval.common import load_eval_set
    items = load_eval_set(str(ev_path))
    rows = []
    for it in items:
        k = it["answer_key"]
        query = " ".join(filter(None, [k.get("product_name"), k.get("category")]))
        leaf = reference.best_leaf_category(query)
        cand = reference.find_similar(query, 9, exclude_title=k.get("product_name") or "", leaf_category=leaf)
        comps = reference.find_similar(query, 20, exclude_title=k.get("product_name") or "", leaf_category=leaf)
        same_leaf = [c for c in comps if c.get("leaf_category") == leaf]
        revs = reference.reviews_for([c["asin"] for c in comps])
        qs = [q for q in reference.questions_for(leaf) if q.get("leaf_category") == leaf]   # same leaf only
        few = reference.bestseller_examples(query, 3, exclude_title=k.get("product_name") or "")
        top_sim = max([c["similarity"] for c in comps] or [0])
        usable = len(same_leaf) >= 9 and len(qs) >= 4 and top_sim >= 0.08    # 4+: some for dev, some held out
        rows.append({"item_id": it["item_id"], "product_type": it["product_type"], "leaf_category": leaf,
                     "top_similarity": top_sim, "few_shot": len(few), "shopper_candidates_same_leaf": min(9, len(same_leaf)),
                     "competitors_same_leaf": len(same_leaf), "reviews": len(revs),
                     "recommendation_questions": len(qs), "usable_for_5_1_5_2": usable})
    cov = ROOT / "data/eval/coverage.csv"
    with open(cov, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"Coverage: {sum(r['usable_for_5_1_5_2'] for r in rows)}/{len(rows)} eval products usable for 5.1/5.2 -> {cov}")


if __name__ == "__main__":
    main()
