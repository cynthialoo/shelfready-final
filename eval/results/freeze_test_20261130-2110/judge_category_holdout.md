# Fact reviewer baseline: llama3.1:8b + rules v4 (category_holdout split, 16 sentences)

Labels: all labels by people: three team members, majority or team decision (Cohen's kappa 0.69); human_three_agree 9, human_majority 5, human_team_decision 2

- Judge prompt: `backend/factcheck.py` prompt v4-2026-11-20+paired; temperature 0; one call per product and model; fully backed sentences skipped; quoted words verified
- Precision (unsupported): 0.71  Recall: 0.83  F1: 0.77
- False-positive rate on supported sentences: 2/10 = 20%
- Subjective sentences were labelled: {'supported': 0, 'unsupported': 0, 'subjective': 0, 'unverified': 0, 'missing': 0}
- Time: 0 s in total, 0.0 s per sentence

| Case type | Correct |
|---|---|
| Jewelry | 4/6 |
| Lighting | 9/10 |

## Sentences the judge got wrong

| id | label | judge | sentence |
|---|---|---|---|
| K072 | unsupported | supported | This piece features a metal plating or flashing, or an electrocoating for a more lustrous appearance, but it can wear off with long-term or heavy use. |
| K073 | supported | unsupported | Hypoallergenic and nickel-free, safe for sensitive ears. |
| K079 | supported | unsupported | Works with standard wall dimmers. |
