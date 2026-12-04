"""Agreement between the two annotators of the fact reviewer test set (and with the draft labels).

Run from the repository root after both sheets are filled in:
    python -m eval.judge_agreement
Prints the agreement rate and Cohen's kappa for A vs B, A vs draft and B vs draft, then every disagreement.

Human spot check of the proposed labels (eval/judge_set/spot_check.csv, filled in by a person):
    python -m eval.judge_agreement --spot-check            # prints "N checked, M agreed" and the corrections
    python -m eval.judge_agreement --spot-check --apply    # also writes them to final_labels.json
"""
import argparse
import csv
import json
from collections import Counter
from pathlib import Path

SET_DIR = Path(__file__).resolve().parent / "judge_set"
FINAL = SET_DIR / "final_labels.json"
LABELS = ("supported", "unsupported", "subjective")


def read_sheet(path: Path) -> dict[str, dict]:
    with open(path, newline="", encoding="utf-8") as f:
        rows = {r["id"]: r for r in csv.DictReader(f)}
    return {i: {**r, "label": r["label"].strip().lower()} for i, r in rows.items()}


def cohen_kappa(a: list[str], b: list[str]) -> float:
    """Cohen's kappa for two raters over the same items (nominal labels)."""
    n = len(a)
    if n == 0:
        return float("nan")
    observed = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    expected = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / (n * n)
    return 1.0 if expected == 1 else (observed - expected) / (1 - expected)


def compare(x: dict[str, str], y: dict[str, str]) -> dict:
    ids = sorted(i for i in x if i in y and x[i] in LABELS and y[i] in LABELS)
    a, b = [x[i] for i in ids], [y[i] for i in ids]
    agree = sum(p == q for p, q in zip(a, b))
    return {"n": len(ids), "agreement": agree / len(ids) if ids else float("nan"), "kappa": cohen_kappa(a, b),
            "disagreements": [i for i, p, q in zip(ids, a, b) if p != q]}


def spot_check(path: Path, final_path: Path = FINAL, apply: bool = False) -> dict:
    """Read the person's spot check. Rows with agree = y keep the label; n rows take correct_label and
    correct_words. Checked ids get label_status "human_checked" (when applied)."""
    with open(path, newline="", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r.get("agree", "").strip().lower() in ("y", "n", "yes", "no")]
    final = json.loads(final_path.read_text()) if final_path.exists() else {}
    agreed, changes = 0, []
    for r in rows:
        entry = final.setdefault(r["id"], {"label": r["proposed_label"], "unsupported_spans": [], "label_status": ""})
        if r["agree"].strip().lower().startswith("y"):
            agreed += 1
        else:
            new = r.get("correct_label", "").strip().lower()
            if new not in LABELS:
                raise ValueError(f"{r['id']}: correct_label must be one of {LABELS}, got {new!r}")
            words = [w.strip() for w in r.get("correct_words", "").split(";") if w.strip()]
            changes.append((r["id"], entry["label"], new, words))
            entry.update({"label": new, "unsupported_spans": words if new == "unsupported" else []})
        entry["label_status"] = "human_checked"
    if apply:
        final_path.write_text(json.dumps(final, indent=1, ensure_ascii=False) + "\n")
    print(f"{len(rows)} checked, {agreed} agreed, {len(changes)} corrected" + ("" if apply else " (not applied)"))
    for i, old, new, words in changes:
        print(f"  {i}: {old} -> {new} {words}")
    return {"checked": len(rows), "agreed": agreed, "changes": changes}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--spot-check", nargs="?", const=str(SET_DIR / "spot_check.csv"),
                    help="read the human spot check (default eval/judge_set/spot_check.csv)")
    ap.add_argument("--apply", action="store_true", help="with --spot-check: write the corrections")
    ap.add_argument("--a", default=str(SET_DIR / "annotate_A.csv"))
    ap.add_argument("--b", default=str(SET_DIR / "annotate_B.csv"))
    ap.add_argument("--set", default=str(SET_DIR / "judge_set_v1.jsonl"))
    args = ap.parse_args(argv)
    if args.spot_check:
        return spot_check(Path(args.spot_check), apply=args.apply)
    items = {r["id"]: r for r in map(json.loads, open(args.set, encoding="utf-8"))}
    A, B = read_sheet(Path(args.a)), read_sheet(Path(args.b))
    la = {i: r["label"] for i, r in A.items()}
    lb = {i: r["label"] for i, r in B.items()}
    draft = {i: r["draft_label"] for i, r in items.items()}
    missing = [n for n, d in (("A", la), ("B", lb)) if sum(v in LABELS for v in d.values()) < len(items)]
    if missing:
        print(f"Not finished yet: sheet(s) {', '.join(missing)} have empty or unknown labels.")
    for name, x, y in (("A vs B", la, lb), ("A vs draft", la, draft), ("B vs draft", lb, draft)):
        c = compare(x, y)
        print(f"{name}: n={c['n']}  agreement={c['agreement']:.1%}  kappa={c['kappa']:.2f}")
    ab = compare(la, lb)
    if ab["disagreements"]:
        print("\nDisagreements between A and B (discuss these):")
        for i in ab["disagreements"]:
            print(f"  {i} [{items[i]['product_id']}] {items[i]['sentence']}\n"
                  f"      A: {la[i]} ({A[i]['unsupported_words']})  B: {lb[i]} ({B[i]['unsupported_words']})"
                  f"  draft: {draft[i]}")
    return ab


if __name__ == "__main__":
    main()
