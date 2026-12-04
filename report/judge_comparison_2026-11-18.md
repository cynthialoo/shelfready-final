# Fact judge model comparison (2026-11-18)

Dev split of judge test set v2 (`eval/judge_set/judge_set_v2.jsonl`): 118 sentences, 38 labeled unsupported
(v1: 62 sentences, AI labels + human spot check; v2: 56 sentences, three human annotators). Prompt
`v3-2026-11-18`, temperature 0, one call per product and model, run locally with Ollama on a MacBook Pro
(M1 Pro, 16 GB). "unsupported" is the positive class. All four rows are scored with the same verification code
(commit 787e1e7) from each model's saved raw answers (`eval/results/pred_*.json`; rescore with
`python -m eval.exp_judge --split dev --combine <pred files>`).

| Judge | Precision | Recall | F1 | TP | FP | FN | FP rate on supported | Time (118 sentences) |
|---|---|---|---|---|---|---|---|---|
| **llama3.1:8b** | 0.71 | **0.76** | **0.73** | 29 | 12 | 9 | 14.9% | 3 min 21 s |
| mistral:7b | 0.72 | 0.34 | 0.46 | 13 | 5 | 25 | 6.8% | 4 min 22 s |
| gemma3:4b | 0.72 | 0.47 | 0.57 | 18 | 7 | 20 | 9.5% | 2 min 41 s |
| vote (2 of 3) | 0.75 | 0.47 | 0.58 | 18 | 6 | 20 | 8.1% | 10 min 24 s |

By set: llama3.1:8b v1 0.71 / 0.71, v2 0.70 / 0.82. Reference: the old prompt on the v1 dev split
(teammates, 2026-11-17) gave llama3.1:8b 0.45 / 0.87 and mistral:7b 0.77 / 0.43.

**Decision proposed:** keep `JUDGE_MODEL=llama3.1:8b` alone (the default; `JUDGE_MODELS` empty). The vote buys
+0.04 precision for -0.29 recall at three times the time, because mistral and gemma miss mostly the same
sentences. No setup reaches the target (precision >= 0.90, recall >= 0.80), so judge findings stay "please
review" (at most -10 points, never auto-repaired).

What the errors are:
- Missed by all three models (8): feature inferences ("protects the screen from scratches", "prevent accidental
  presses", "fade-resistant inks", "hardware included"), "recycled", "safety", and 11" written for 11 ft.
- Flagged by most models although the team majority labeled them supported: K024 made to order, K059
  machine-wash (card: spot clean), K062 free from harmful chemicals, K094 acid-free, K089 shatterproof and safe
  around kids. These sit on the boundary of the labeling rules.
- Feet-and-inches notation (7'10" x 11') is not parsed, so "about 2.4 x 3.4 meters" is not recognized as a
  conversion (J021) and "11 inches" for 11 ft is not caught by the number check (J014, J015).

Not yet run: holdout (27) and category_holdout (16, Lighting and Jewelry). Run them once, after the 11/29 freeze.
