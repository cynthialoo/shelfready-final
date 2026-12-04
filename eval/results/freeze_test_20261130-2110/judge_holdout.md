# Fact reviewer baseline: llama3.1:8b + rules v4 (holdout split, 61 sentences)

Labels: all labels by people: three team members, majority or team decision (Cohen's kappa 0.69); human_majority_v3 34, human_three_agree 18, human_majority 7, human_team_decision 2

- Judge prompt: `backend/factcheck.py` prompt v4-2026-11-20+paired; temperature 0; one call per product and model; fully backed sentences skipped; quoted words verified
- Precision (unsupported): 0.58  Recall: 0.94  F1: 0.71
- False-positive rate on supported sentences: 11/44 = 25%
- Subjective sentences were labelled: {'supported': 0, 'unsupported': 0, 'subjective': 0, 'unverified': 0, 'missing': 1}
- Time: 0 s in total, 0.0 s per sentence

| Case type | Correct |
|---|---|
| Chair / Accent | 2/4 |
| Commercial Mat | 4/5 |
| Rug | 3/4 |
| Sofa | 5/5 |
| Wall Art | 4/4 |
| Wardrobe | 4/5 |
| combination | 2/2 |
| inference | 0/1 |
| invented_certification | 1/1 |
| invented_compatibility | 1/1 |
| invented_performance | 1/1 |
| mixed_invented_count | 1/1 |
| mixed_performance | 2/2 |
| mixed_wrong_material | 1/1 |
| paraphrase | 4/4 |
| subjective | 2/5 |
| supported_with_opinion_word | 6/8 |
| unit_conversion | 0/1 |
| unit_format | 2/2 |
| use_case_inference | 1/1 |
| verbatim | 3/3 |

## Sentences the judge got wrong

| id | label | judge | sentence |
|---|---|---|---|
| J071 | supported | unsupported | A lever you will be proud to show off. |
| J079 | supported | unsupported | 300 thread count ensures a smooth and comfortable sleep surface. |
| J082 | supported | unsupported | Enjoy the softness and durability of these high-quality sheets from AmazonBasics. |
| J089 | supported | unsupported | The 12-inch dial ensures easy readability, and the included AA battery simplifies installation. |
| J092 | supported | unsupported | Add this charming wall clock to your home or office for a touch of modern sophistication. |
| J094 | supported | unsupported | Add a modern touch to your home decor with this stylish and functional timepiece. |
| J095 | supported | unsupported | Measures about 12 inches across and weighs under 2 pounds. |
| K042 | supported | unsupported | Foam padding and elastic suspension system keep back and seat firm and springy |
| K043 | supported | unsupported | Plenty of padding makes it sturdy and comfortable to use in the dining room or anywhere else extra seating is needed. |
| K052 | supported | unsupported | It stands about 70 inches tall and 59 inches wide. |
| K065 | supported | unsupported | Medium pile is easy to clean |
| K095 | unsupported | missing | Can be used as an anti-fatigue mat for standing work environments |
