"""Does showing bestseller examples make our copy look like everyone else's? (anti-homogenization check)

Reads a finished copy run (eval/results/copy_*/results.json) and, for every listing and arm, measures:
  mean_sim / max_sim   similarity of the listing to ~20 same-leaf competitors (backend.uniqueness.similarity,
                       the same metric the 5.2 optimizer uses). Lower = more distinct.
  copy_5gram           share of the listing's 5-word sequences that also occur in the bestseller examples the
                       generator was shown (title + features). Measures copying, not style.
  longest_run          longest word sequence shared with those examples (>= 8 words is flagged).
The no-RAG arm (facts_norag) is the baseline: it never saw the examples, so its overlap is chance overlap.
Paired differences (arm minus facts_norag) use a cluster bootstrap by product.
    python -m eval.exp_homogeneity --run eval/results/copy_20261121-150000
"""
import json
import re
from pathlib import Path

from eval.common import ROOT, arg_parser, card_from_item, items_from_args, run_async, save, start_run
from eval.stats import bootstrap_ci, paired_bootstrap
from backend import uniqueness
from backend.generate import bestseller_info
from backend.reference import product_text
from backend.textutil import listing_text

LONG_RUN = 8
WORD = re.compile(r"[a-z0-9]+(?:['.][a-z0-9]+)*")


def words(text: str) -> list[str]:
    return WORD.findall((text or "").lower())


def ngrams(ws: list[str], n: int) -> set:
    return {tuple(ws[i:i + n]) for i in range(len(ws) - n + 1)}


def copy_share(ours: str, sources: list[str], n: int = 5) -> float:
    """Share of our n-grams that appear in any source text."""
    mine = ngrams(words(ours), n)
    if not mine:
        return 0.0
    theirs = set().union(*[ngrams(words(s), n) for s in sources]) if sources else set()
    return round(len(mine & theirs) / len(mine), 4)


def longest_run(ours: str, sources: list[str]) -> int:
    """Longest run of consecutive words shared with any one source."""
    a = words(ours)
    best = 0
    for s in sources:
        b = words(s)
        prev = [0] * (len(b) + 1)
        for x in a:
            cur = [0] * (len(b) + 1)
            for j, y in enumerate(b, 1):
                if x == y:
                    cur[j] = prev[j - 1] + 1
                    best = max(best, cur[j])
            prev = cur
    return best


async def measure(results: list[dict], items: dict) -> list[dict]:
    rows = []
    for r in results:
        item = items.get(r["item"])
        if item is None:
            continue
        card = card_from_item(item)
        comps = uniqueness.find_competitors(card)
        examples = bestseller_info(card)["examples"]
        sources = [product_text(e) for e in examples]
        for platform, arms in r["result"].items():
            if not isinstance(arms, dict):
                continue
            for arm, res in arms.items():
                if not isinstance(res, dict) or "fields" not in res:
                    continue
                text = listing_text(res["fields"])
                sim = await uniqueness.similarity(text, comps["competitors"])
                rows.append({"item": r["item"], "platform": platform, "arm": arm,
                             "leaf_category": comps["leaf_category"], "competitors": len(comps["competitors"]),
                             "examples_shown": len(examples), "mean_sim": sim["mean"], "max_sim": sim["max"],
                             "copy_5gram": copy_share(text, sources), "longest_run": longest_run(text, sources),
                             "backend": sim["backend"]})
    return rows


def summarize(rows: list[dict]) -> dict:
    arms = sorted({x["arm"] for x in rows})
    out = {"listings_per_arm": {a: sum(x["arm"] == a for x in rows) for a in arms},
           "similarity_backend": rows[0]["backend"] if rows else None,
           "examples_shown_mean": round(sum(x["examples_shown"] for x in rows) / len(rows), 2) if rows else None}
    for a in arms:
        sub = [x for x in rows if x["arm"] == a and x["mean_sim"] is not None]
        ids = [x["item"] for x in sub]
        out[a] = {"mean_sim": bootstrap_ci([x["mean_sim"] for x in sub], ids),
                  "max_sim": bootstrap_ci([x["max_sim"] for x in sub], ids),
                  "copy_5gram": bootstrap_ci([x["copy_5gram"] for x in sub], ids),
                  "longest_run_max": max((x["longest_run"] for x in sub), default=0),
                  f"listings_with_run_ge_{LONG_RUN}": sum(x["longest_run"] >= LONG_RUN for x in sub)}
    base = {(x["item"], x["platform"]): x for x in rows if x["arm"] == "facts_norag"}
    for a in arms:
        if a == "facts_norag" or not base:
            continue
        pairs = [(base[(x["item"], x["platform"])], x) for x in rows
                 if x["arm"] == a and (x["item"], x["platform"]) in base and x["mean_sim"] is not None
                 and base[(x["item"], x["platform"])]["mean_sim"] is not None]
        ids = [p[1]["item"] for p in pairs]
        out[f"{a}_minus_facts_norag"] = {
            "mean_sim": paired_bootstrap([p[0]["mean_sim"] for p in pairs], [p[1]["mean_sim"] for p in pairs], ids),
            "copy_5gram": paired_bootstrap([p[0]["copy_5gram"] for p in pairs], [p[1]["copy_5gram"] for p in pairs], ids),
            "pairs": len(pairs)}
    return out


def main():
    ap = arg_parser(__doc__)
    ap.add_argument("--run", required=True, help="copy run directory with results.json and run.json")
    args = ap.parse_args()
    run = Path(args.run) if Path(args.run).is_absolute() else ROOT / args.run
    results = json.loads((run / "results.json").read_text())
    settings = json.loads((run / "run.json").read_text()).get("settings", {})
    for k in ("eval_set", "split", "limit", "items"):
        if settings.get(k) is not None and getattr(args, k, None) in (None, "test"):
            setattr(args, k, settings[k])
    items = {i["item_id"]: i for i in items_from_args(args)}
    out = start_run("homogeneity", {**vars(args), "source_run": run.name})
    rows = run_async(measure(results, items))
    save(out, rows, summarize(rows))


if __name__ == "__main__":
    main()
