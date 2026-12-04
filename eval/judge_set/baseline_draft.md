# Fact reviewer baseline: llama3.1:8b (dev split, 62 sentences)

**Labels are AI annotations** (a draft and two blind passes by an AI model, resolved by majority; human spot check pending unless stated). They are not independent human annotations.

- Judge prompt: `backend/factcheck.py` JUDGE_SYSTEM (unchanged); temperature 0; one call per product
- Precision (unsupported): 0.45  Recall: 0.87  F1: 0.60
- False-positive rate on supported sentences: 23/33 = 70%
- Subjective sentences were labelled: {'supported': 0, 'unsupported': 1, 'subjective': 5, 'missing': 0}
- Time: about 50 s for the dev split without cache (0.8 s per sentence); this run reused cached answers

| Case type | Correct |
|---|---|
| combination | 1/4 |
| inference | 3/4 |
| invented_certification | 1/1 |
| invented_compatibility | 2/2 |
| invented_count | 1/1 |
| invented_performance | 2/2 |
| mixed_eco | 2/2 |
| mixed_eco_certification | 1/1 |
| mixed_health_safety | 1/3 |
| mixed_performance | 2/3 |
| mixed_warranty | 1/1 |
| mixed_wrong_number | 4/4 |
| paraphrase | 0/3 |
| subjective | 5/6 |
| supported_with_opinion_word | 2/9 |
| unit_conversion | 0/4 |
| unit_format | 1/3 |
| use_case_inference | 3/4 |
| verbatim | 0/2 |
| wrong_color | 1/1 |
| wrong_material | 1/1 |
| wrong_number | 1/1 |

## Sentences the judge got wrong

| id | label | judge | sentence |
|---|---|---|---|
| J001 | supported | unsupported | Slim and lightweight, only 21g |
| J003 | unsupported | supported | The covered buttons ensure easy access and prevent accidental presses. |
| J006 | supported | unsupported | Fits iPhone 8 Plus and 7 Plus perfectly |
| J007 | supported | unsupported | At only 21 grams, it's lightweight and won't add bulk to your device. |
| J009 | supported | unsupported | Black polycarbonate case with a soft-grip coating, weighing under an ounce. |
| J011 | supported | unsupported | 100% wool pile with canvas backing for durability. |
| J017 | supported | unsupported | Made in India, this rug is both beautiful and durable, adding warmth and character to your decor. |
| J018 | supported | unsupported | Rivet Red Mosaic Rug, Tribal Wool Area Rug, 7'10 x 11 ft, Hand-tufted Red |
| J021 | supported | unsupported | Measures roughly 2.4 x 3.4 meters. |
| J026 | supported | unsupported | Each candle is made from high-quality wax and measures 3.7 cm in diameter and 1.2 cm in height. |
| J028 | supported | unsupported | Solimo Unscented Wax Tealight Candles, a set of 100 white round candles, offer a clean and elegant lighting solution. |
| J032 | supported | unsupported | Made from hard-anodized aluminum for durability. |
| J034 | supported | unsupported | Round shape provides even heat distribution for perfect cooking every time. |
| J035 | supported | unsupported | Hand wash recommended; not dishwasher safe. |
| J036 | supported | unsupported | For best results, hand wash these pans to maintain their performance and longevity. |
| J038 | supported | unsupported | Stone & Beam Fry Pan Set, 10 & 12 Inch, Dark Grey |
| J041 | supported | unsupported | A 10-inch and a 12-inch pan, about 25 cm and 30 cm across. |
| J044 | supported | unsupported | Rolled rim design adds strength and durability, ensuring long-lasting performance. |
| J045 | supported | unsupported | Each basket holds up to 7 gallons, making them ideal for everyday use. |
| J047 | supported | unsupported | Perfect for kitchens, bathrooms, offices, or facilities, these waste baskets are a practical and stylish addition to your storage needs. |
| J048 | subjective | unsupported | Each basket provides ample storage for waste management needs, ensuring a clean and organized environment. |
| J052 | supported | unsupported | 500 high-quality, 10 oz paper cups for hot beverages. |
| J053 | unsupported | supported | Made from paper with PLA lining for durability and safety. |
| J056 | unsupported | supported | Made from white paper with a PLA lining, these cups are designed to safely hold hot liquids. |
| J058 | supported | unsupported | Designed for hot liquids |
| J059 | supported | unsupported | AmazonBasics Hot Paper Cups, 500-Count, 10 oz, White, PLA Lining |
| J060 | supported | unsupported | Each cup holds about 296 ml. |

## Comparison: same prompt, other models (dev split, final AI labels)

qwen2.5:7b also writes the copy, so it should not be the reviewer (self-grading); it is shown only for reference.
Times are from the first run without cache.

| Judge model | Precision | Recall | F1 | False positives on supported | Time |
|---|---|---|---|---|---|
| llama3.1:8b (current) | 0.45 | 0.87 | 0.60 | 23/33 (70%) | 50 s |
| qwen2.5:7b (writer, reference only) | 0.79 | 0.65 | 0.71 | 4/33 (12%) | 58 s |
| mistral:7b | 0.77 | 0.43 | 0.56 | 3/33 (9%) | 62 s |

Reading: with the current "be strict" prompt, llama3.1:8b flags most correct sentences and mistral:7b misses most
invented claims. None meets the target (precision >= 0.90, recall >= 0.80). The holdout split has not been run.
