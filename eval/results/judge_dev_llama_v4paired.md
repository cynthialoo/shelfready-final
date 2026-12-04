# Fact reviewer baseline: llama3.1:8b (dev split, 118 sentences)

**Labels are AI annotations** (a draft and two blind passes by an AI assistant, resolved by majority; human spot check pending unless stated). They are not independent human annotations.

- Judge prompt: `backend/factcheck.py` prompt v4-2026-11-20+paired; temperature 0; one call per product and model; fully backed sentences skipped; quoted words verified
- Precision (unsupported): 0.75  Recall: 0.95  F1: 0.84
- False-positive rate on supported sentences: 12/80 = 15%
- Subjective sentences were labelled: {'supported': 0, 'unsupported': 0, 'subjective': 0, 'unverified': 0, 'missing': 0}
- Time: 194 s in total, 1.6 s per sentence

| Case type | Correct |
|---|---|
| Bed | 5/5 |
| Chair / Dining | 6/6 |
| Chair / Recliner | 5/5 |
| Headboard | 5/5 |
| Office / Folders | 4/5 |
| Sofa | 6/10 |
| Stool | 5/5 |
| Table | 5/5 |
| Wall Art | 9/10 |
| combination | 4/4 |
| inference | 4/4 |
| invented_certification | 1/1 |
| invented_compatibility | 1/2 |
| invented_count | 1/1 |
| invented_performance | 2/2 |
| mixed_eco | 2/2 |
| mixed_eco_certification | 1/1 |
| mixed_health_safety | 3/3 |
| mixed_performance | 3/3 |
| mixed_warranty | 1/1 |
| mixed_wrong_number | 3/4 |
| paraphrase | 2/3 |
| subjective | 5/6 |
| supported_with_opinion_word | 8/9 |
| unit_conversion | 2/4 |
| unit_format | 3/3 |
| use_case_inference | 3/4 |
| verbatim | 2/2 |
| wrong_color | 1/1 |
| wrong_material | 1/1 |
| wrong_number | 1/1 |

## Sentences the judge got wrong

| id | label | judge | sentence |
|---|---|---|---|
| J009 | supported | unsupported | Black polycarbonate case with a soft-grip coating, weighing under an ounce. |
| J017 | supported | unsupported | Made in India, this rug is both beautiful and durable, adding warmth and character to your decor. |
| J021 | supported | unsupported | Measures roughly 2.4 x 3.4 meters. |
| J024 | unsupported | supported | Each candle burns for approximately 2.5 hours, making them versatile for various occasions. |
| J027 | supported | unsupported | Perfect for birthdays, weddings, or just a quiet evening at home. |
| J029 | supported | unsupported | Perfect for creating a cozy atmosphere in your home or adding a touch of sophistication to any room. |
| J036 | supported | unsupported | For best results, hand wash these pans to maintain their performance and longevity. |
| J049 | supported | unsupported | Compatible with standard 7-gallon trash bags. |
| K006 | supported | unsupported | Keep out of direct sunlight to protect the print. |
| K022 | supported | unsupported | Its beautiful indigo hue brightens the room with color. |
| K030 | supported | unsupported | Stain-resistant polyester fabric on hardwood pine frame |
| K032 | supported | unsupported | Sturdy construction, durable fabric and reversible cushions allow this piece to withstand years of fun with friends, family and pets. |
| K033 | unsupported | supported | Easy assembly in less than 15 minutes; just screw in legs |
| K094 | supported | unsupported | Acid-free plastic keeps documents safe for archiving. |
