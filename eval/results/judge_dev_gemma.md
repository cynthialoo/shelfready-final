# Fact reviewer baseline: gemma3:4b (vote) (dev split, 118 sentences)

**Labels are AI annotations** (a draft and two blind passes by an AI assistant, resolved by majority; human spot check pending unless stated). They are not independent human annotations.

- Judge prompt: `backend/factcheck.py` JUDGE_SYSTEM v3-2026-11-18; temperature 0; one call per product and model; fully backed sentences skipped; quoted words verified
- Precision (unsupported): 0.72  Recall: 0.47  F1: 0.57
- False-positive rate on supported sentences: 7/74 = 9%
- Subjective sentences were labelled: {'supported': 0, 'unsupported': 0, 'subjective': 6, 'unverified': 0, 'missing': 0}
- Time: 161 s in total, 1.4 s per sentence

| Case type | Correct |
|---|---|
| Bed | 3/5 |
| Chair / Dining | 5/6 |
| Chair / Recliner | 5/5 |
| Headboard | 3/5 |
| Office / Folders | 4/5 |
| Sofa | 6/10 |
| Stool | 4/5 |
| Table | 4/5 |
| Wall Art | 8/10 |
| combination | 4/4 |
| inference | 4/4 |
| invented_certification | 1/1 |
| invented_compatibility | 1/2 |
| invented_count | 1/1 |
| invented_performance | 2/2 |
| mixed_eco | 0/2 |
| mixed_eco_certification | 0/1 |
| mixed_health_safety | 2/3 |
| mixed_performance | 1/3 |
| mixed_warranty | 1/1 |
| mixed_wrong_number | 1/4 |
| paraphrase | 3/3 |
| subjective | 6/6 |
| supported_with_opinion_word | 8/9 |
| unit_conversion | 3/4 |
| unit_format | 3/3 |
| use_case_inference | 4/4 |
| verbatim | 2/2 |
| wrong_color | 1/1 |
| wrong_material | 1/1 |
| wrong_number | 0/1 |

## Sentences the judge got wrong

| id | label | judge | sentence |
|---|---|---|---|
| J002 | unsupported | supported | The raised bezel protects the screen from scratches and damage, while the soft-grip coating ensures a secure hold. |
| J003 | unsupported | supported | The covered buttons ensure easy access and prevent accidental presses. |
| J014 | unsupported | supported | Hand-tufted Rivet Red Mosaic Wool Rug, 7'10" x 11", perfect for any room. |
| J015 | unsupported | supported | Measuring 7'10" x 11", it's perfect for living rooms, bedrooms, or any space where a pop of color and texture is desired. |
| J021 | supported | unsupported | Measures roughly 2.4 x 3.4 meters. |
| J023 | unsupported | supported | Burns up to 2.5 hours each. |
| J024 | unsupported | supported | Each candle burns for approximately 2.5 hours, making them versatile for various occasions. |
| J034 | unsupported | supported | Round shape provides even heat distribution for perfect cooking every time. |
| J042 | unsupported | subjective | Eco-friendly, durable, compact design for efficient waste management. |
| J049 | unsupported | supported | Compatible with standard 7-gallon trash bags. |
| J050 | unsupported | supported | Made of recycled black plastic with a rolled rim. |
| J051 | unsupported | supported | Eco-friendly, BPA-free, 10 oz capacity. |
| J053 | unsupported | supported | Made from paper with PLA lining for durability and safety. |
| K002 | unsupported | supported | Hand-stretched canvas on wood. Ready to hang with hardware included. |
| K005 | unsupported | supported | Fade-resistant inks keep the colors vivid for years. |
| K020 | unsupported | supported | Free returns for 30 days. 3-year warranty. |
| K023 | unsupported | supported | Solid-wood frame with mortise-and-tenon construction and 8-guage sinuous spring support system, fully padded and upholstered with performance fabric |
| K024 | supported | unsupported | This item is made to order just for you. |
| K033 | unsupported | supported | Easy assembly in less than 15 minutes; just screw in legs |
| K040 | supported | unsupported | Not intended for outdoor use. |
| K049 | unsupported | subjective | The distressed white-wash finish makes them ideal for a modern farmhouse kitchen. |
| K057 | unsupported | supported | Polyster/linen blend fabric, down proof ticking, plywood frame |
| K059 | supported | unsupported | Machine-wash the slipcover on a gentle cycle. |
| K061 | unsupported | supported | Capable of withstanding loads of up to 225kg |
| K062 | supported | unsupported | Free from harmful chemicals and toxins to facilitate safe use |
| K089 | supported | unsupported | The tempered glass is shatterproof and safe around kids. |
| K094 | supported | unsupported | Acid-free plastic keeps documents safe for archiving. |
