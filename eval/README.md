# Evaluation (Week 3)

All scripts run from the repository root and write `eval/results/<experiment>_<timestamp>/` with
`run.json` (commit, mode, models, settings, data source), `results.json` (raw per-item results) and
`summary.json` (metrics with sample sizes and intervals). Runs in demo mode or on synthetic reference data are
labelled `demo_or_synthetic: true`: use them only to check that a script works, never as results.

## 0. Data

The evaluation set is frozen in the repository (`data/eval/abo100/eval_set.json`, with its dev/test split); do
not rebuild it. `data/scripts/sample_abo.py` and `data/scripts/build_eval_set.py` are kept only as a record of
how we built it: running them again would resample the products and overwrite the frozen set. For the reference
data and the evaluation images, follow "Reference data" in the main README.

Products not covered by the reference data are excluded from 5.1/5.2 and reported as excluded
(`data/eval/coverage.csv`).

## 1. Experiment matrix

| Script | Compares | Main metrics | Target (proposal) |
|---|---|---|---|
| `exp_extraction` | photo to fact card vs cleaned answer key (small vs large images with `--image-dir`) | accuracy of color / material / type; abstentions; invented sizes | none |
| `exp_copy` | zero-shot, facts+RAG, +checks & repair | first-round rule pass rate per platform, must-fix-free, unsupported-statement rate, attribute accuracy, cross-platform consistency; `audit.csv` for human checking | first round at least 90%; exported 100%; unsupported at most 2% |
| `exp_checker` | planted errors + legitimate look-alikes | precision / recall per error type | none |
| `exp_retry` | 0 vs at most 3 repairs (paired) | final pass rate, attempts, time, manual-review rate | none |
| `exp_shopper --final` | before vs after 5.1 rewrite; dev and held-out | top-3 / top-1 rate, per model (held-out model separate), new unsupported statements | +15 pp top-3, 0 new unsupported |
| `exp_uniqueness` | generic, 5.1, 5.2, 5.1 then 5.2 | mean similarity (relative drop), max similarity, fact consistency, retention, top-3; `distinctiveness_pairs.csv` | 20% lower mean similarity, at least 60% "more distinctive", at least 95% fact consistency |
| `exp_images` | main image; scene (optional, off by default): img2img, ControlNet, ours | background/fill/size pass; DINOv2/CLIP similarity, Delta E00, OCR | none |

Common options: `--split dev|test|all`, `--limit N` (a pre-registered subset: write the number into the report),
`--platforms amazon,walmart,custom_shop`.

## 2. Counting rules

- **Unit.** Listing = one product on one platform. Products, listings, planted errors and legitimate cases are reported
  separately; one is never substituted for another.
- **First-round pass rate.** All pre-registered listings with a fixed rules version; failures and timeouts stay in the
  denominator.
- **"Exported version 100%".** Report three numbers: share exported as approved (no must-fix problem), share exported
  as draft with warnings, share needing manual edits. Do not count only the successes.
- **Unsupported statements.** "No NEW unsupported statement" (5.1 rewrites) counts statements added by the rewrite;
  the overall rate (at most 2%) counts all statements in the final copy. Both are reported. The automatic count is
  confirmed on the human audit sample (`audit.csv`).
- **AI shopper.** Candidates, questions and candidate orders are frozen before rewriting. Intervals resample
  products (cluster bootstrap), because a product's questions, orders and models are not independent. Development
  results and held-out results are reported separately; the held-out model never informs prompt changes.
- **Similarity.** Mean cosine similarity to the same ~20 competitors before and after; relative drop =
  (before - after) / before. The max similarity is reported alongside, never instead.
- **Scene fidelity.** For "ours" the product pixels are pasted back, so similarity/Delta E are high by construction;
  scene quality (edges, shadow, plausibility) comes from the human preference test. OCR on products with no text is
  "not applicable", not a pass.
- **Freeze.** On 11/29 freeze code, rules, prompts, models (record exact tags with `ollama list`), sampling
  settings, data splits and candidate sets. After that, a change requires re-running the affected experiments.

## 3. Human studies

- **Pairwise preference (10 to 15 people):** `python -m eval.human.make_pairwise --copy-run eval/results/copy_<ts>`
  gives `survey.csv` (anonymized, random left/right) and `key.csv` (keep from raters). Each rater returns a copy of
  `survey.csv` with `left`/`right` answers. Analyze with
  `python -m eval.human.analyze_pairwise --key key.csv --answers r1.csv r2.csv ... [--auto auto_scores.csv]`
  (Bradley-Terry ranking, Krippendorff's alpha, Spearman vs automatic metrics, distinctiveness win rate).
- **Usability (5 to 8 people):** each prepares Amazon + Walmart listings for one product by hand and with ShelfReady,
  in counterbalanced order (half manual first), with the same completion checklist. Record times including
  correction time, then the 10 SUS answers. Analyze with `python -m eval.human.usability --csv usability.csv`.
- The two studies may share participants but have separate tasks, questions and sample sizes.

## 4. Smoke test

```bash
MODE=demo python -m eval.exp_checker --split all --limit 3   # every script accepts the same smoke settings
```
