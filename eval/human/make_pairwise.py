"""Builds the pairwise preference survey (10-15 volunteers, proposal section 8).

For each product, three versions: ours (full pipeline), baseline (zero-shot LLM) and the real ABO listing.
Every pair of versions is shown once per product in random left/right order, without version names.
Questions per pair (answers: left / right):
  Q1 Which listing do you trust more?          Q2 Which would you rather click?
  Q3 Which one sounds more distinctive (less like every other listing)?
Output: survey.csv (what raters see) and key.csv (which version is left/right; keep it away from raters).
    python -m eval.human.make_pairwise --copy-run eval/results/copy_<timestamp> --products 20
"""
import argparse
import csv
import itertools
import json
import random
from pathlib import Path


def text(fields: dict) -> str:
    parts = []
    for k, v in fields.items():
        parts.append("\n".join(f"• {x}" for x in v) if isinstance(v, list) else str(v))
    return "\n".join(p for p in parts if p)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--copy-run", required=True, help="folder of an exp_copy run (needs zero_shot and full arms)")
    ap.add_argument("--eval-set", default="data/eval/abo100/eval_set.json")
    ap.add_argument("--platform", default="amazon")
    ap.add_argument("--products", type=int, default=20)
    ap.add_argument("--seed", type=int, default=11)
    args = ap.parse_args()
    rows = json.loads((Path(args.copy_run) / "results.json").read_text())
    ev = json.loads(Path(args.eval_set).read_text())
    ev = {i["item_id"]: i for i in (ev["items"] if isinstance(ev, dict) else ev)}
    rng = random.Random(args.seed)
    survey, key = [], []
    for r in rows[: args.products]:
        res = r["result"][args.platform]
        if "zero_shot" not in res or "full" not in res:
            continue
        real = ev.get(r["item"], {}).get("real_listing", {})
        versions = {"ours": text(res["full"]["fields"]), "baseline": text(res["zero_shot"]["fields"]),
                    "real": text({"title": real.get("title", ""), "bullets": real.get("bullets", [])})}
        for a, b in itertools.combinations(versions, 2):
            if rng.random() < 0.5:
                a, b = b, a
            pid = f"{r['item']}-{a[0]}{b[0]}"
            survey.append({"pair_id": pid, "left": versions[a], "right": versions[b],
                           "Q1_trust": "", "Q2_click": "", "Q3_distinctive": ""})
            key.append({"pair_id": pid, "item": r["item"], "left_version": a, "right_version": b})
    rng.shuffle(survey)
    out = Path(args.copy_run)
    for name, data in (("survey.csv", survey), ("key.csv", key)):
        with open(out / name, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(data[0]))
            w.writeheader()
            w.writerows(data)
    print(f"{len(survey)} pairs -> {out / 'survey.csv'} (answers: left/right). Key: {out / 'key.csv'}")


if __name__ == "__main__":
    main()
