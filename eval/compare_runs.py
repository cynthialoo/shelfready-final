"""Paired comparison of two uniqueness2 runs product by product (11/25; supplementary, descriptive only).

exp_uniqueness_v2 summarises one run at a time, so the retest with more facts (--features 5) cannot be read against
the run with the current card from the two summary.json files: their means come from the same 22 products, and the
product-by-product pairing is what makes the interval narrow. This reads both results.json files, keeps the products
present in both, and reports run_b - run_a for every measure and variant with a cluster bootstrap interval.

Caveat: rare_visible_share counts the facts of each run's own card. With --features 5 the card holds 5 more selling
points, so that share has a different denominator and is listed under "not_comparable".
    python -m eval.compare_runs eval/results/uniqueness2_<current card> eval/results/uniqueness2_<features 5>
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from eval.stats import paired_bootstrap  # noqa: E402

METRICS = ["mean_sim", "centered_sim", "jaccard3_mean", "jaccard3_max", "shared_3gram_share", "generic_share"]
NOT_COMPARABLE = ["rare_visible_share"]


def compare(rows_a: list[dict], rows_b: list[dict], variants=("base", "u0")) -> dict:
    a, b = {r["item"]: r for r in rows_a}, {r["item"]: r for r in rows_b}
    ids = [i for i in a if i in b]
    out = {"products": len(ids), "only_in_a": sorted(set(a) - set(b)), "only_in_b": sorted(set(b) - set(a)),
           "reading": "change = run_b - run_a, paired by product; descriptive only (no adoption decision)"}
    for v in variants:
        both = [i for i in ids if v in a[i].get("variants", {}) and v in b[i].get("variants", {})]
        if not both:
            continue
        get = lambda rows, i, m: rows[i]["variants"][v].get(m) or 0
        out[v] = {m: paired_bootstrap([get(a, i, m) for i in both], [get(b, i, m) for i in both], both)
                  for m in METRICS}
        out[v]["new_unsupported_total"] = {"a": sum(a[i]["variants"][v].get("new_unsupported", 0) for i in both),
                                           "b": sum(b[i]["variants"][v].get("new_unsupported", 0) for i in both)}
        out[v]["not_comparable"] = {m: {"a_mean": round(sum(get(a, i, m) for i in both) / len(both), 4),
                                        "b_mean": round(sum(get(b, i, m) for i in both) / len(both), 4)}
                                    for m in NOT_COMPARABLE}
    return out


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    fa, fb = Path(sys.argv[1]), Path(sys.argv[2])
    rows = [json.loads((f / "results.json").read_text(encoding="utf-8")) for f in (fa, fb)]
    out = {"run_a": str(fa), "run_b": str(fb), **compare(*rows)}
    target = fb / f"compare_vs_{fa.name}.json"
    target.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(out, indent=1, ensure_ascii=False)[:3000])
    print(f"saved {target}")


if __name__ == "__main__":
    main()
