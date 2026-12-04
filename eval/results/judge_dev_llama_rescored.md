# Fact reviewer baseline: llama3.1:8b (vote) (dev split, 118 sentences)

**Labels are AI annotations** (a draft and two blind passes by an AI assistant, resolved by majority; human spot check pending unless stated). They are not independent human annotations.

- Judge prompt: `backend/factcheck.py` JUDGE_SYSTEM v3-2026-11-18; temperature 0; one call per product and model; fully backed sentences skipped; quoted words verified
- Precision (unsupported): 0.71  Recall: 0.76  F1: 0.73
- False-positive rate on supported sentences: 11/74 = 15%
- Subjective sentences were labelled: {'supported': 1, 'unsupported': 1, 'subjective': 4, 'unverified': 0, 'missing': 0}
- Time: 201 s in total, 1.7 s per sentence

| Case type | Correct |
|---|---|
| Bed | 4/5 |
| Chair / Dining | 6/6 |
| Chair / Recliner | 5/5 |
| Headboard | 3/5 |
| Office / Folders | 4/5 |
| Sofa | 7/10 |
| Stool | 5/5 |
| Table | 5/5 |
| Wall Art | 8/10 |
| combination | 4/4 |
| inference | 4/4 |
| invented_certification | 1/1 |
| invented_compatibility | 2/2 |
| invented_count | 1/1 |
| invented_performance | 2/2 |
| mixed_eco | 1/2 |
| mixed_eco_certification | 1/1 |
| mixed_health_safety | 2/3 |
| mixed_performance | 1/3 |
| mixed_warranty | 1/1 |
| mixed_wrong_number | 2/4 |
| paraphrase | 2/3 |
| subjective | 5/6 |
| supported_with_opinion_word | 8/9 |
| unit_conversion | 3/4 |
| unit_format | 3/3 |
| use_case_inference | 2/4 |
| verbatim | 2/2 |
| wrong_color | 1/1 |
| wrong_material | 1/1 |
| wrong_number | 1/1 |

## Sentences the judge got wrong

| id | label | judge | sentence |
|---|---|---|---|
| J002 | unsupported | supported | The raised bezel protects the screen from scratches and damage, while the soft-grip coating ensures a secure hold. |
| J003 | unsupported | supported | The covered buttons ensure easy access and prevent accidental presses. |
| J014 | unsupported | supported | Hand-tufted Rivet Red Mosaic Wool Rug, 7'10" x 11", perfect for any room. |
| J015 | unsupported | supported | Measuring 7'10" x 11", it's perfect for living rooms, bedrooms, or any space where a pop of color and texture is desired. |
| J019 | supported | unsupported | Ideal for those who appreciate the artistry of handcrafted pieces. |
| J021 | supported | unsupported | Measures roughly 2.4 x 3.4 meters. |
| J036 | supported | unsupported | For best results, hand wash these pans to maintain their performance and longevity. |
| J037 | supported | unsupported | Ideal for even heat distribution and easy cleaning, these fry pans are a must-have for any cooking enthusiast. |
| J047 | supported | unsupported | Perfect for kitchens, bathrooms, offices, or facilities, these waste baskets are a practical and stylish addition to your storage needs. |
| J048 | subjective | unsupported | Each basket provides ample storage for waste management needs, ensuring a clean and organized environment. |
| J050 | unsupported | supported | Made of recycled black plastic with a rolled rim. |
| J053 | unsupported | supported | Made from paper with PLA lining for durability and safety. |
| K002 | unsupported | supported | Hand-stretched canvas on wood. Ready to hang with hardware included. |
| K005 | unsupported | supported | Fade-resistant inks keep the colors vivid for years. |
| K024 | supported | unsupported | This item is made to order just for you. |
| K032 | supported | unsupported | Sturdy construction, durable fabric and reversible cushions allow this piece to withstand years of fun with friends, family and pets. |
| K034 | supported | unsupported | Measures 43 x 81 x 38 inches. |
| K055 | unsupported | supported | Compatible with most bolt-on bed frames. |
| K059 | supported | unsupported | Machine-wash the slipcover on a gentle cycle. |
| K062 | supported | unsupported | Free from harmful chemicals and toxins to facilitate safe use |
| K094 | supported | unsupported | Acid-free plastic keeps documents safe for archiving. |
