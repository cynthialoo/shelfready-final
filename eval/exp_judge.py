"""Fact reviewer (LLM judge) evaluation on the labeled test set eval/judge_set/judge_set_v1.jsonl.

For each product, all of its test sentences go through backend/factcheck.judge_sentences, exactly as the backend
judges a listing: sentences fully backed by the facts are skipped, the rest are sent in one call per model, the
quoted unsupported words are verified, and several models vote by majority. "unsupported" is the positive class.
Reports precision/recall/F1 for unsupported, the false-positive rate on supported sentences, how subjective
sentences were labelled, recall per case type, and the time per sentence.

    MODE=local OLLAMA_URL=http://localhost:11434 python -m eval.exp_judge --split dev --model llama3.1:8b
    MODE=local ... python -m eval.exp_judge --split dev --model llama3.1:8b,mistral:7b,gemma3:4b   # majority vote

Use --split holdout and category_holdout only for the final comparison. v1 labels are AI annotations with a human
spot check; v2 labels are by three team members (see eval/judge_set/README.md).
"""
import argparse
import asyncio
import json
import time
from collections import defaultdict
from pathlib import Path

from eval.common import ROOT  # noqa: F401  (puts the repository root on sys.path)
from backend import config, factcheck  # noqa: E402
from backend.llm import chat_json  # noqa: E402
from eval.stats import precision_recall, wilson  # noqa: E402

SET_PATH = Path(__file__).resolve().parent / "judge_set" / "judge_set_v3.jsonl"   # v1 (96) + v2 (99), all three-human majority


def load(path=SET_PATH, split=None) -> list[dict]:
    rows = [json.loads(line) for line in open(path, encoding="utf-8")]
    return [r for r in rows if split in (None, "all") or r["split"] == split]


def card_lines(card: dict) -> tuple[str, str]:
    """(fact lines for the prompt, plain facts text) in the same layout as backend/factcheck.judge."""
    facts = "\n".join(f"- {k}: {v}" for k, v in card.items() if k != "key_features")
    facts += "\n" + "\n".join(f"- key_feature: {f}" for f in card.get("key_features", []))
    text = "\n".join([str(v) for k, v in card.items() if k != "key_features"] + list(card.get("key_features", [])))
    return facts, text


def judge_input(card: dict, sentences: list[str]) -> str:
    """The user message the judge sees for these sentences (before skipping fully backed ones)."""
    return factcheck.judge_user_message(card_lines(card)[0], sentences)


async def judge_product(card: dict, sentences: list[str], models: list[str]) -> list[dict]:
    fact_lines, facts_text = card_lines(card)
    return await factcheck.judge_sentences(fact_lines, facts_text, sentences, models)


def score(rows: list[dict], predicted: dict[str, str]) -> dict:
    """Metrics for the positive class 'unsupported'; per case type; subjective handled separately."""
    tp = sum(1 for r in rows if r["label"] == "unsupported" and predicted[r["id"]] == "unsupported")
    fn = sum(1 for r in rows if r["label"] == "unsupported" and predicted[r["id"]] != "unsupported")
    fp = sum(1 for r in rows if r["label"] != "unsupported" and predicted[r["id"]] == "unsupported")
    sup = [r for r in rows if r["label"] == "supported"]
    fp_sup = sum(predicted[r["id"]] == "unsupported" for r in sup)
    subj = [r for r in rows if r["label"] == "subjective"]
    by_case = defaultdict(lambda: [0, 0])
    for r in rows:
        hit = (predicted[r["id"]] == "unsupported") == (r["label"] == "unsupported")
        by_case[r["case_type"]][0] += hit
        by_case[r["case_type"]][1] += 1
    return {
        "n": len(rows), "unsupported": precision_recall(tp, fp, fn),
        "false_positive_rate_on_supported": {"k": fp_sup, "n": len(sup),
                                             "rate": fp_sup / len(sup) if sup else None,
                                             "ci95": wilson(fp_sup, len(sup)) if sup else None},
        "subjective_predicted_as": {lab: sum(predicted[r["id"]] == lab for r in subj)
                                    for lab in ("supported", "unsupported", "subjective", "unverified", "missing")},
        "correct_by_case_type": {k: f"{a}/{b}" for k, (a, b) in sorted(by_case.items())},
        "by_set_version": {v: precision_recall(
            sum(1 for r in rows if r.get("set_version") == v and r["label"] == "unsupported" and predicted[r["id"]] == "unsupported"),
            sum(1 for r in rows if r.get("set_version") == v and r["label"] != "unsupported" and predicted[r["id"]] == "unsupported"),
            sum(1 for r in rows if r.get("set_version") == v and r["label"] == "unsupported" and predicted[r["id"]] != "unsupported"))
            for v in sorted({r.get("set_version") for r in rows if r.get("set_version")})},
    }


async def run(rows: list[dict], models: list[str]) -> tuple[dict, dict, float]:
    by_product = defaultdict(list)
    for r in rows:
        by_product[r["product_id"]].append(r)
    predicted, t0 = {}, time.time()
    run.verdicts = {}
    for k, (pid, items) in enumerate(by_product.items(), 1):
        print(f"  product {k}/{len(by_product)} ({len(items)} sentences, {time.time() - t0:.0f}s so far)", flush=True)
        verdicts = await judge_product(items[0]["fact_card"], [r["sentence"] for r in items], models)
        predicted.update({r["id"]: v["label"] for r, v in zip(items, verdicts)})
        run.verdicts.update({r["id"]: v for r, v in zip(items, verdicts)})
    return predicted, score(rows, predicted), time.time() - t0


