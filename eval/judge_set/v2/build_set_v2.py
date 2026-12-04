"""Build judge_set_v2.jsonl: the 96 v1 sentences (judge_set_v1.jsonl, unchanged) plus 99 v2 sentences on 20 new
products in 12 more categories.

v2 labels are human: three team members labeled every sentence independently (human_labels_v2.csv); the final
label is the majority of the three, equal weight (label_status human_majority, or human_three_agree), except
where the team decided together on 2026-11-18 (human_team_decision, with a note).

v2 splits are by product: dev, holdout, and category_holdout (Lighting and Jewelry: never used for tuning).

    python eval/judge_set/v2/build_set_v2.py
"""
import csv
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
V1 = HERE.parent / "judge_set_v1.jsonl"
OUT = HERE.parent / "judge_set_v2.jsonl"


def build() -> list[dict]:
    rows = [json.loads(line) for line in V1.read_text(encoding="utf-8").splitlines() if line.strip()]
    for r in rows:
        r["set_version"] = "v1"
    cards = json.loads((HERE / "fact_cards_v2.json").read_text(encoding="utf-8"))
    final = json.loads((HERE / "final_labels_v2.json").read_text(encoding="utf-8"))
    with open(HERE / "candidates_v2.csv", encoding="utf-8") as f:
        for c in csv.DictReader(f):
            lab = final[c["id"]]
            rows.append({"id": c["id"], "product_id": c["product_id"], "fact_card": cards[c["product_id"]],
                         "platform": "any", "field": "sentence", "sentence": c["sentence"],
                         "label": lab["label"], "unsupported_spans": lab["unsupported_spans"],
                         "label_status": lab["label_status"],
                         "draft_label": lab["label"], "draft_unsupported_spans": lab["unsupported_spans"],
                         "case_type": c["category"], "source": c["source"], "split": c["split"],
                         "note": lab.get("note", ""), "set_version": "v2"})
    return rows


if __name__ == "__main__":
    rows = build()
    OUT.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print(f"{len(rows)} rows written to {OUT.name}")