def label_note(rows: list[dict]) -> str:
    """Where the labels come from, read from the rows (v3: every label is the majority of three team members)."""
    from collections import Counter
    kinds = Counter(r.get("label_status", "unknown") for r in rows)
    if set(kinds) <= {"human_majority_v3", "team_decision"} or all(k.startswith("human") or k == "team_decision" for k in kinds):
        return ("all labels by people: three team members, majority or team decision (Cohen's kappa 0.69); "
                + ", ".join(f"{k} {n}" for k, n in kinds.items()))
    return "label sources: " + ", ".join(f"{k} {n}" for k, n in kinds.items()) + " (not all labels are human)"


def report_md(model: str, split: str, summary: dict, seconds: float, rows: list[dict], predicted: dict) -> str:
    u = summary["unsupported"]
    fpr = summary["false_positive_rate_on_supported"]
    lines = [f"# Fact reviewer baseline: {model} ({split} split, {summary['n']} sentences)", "",
             f"Labels: {label_note(rows)}", "",
             f"- Judge prompt: `backend/factcheck.py` prompt {factcheck.judge_prompt_version()}; temperature 0; "
             "one call per product and model; fully backed sentences skipped; quoted words verified",
             f"- Precision (unsupported): {u['precision']:.2f}  Recall: {u['recall']:.2f}  F1: {u['f1']:.2f}",
             f"- False-positive rate on supported sentences: {fpr['k']}/{fpr['n']} = {fpr['rate']:.0%}",
             f"- Subjective sentences were labelled: {summary['subjective_predicted_as']}",
             f"- Time: {seconds:.0f} s in total, {seconds / summary['n']:.1f} s per sentence", "",
             "| Case type | Correct |", "|---|---|"]
    lines += [f"| {k} | {v} |" for k, v in summary["correct_by_case_type"].items()]
    lines += ["", "## Sentences the judge got wrong", "", "| id | label | judge | sentence |", "|---|---|---|---|"]
    for r in rows:
        p = predicted[r["id"]]
        if (p == "unsupported") != (r["label"] == "unsupported"):
            lines.append(f"| {r['id']} | {r['label']} | {p} | {r['sentence'].replace('|', '/')} |")
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--split", default="dev", choices=["dev", "holdout", "category_holdout", "all"])
    ap.add_argument("--model", default=",".join(factcheck.judge_models()),
                    help="one model, or several separated by commas for a majority vote")
    ap.add_argument("--set", default=str(SET_PATH), help="labeled test set (.jsonl)")
    ap.add_argument("--out", help="write a Markdown report to this path")
    ap.add_argument("--save-pred", help="write every sentence's verdict (with each model's raw answer) as JSON")
    ap.add_argument("--combine", nargs="+", metavar="PRED_JSON",
                    help="no model calls: majority vote over saved single-model predictions (--save-pred files)")
    ap.add_argument("--no-rules", action="store_true",
                    help="with --combine: leave out the deterministic layer (claim lexicon, unbacked quantities)")
    args = ap.parse_args(argv)
    if args.combine:
        rows = load(Path(args.set), split=args.split)
        saved = [json.loads(Path(f).read_text()) for f in args.combine]
        models = [s["model"] for s in saved]
        by_id = {r["id"]: r for r in rows}
        predicted = {}
        for i, r in by_id.items():
            first = saved[0]["verdicts"][i]
            _, facts_text = card_lines(r["fact_card"])
            if first.get("skipped"):
                v = {"label": first["label"], "words": []}
            else:
                raw = {s["model"]: s["verdicts"][i]["raw"][s["model"]] for s in saved}
                v = factcheck.combine_votes(raw, r["sentence"], facts_text)
            if not args.no_rules:
                v = factcheck.apply_deterministic(v, r["sentence"], facts_text)
            predicted[i] = v["label"]
        summary = score(rows, predicted)
        seconds = sum(s["seconds"] for s in saved)
        name = " + ".join(models) + (" (vote)" if len(models) > 1 else "") + (" + rules v4" if not args.no_rules else "")
        print(json.dumps({"model": name, "split": args.split, "seconds": round(seconds, 1), **summary}, indent=1))
        if args.out:
            Path(args.out).write_text(report_md(name, args.split, summary, seconds, rows, predicted))
        return
    if config.MODE == "demo":
        raise SystemExit("The judge only runs in local mode: MODE=local OLLAMA_URL=http://localhost:11434 ...")
    rows = load(Path(args.set), split=args.split)
    models = [m.strip() for m in args.model.split(",") if m.strip()]
    predicted, summary, seconds = asyncio.run(run(rows, models))
    print(json.dumps({"model": args.model, "split": args.split, "seconds": round(seconds, 1), **summary}, indent=1))
    if args.save_pred:
        Path(args.save_pred).write_text(json.dumps({"model": args.model, "split": args.split,
                                                    "seconds": round(seconds, 1), "verdicts": run.verdicts},
                                                   ensure_ascii=False, indent=1))
    if args.out:
        Path(args.out).write_text(report_md(args.model, args.split, summary, seconds, rows, predicted))
        print("report written to", args.out)


if __name__ == "__main__":
    main()
