# ShelfReady week 1 notes

## Platform rule verification (2026-11-14)

Profile checked: `backend/profiles/walmart.yaml`.
Sources (Walmart Marketplace Learn, read 2026-11-14):

- [Product Detail Page: overview](https://marketplacelearn.walmart.com/guides/Item%20setup/Item%20content,%20imagery,%20and%20media/Product-Detail-Page:-overview) (PDP)
- [Product detail page: Image guidelines & requirements](https://marketplacelearn.walmart.com/guides/Item%20setup/Item%20content%2C%20imagery%2C%20and%20media/Product-detail-page:-Image-guidelines-&-requirements) (Images)

| Rule in walmart.yaml | Official rule | Source | Status |
|---|---|---|---|
| `title.max_chars: 150` (hard) | Product name at most 150 characters; no all caps, no special characters, no promotional claims | PDP | Matches. All caps, special characters and promotional claims are only described in `note`; they are not checked yet |
| `key_features.count: 5`, `max_chars_each: 80` (soft) | 3 to 10 key features, each at most 80 characters | PDP | Approximation (see below). The 80-character limit matches |
| `description.min_chars: 900` (soft) | One paragraph, at least 150 words, no bullet or numbered lists | PDP | Approximation (see below). The "one paragraph, no lists" rule is not checked yet |
| `main_image.background: "#FFFFFF"`, `allow_text: false` | Seamless white background (RGB 255, 255, 255); no watermark or logo | Images | Matches |
| `main_image.min_width/min_height: 1500` | Square 1:1 image; at least 1500 x 1500 px for zoom, 2200 x 2200 px recommended; max 5 MB | Images | Matches the minimum. 1:1 ratio, the 2200 px recommendation and the 5 MB limit are not in the profile yet (main image work starts in week 2) |
| `banned_words` | Walmart bans promotional claims in content | PDP | See "Banned words" below |

### Two deliberate approximations

1. **`count: 5` instead of "3 to 10".** The profile format can only express an exact count, so ShelfReady always writes 5 key features. 5 is inside Walmart's 3 to 10 range, so the output is always valid.
2. **`min_chars: 900` instead of "at least 150 words".** The checker counts characters, not words. An English word averages about 6 characters including the space, so 150 words is about 900 characters. This can be wrong in both directions, so the rule is soft (yellow) rather than hard.

Both are soft rules. Week 2 plan: add `min_count` / `max_count` for list fields and `min_words` for text fields, then make both rules exact.

### Banned words

- **Retailer names are not in `banned_words`.** Walmart forbids naming other retailers (Walmart, Amazon, ...) unless the name is part of the brand. `banned_words` is a plain substring match, so adding `amazon` would wrongly flag brands such as "Amazon Basics". This rule needs the brand from the fact card to exclude it, so it is left for the week 2 fact checks. Only the unambiguous phrase `amazon exclusive` is banned.
- **`limited time` was added on 2026-11-14.** This word is ShelfReady's own addition under Walmart's general ban on promotional claims. It is not quoted from Walmart's page. Test: `POST /check` with platform `walmart` and title "Acme Stainless Steel Tumbler, 40 oz, Limited Time Deal" returned score 85, status red, issue `Product name contains the banned word "limited time"`. Matching is case-insensitive.

### Not re-verified today

The Amazon rules in `amazon.yaml` (75-character title, 125-character Item Highlights, main image rules) were last verified on 2026-11-13 and were not re-checked today.

## Local model test (2026-11-14)

Setup: Ollama 0.40.16 on a Mac with 48 GB RAM. Vision model `qwen2.5vl:7b` (6.0 GB), text model `qwen2.5:7b` (4.7 GB).
API started with `MODE=local OLLAMA_URL=http://localhost:11434 uvicorn backend.main:app` (no Docker).
Input per product: one ABO main image (256 x 256 px) plus the brand as seller input. No description, so dimensions, weight and capacity should stay empty.

### Exercise D: fact card extraction on 5 photos

| Item | Ground truth (products.json) | Model output | Right | Wrong / notes | Time |
|---|---|---|---|---|---|
| B07RQMRZH6 wall mirror | Mirror; color Brass; material brass | All photo fields empty; key features "wooden frame, rectangular, plain, simple" | none | Returned empty strings for every field (followed "leave empty if unsure" too strongly). "Wooden frame" is wrong (brass trim) | 5.9 s (first call) |
| B07HGW1KMW paper cup | Cup; White; Paper | "AmazonBasics Paper Cup"; White; Paper | type, color, material | none | 4.4 s |
| B01I48LRIS phone case | Phone case; Black; Polycarbonate | "AmazonBasics Phone Case"; Black; material "Unknown" | type, color | Wrote the string "Unknown" instead of leaving the field empty | 3.9 s |
| B0719STLRW wool rug | Rug; Red; wool | "Rivet Rug"; Red; "Textile" | type, color | Material too generic (textile vs wool) | 4.2 s |
| B07BG61THW fry pan set | Fry pan; color "Aluminum"; aluminum | "Stone & Beam Frying Pans"; Black; "Non-stick coating" | type | Material wrong (coating, not aluminum). Color: the ground truth "Aluminum" is not really a color; black is plausible for a non-stick pan | 4.2 s |

Summary: product type right 4/5, color right 4/5 (the 5th is a ground-truth problem), material right 1/5 and partly right 1/5.
**No invented values:** dimensions, weight and capacity stayed empty in all 5 cases, as designed.
Problems to fix in week 2:
- The model sometimes writes "Unknown" instead of leaving the field empty. Treat "unknown" / "n/a" as empty in code.
- One image returned no fields at all. Retry once with a simpler prompt when every photo field is empty.

### Exercise H: model vs ground truth (3 items)

| Item | Color: truth / model | Material: truth / model |
|---|---|---|
| B07HGW1KMW paper cup | White / White (correct) | Paper / Paper (correct) |
| B0719STLRW wool rug | Red / Red (correct) | wool / Textile (too generic) |
| B07BG61THW fry pan set | Aluminum / Black (ground truth is a material, not a color) | aluminum / Non-stick coating (wrong) |

Image resolution: all ABO "small" images are 256 x 256 px. Color is easy to read at this size. Material is not: wool vs other textiles, or the aluminum body under a non-stick coating, needs more detail or the seller's description. Week 3 should use the larger ABO images, or count material as a seller-confirmed field.
Ground truth is noisy too: several Stone & Beam items list material "stone" (the brand name), and one lists color "Aluminum". The week 3 evaluation needs a cleaned answer key.

### First real copy generation (Amazon + Walmart)

| Product | Time (both platforms) | Amazon check | Walmart check |
|---|---|---|---|
| Paper cup | 14.9 s | 100, green (title 69 chars) | 95, yellow: description 633 chars, under 900 |
| Wool rug | 10.3 s | 100, green (title 74 chars) | 95, yellow: description 649 chars, under 900 |

- Valid JSON every time; no timeouts; no title over its limit (title phrases joined by code).
- **Walmart descriptions are too short.** The model writes about 630 to 650 characters even though it is asked for at least 900. Week 2 rewrite loop should send the failure reason back.
- **Repeated keywords in Walmart titles:** "Paper Cup, White Paper Cup", "Rivet Red Rug ... Rivet Rug". Walmart forbids repeated keywords. This is not checked yet; add a check in week 2.
- **Unsupported claims:** "made from high-quality paper ... durable", "eco-friendly" are not in the fact card. This is what the week 2 fact checker must catch.
- Odd phrasing: "Home Decor Enthusiasts" inside a title.

## Exercise I: bestseller terms (Appliances)

File: `data/processed/bestsellers_Appliances.json`, 55 leaf categories, from 77,777 Appliances products.

Meaningful attributes (useful hints for copy):
- Water Filters: `nsf certification`, `food-grade materials`, `filter material`, `recommended change`, `third-party laboratory` (testing)
- Range Hoods: `carbon filter`, `permanent filters`, `ducted ductless`, `ductless convertible`, `remove smoke`, `cooking odors`, `grease oil`
- Refrigerators: `mini fridge`, `quiet`, `lock`, `safety` (child locks)

Noise:
- Generic words: `go`, `while`, `set`, `designed`, `comes`, `home`, `new`, `needs`, `purchase`, `instead`, `ease`
- Part numbers: `wpw10339442`, `dg64-00473b` (Knobs)
- Brand names: `broan-nutone`, `whirlpool range`
- Seller boilerplate repeated by one seller: Ice Makers top terms are `please check`, `check dimension`, `confirm fits`, `item weight` (lift 16 to 18); Knobs has `won match`, `match color`, `middle part`
- Fragments: `vary based`, `area micropores`, `selected coconut`

Proposed week-2 filtering rule:
1. Drop terms whose words are all stopwords or generic verbs (extend the stopword list with the words above).
2. Drop terms that look like part numbers: any token mixing letters and digits, e.g. regex `\b(?=\w*\d)(?=\w*[a-z])[\w-]{5,}\b`.
3. Drop terms that contain a brand name from the `brand` column.
4. Require each term to appear in bestsellers from at least 3 different brands. This removes single-seller boilerplate such as the Ice Makers "please check dimension" text.
5. Keep only terms that also appear as a value in product attributes/details where possible, so hints are product attributes rather than marketing phrases.

## 2026-11-17: changes after the review package

Base: our handoff plus our A, B and C patches (`judge-test-set` state, 127 tests). All tests: 148 passed.

- **Ounces** (`factcheck._unit`): "ounce/ounces" are treated like "oz" (weight or capacity), so "holds 40 ounces"
  matches a 40 oz capacity instead of being flagged as an unsupported weight.
- **Judge scoring** (decision 7): judge findings are "please review": together at most `JUDGE_PENALTY_CAP`
  (10) points per listing, never must-fix, never sent to automatic repair. Rule-layer issues score as before.
- **Judge structure**: the judge quotes the unsupported words; a finding is kept only if the quoted words are in
  the sentence, are not only opinion words and are not already on the fact card. Verdicts are matched by sentence
  number, not by order. Sentences whose words are all on the fact card are not sent (negations and new numbers
  always are). `JUDGE_MODELS=a,b,c` enables a majority vote; `eval/exp_judge.py --model a,b,c` measures it with the
  same code path. Prompt `v2-2026-11-17` encodes the agreed boundary rules; its final wording and the model choice
  (decision 8) wait for the human-labeled test set v2.
- **Optimize** (decision 10): the web page runs a quick AI shopper estimate by default (2 questions x 1 model x 2
  orders, `QUICK_SHOPPER_*`), shows progress and labels the result "quick estimate". `split=final` and
  `eval/exp_shopper.py` always run the full simulation.
- **Walmart word minimum** (decision 12): a short description is explained by its cause. With fewer confirmed facts
  than `min_words / WORDS_PER_FACT`, the seller is asked to add facts and repair skips the field (it could only pad);
  otherwise repair and generation are told to give each confirmed fact its own sentence, without filler.
- **Bestseller references**: match the bestseller leaf category first, then the closest bestsellers in it; no
  references when nothing is similar ("No similar bestsellers found for this category"). Common terms drop digits
  (part numbers, sizes), brand names, generic words and terms used by fewer than 3 brands
  (`build_bestsellers.py --min-brands`). Terms the confirmed facts cover are stated clearly; the others are shown to
  the seller only. The edit page lists the references used. `eval/exp_copy.py --arms facts_norag,facts_rag`
  compares with and without references.

## 2026-11-18: judge test set v2, team rules, partial regeneration, editorial theme, judge model comparison

- Judge test set v2 (195 sentences; v2 part labeled by three team members, majority + team decisions); team rules
  in `eval/judge_set/LABELING_GUIDE.md`; judge prompt v3 and generation prompt gen-v4 follow them.
- Per-item editing with Keep ticks; "Keep N ticked, rewrite the other M" rewrites only unapproved items; auto-repair
  never changes approved text.
- Editorial theme (team choice, style 07).
- Judge verification: converted numbers count as backed; quotes with fixed typos still match.
- Judge model comparison on the dev split: `report/judge_comparison_2026-11-18.md` (llama3.1:8b alone: precision
  0.71, recall 0.76).

## 2026-11-20: rule v4 in the reviewer and the generator

Test set v3 (all human labels; J014/J015 unit error by team decision). Dev split, 118 sentences, llama3.1:8b,
saved predictions rescored (`exp_judge --combine`, `--no-rules` for the model alone).

| Reviewer | P | R | F1 | TP/FP/FN |
|---|---|---|---|---|
| B0: prompt v3, old post-processing | 0.75 | 0.79 | 0.77 | 30/10/8 |
| prompt v3 + claim lexicon + quantity checks | 0.81 | 1.00 | 0.89 | 38/9/0 |
| prompt v4 alone (no rules) | 0.70 | 0.87 | 0.78 | 33/14/5 |
| prompt v4 + paired examples + rules + post-processing (**chosen**) | 0.84 | 1.00 | 0.92 | 38/7/0 |

- Prompt v3 + rules + post-processing scores 0.86/1.00/0.93, but prompt v3 quotes dev sentences (8-gauge,
  21,000 cycles, weather-resistant wall art), so that score is inflated. Prompt v4 uses invented examples only.
- The lexicon was written while looking at dev errors; recall 1.00 is optimistic until holdout (once, after 11/29).
- Remaining 7 false positives are benefit wording (hand wash for best results, stain-resistant polyester,
  acid-free keeps documents safe, years of fun); not tuned further.
- Generator prompt gen-v5 names the same claim types; `check_fields` uses the same lexicon (hard issue -> repair).
  On run 07 Walmart output and the 80 run-02 sentences, the lexicon found one hit (slip-resistant on a rubber
  mat), now treated as typical for rubber.

### Full flow after rule v4 (job 09, same 10 products x 3 platforms as run 02)

| | run 02 (11/18) | job 09 (11/20) |
|---|---|---|
| Score (95% CI) | 86.8 (80.8 to 91.7) | 95.7 (93.8 to 97.5) |
| Platform rules pass | 67% (Walmart 0/10) | 100% (Walmart 10/10) |
| Must-fix-free | 60% | 97% (29/30) |
| Attribute accuracy | 98.3% | 100% |
| Mean repair attempts | 0.67 | 0.07 |
| Needs manual review | 40% | 3% |

The one listing left ("12 Piece Set" for a card's "Pack of 12") was a checker false positive, fixed after the run
(pack counts now match in any wording). Part of the gain comes from checker fixes since run 02 (33"W, 10-ounce,
500 cups), not only from generation.

## 2026-11-21: AI shopper experiment (job 17 + 19, `eval/results/shopper_20261120-171236`)

Setup (frozen in `data/eval/shopper_setup.json` before the run): 22 of the 30 abo30 products have a matching
Home_and_Kitchen leaf in the reference data (206,452 real Amazon Reviews 2023 products, best rated 200 per leaf);
8 are excluded (earrings, pendant lights, folder, mat, phone case, handle, paper cup). Candidates: our Amazon copy +
9 same-leaf products, brands removed, 2 orders. Questions: 8 generic shopper needs per leaf written for the
experiment (the Amazon Q/A questions that map to these leaves are too few and mostly about accessories), split by a
fixed hash; 4 development and up to 4 held-out questions per product. Development models llama3.1:8b and gemma3:4b
drive the rewrite; mistral:7b is held out. Rewrite: add missing confirmed facts, else restate the same facts around
the development questions (shopper wording, conversions, use scenarios). Checked and repaired like generation.

| Top-3 rate | before | after | change (95% CI, paired bootstrap by product) |
|---|---|---|---|
| Development questions (used for the rewrite) | 43.2% | 47.0% | +3.8 pp (-3.1, +11.5) |
| Held-out questions, all 3 models | 42.9% | 39.0% | -3.9 pp (-6.9, -1.1); 4 better, 10 worse, 8 ties (sign test p=0.18) |
| Held-out questions, held-out model mistral:7b | 36.7% | 31.1% | -5.7 pp (-10.6, -1.1) |
| Chance (3 of 10) | 30% | | |

- New must-fix fact problems after the rewrite: 0 of 22 (deterministic checks).
- Two rewrites were cut at an unescaped inch mark (7'10", 81") and lost most of their text (rug 0.17 -> 0, sofa
  0.12 -> 0.06). Without them (20 products): held-out -3.1 pp (-6.2, -0.4). Fixed in generation (gen-v5.1:
  inches as "in"; a field cut at an inch mark keeps the old text); the two products are rerun (job 20).
- Reading: rewording the same facts helps on the questions it was tuned on, not on new questions or a new model.
  With thin fact cards, the AI shopper rank depends on the product and its competitors far more than on wording.

### Rerun of the two cut rewrites (job 20, `eval/results/shopper_20261121-rerun2`, final numbers for the report)

Both rewrites are now complete (inches written as "in"). Their "before" copy was also regenerated with gen-v5.1.
All 22 products:

| Top-3 rate | before | after | change (95% CI) |
|---|---|---|---|
| Development questions | 41.7% | 46.8% | +5.1 pp (-1.6, +12.2) |
| Held-out questions, 3 models | 41.9% | 39.4% | -2.5 pp (-5.6, +0.2); 5 better, 9 worse, 8 ties (p=0.42) |
| Held-out model mistral:7b | 35.6% | 31.1% | -4.5 pp (-9.1, -0.6) |

New must-fix fact problems: 0. Conclusion unchanged: no gain on new questions; a small loss with the held-out model.

## 2026-11-21: Home_and_Kitchen bestsellers

Whole Home_and_Kitchen file of Amazon Reviews 2023 (3,735,584 products) read; every product in the 16 leaf
categories of our evaluation products kept (154,531). Bestseller = top 5% by number of ratings in the leaf and
rating >= 4.3 (same proxy as Appliances; ratings approximate sales, data ends 2023). 15 leaves have bestsellers
(Bedroom Armoires: fewer than 5). Common terms now leave out function words, seller boilerplate (warranty,
guarantee, sold separately, returns) and bare units. Examples: Area Rugs 1,682 bestsellers (fuzzy, fluffy,
shaggy, machine wash, nursery); Wall Clocks 763 (analog, second hand, easy read, battery operated); Skillets 179
(pre-seasoned, nonstick frying, heats); Wall Art 51 (framed, ready hang).

Leaf matching for generation (`bestseller_info`): brand names removed from both sides (Amazon's own brands sell
sofas and beds alike and pulled 6 products into Sofas & Couches) and singular leaf names added: 21 of 22 covered
products now match the intended leaf (the wardrobe has no bestseller leaf); the 8 uncovered products match none.
Terms not on the card go to the "ask the seller" list only; they are never written into the copy.

## 2026-11-21: scene-image feasibility on the MacBook Pro (M1 Pro, 16 GB, MPS, SD 1.5 fp16, 512 px, 25 steps)

3 products (2 fry pans, 2 counter stools, a wall clock with printed numbers) x 3 methods, one image each.

| Method | Seconds per image (incl. loading the model) | Product similarity (DINOv2) | Colour shift Delta E00 | Fidelity check |
|---|---|---|---|---|
| Ours (background only, product pixels pasted back) | 50-53 (112 the very first time) | 0.9997-1.0 | 0.05-0.22 | 3/3 pass |
| ControlNet | 52-81 | 0.48-0.96 | 12.8-33.9 | 0/3 |
| img2img | 36-37 | 0.62-0.78 | 9.1-17.0 | 0/3 |

- Under the 2-minute limit, and our method keeps the product exact; the baselines redraw it (pans became wire
  baskets, the clock lost its face, the stools changed shape). Similarity of ours is high by construction, so the
  human preference test has to judge edges, shadow and scene quality.
- First run left a grey halo around the product: the mask grew 9 px before inpainting and that ring was never
  repainted. With 1 px (exact mask) the halo is gone on the clock and the stools; 1 px is now the default.
- Known limits: the product is always placed bottom-centre at a fixed scale; lighting is not matched; the contact
  shadow is a simple ellipse.
- Decision: keep scene images as a feature (not optional).

### Scene images for the human preference test (job 25, `eval/results/images_20261121-130535`)

10 products x 3 methods, one fixed background prompt per product (`data/eval/scene_prompts.json`), exact mask.

| Method | Product similarity (DINOv2, 95% CI) | Delta E00 | Fidelity check | Median seconds |
|---|---|---|---|---|
| Ours (paste) | 0.999 (0.998-1.000) | 0.25 | 10/10 | 57 |
| ControlNet | 0.63 (0.48-0.77) | 29.3 | 0/10 | 59 |
| img2img | 0.76 (0.65-0.85) | 10.5 | 0/10 | 40 |

These images are the scene part of the human evaluation survey (our shared survey handoff folder on the Desktop,
survey hosted on GitHub Pages + Google Apps Script, no sign-in).

## 11/21 afternoon: bestseller references and anti-homogenization

### Job 09 used synthetic reference data
`copy_20261120-153357/run.json` says `reference_data: synthetic demo data`. Job 09 (score 95.7) is a pipeline check,
not a reportable result. From job 26 on, runs use the real Amazon Reviews 2023 Home_and_Kitchen reference data
(`data/processed/reference`, `demo_or_synthetic: false`).

### Job 26 (10 abo30 products x 3 platforms, `copy_20261121-143459`, `homogeneity_20261121-150501`, `uniqueness_20261121-150553`)

| Arm | Score (95% CI) | Rule pass | Must-fix free |
|---|---|---|---|
| facts_norag (no bestseller examples) | 92.8 (87.3-96.3) | 97% | 90% |
| full (facts + RAG + checks + repair) | 95.7 (93.8-97.5) | 100% | 100% |

Not usable for the bestseller question:
- Only 2/10 products were shown any bestseller example: the leaf matched (Recliners, Sofas & Couches) but the
  example floor (TF-IDF 0.10) removed every example, since long feature lists keep scores at 0.04-0.05.
- Competitor leaf for 6/10 products was a catalog or brand page ("DYRP Catalog", "Drawings", "Kerr & Co.") with 1-5
  products, so similarity to competitors meant nothing.
- 4 of the first 10 abo30 products are outside Home & Kitchen (earrings, file folder, light fixture, paper cup).
- No copying: longest word run shared with any shown example was 6 words; 0 listings with >= 8.
- 5.2 rewrite moved mean similarity by -0.1% (target -20%), measured against the wrong competitors.

Fixes (backend/reference.py, backend/uniqueness.py): inside a matched leaf the example floor is 0.02; leaves with
< 20 products are skipped for leaf matching; leaf name weighted like the bestseller matcher; brand words stripped
before matching; colour/trim variants of the product (title word overlap > 0.6) are not competitors; pools over
5,000 products use the sparse index. Checked on real data before rerunning: 21/22 AI-shopper products get 3
examples, and the competitor leaf equals the frozen shopper leaf for 22/22.

### Web app walk-through (demo mode, `eval/ui_e2e_demo.py`)
Product -> fact card -> Amazon + Walmart -> Keep 1 item and rewrite the rest (kept text unchanged) -> scene images
-> edit and save -> check & export: no console or UI errors. Fixed: the "N image(s); 4 or more are recommended" note
was computed when the main image was made and did not count scene images made later; it is now refreshed after
each scene job.

### Jobs 27/29: 22 Home & Kitchen products x 3 platforms, real reference data
(`copy_20261121-171117`, `homogeneity_20261121-180001`, `uniqueness_20261121-180054`; job 27 stopped at product 13,
job 29 is the rerun with the retry fix)

20 of 22 products finished; 2 (wool rug B07B4WGHF2, wishbone chair B084T7TZDG) failed in every arm: qwen's JSON
was still invalid after 3 attempts (also after changing the seed). Bestseller examples were shown for 19/20
(mean 2.85 per listing; the armoire leaf has no bestseller file).

| Arm (60 listings) | Score (95% CI) | Rule pass | Must-fix free | Unsupported rate |
|---|---|---|---|---|
| facts_norag (no bestseller examples) | 94.9 (93.1-96.6) | 95.0% | 88.3% | 0.168 |
| facts_rag (examples, no checks) | 94.3 | - | - | - |
| full (examples + checks + repair) | 95.0 (93.5-96.4) | 96.7% | 91.7% | 0.163 |

- Showing bestseller examples does not change quality: facts_rag vs facts_norag per platform: Amazon 93.5 vs 92.5,
  Walmart 91.5 vs 94.0, own shop 97.75 vs 98.25. The checks + repair add the rest (Amazon 95.75).
- 5 full listings need manual review: 2 Walmart descriptions are short (66 and 73 words) and the product has too few
  confirmed facts to reach 150 words, so the system asks the seller instead of padding (by design); 3 kept a
  must-fix fact problem after one repair (e.g. "Made in the USA" with no origin on the card).
- Homogeneity (nomic-embed-text, ~20 same-leaf competitors each): mean similarity facts_norag 0.749, facts_rag 0.751;
  paired difference +0.0015 (95% CI -0.0009 to +0.0039). The examples do not make the copy look more like the
  competitors.
- Copying: share of 5-word sequences also found in the shown examples 0.05% (rag) vs 0.02% (no rag); longest shared
  run 5 words; 0 listings with a run of 8+ words.
- 5.2 uniqueness rewrite (Amazon, 20 products): mean similarity 0.7528 -> 0.7519, relative drop 0.1% (95% CI 0.0 to
  0.2%), target was 20%: NOT met. Fact consistency 95% -> 100%, basic-fact retention 100%. The rewrite only replaces
  generic bullets; the whole-listing embedding of a sofa stays close to other sofas, so this metric hardly moves.
  Report as a negative result; the 20% target was not realistic for whole-listing embeddings within one leaf.

### abo100 formal evaluation set (job 30, `data/eval/abo100/`)
22 dev (the Home & Kitchen products of abo30, used for tuning) + 78 test (new; Home & Kitchen types only, <= 3 per
type, 34 test types, seed 42, renewed listings / material "others" / colour-size variants excluded; lamps and light
fixtures excluded because the reference data has no lighting leaves). 100 original-size images (50 MB). Cleaning
changed 14 items (material words in the colour field, "spun_polyester" codes, brand words as material). Known raw
ABO noise remains (e.g. a wooden wall clock with material "Plastic"): team spot-check before the freeze. From now on
eval scripts default to abo100; the test split is used once, at the freeze.

### The 2 failed products (job 31, `copy_20261121-182345`)
With the retry fix (new seed; when cut off: double token limit, repeat penalty, higher temperature) both finish.
They are hard products: full arm 81.7, must-fix free 3/6. All 22 products together (66 listings per arm):
facts_norag 93.5 / rule 95.5% / must-fix free 84.8%; facts_rag 93.1 / 97.0% / 86.4%; full 93.8 / 97.0% / 87.9%.
Same conclusion: bestseller examples neither help nor hurt quality; checks + repair add a little.

### Web app with real models (job 32, built-in browser at localhost:8000)
- Step 1 failed: "Model qwen2.5vl:7b is not installed". `pull_models.command` never listed the photo model, so photo
  extraction had never run on this Mac. Added it to the pull list and downloaded it (job 33, 6 GB).
- Then every photo got HTTP 400 from Ollama. Photos are now downscaled to 1024 px RGB JPEG before the vision model
  (`VISION_MAX_SIDE`), and Ollama's own error text is shown. Works after that (job 34).
- Generate (Amazon, 45 s), Keep 3 items + rewrite 5 (kept text unchanged), Stable Diffusion scene images (2 images,
  about 2 min including model load, fidelity passed: DINOv2 0.998, Delta E 0.08), main image, check & export, all six
  export formats (text, CSV, ZIP, report, HTML, JSON-LD): OK.
- Fixed: rewritten bullets sometimes started with "- " (the model copied the list marker from the prompt): list
  items now lose leading bullet/number markers. Fixed: the check scope line showed "judge sentences: [object
  Object]". Changed the scene-image text ("optional, needs a GPU" -> about a minute each on this computer; scene
  images are a regular feature now). `start_shelfready.command` now starts with Stable Diffusion scene images on.

### Photo extraction, abo100 dev (22 products, original images, job 34, `extraction_20261121-195631`)
| Field | Right | Wrong | Empty | Unscorable | Accuracy on scored (95% CI) |
|---|---|---|---|---|---|
| Colour | 11 | 1 | 0 | 7 | 92% (65-99%) |
| Material | 8 | 4 | 1 | 6 | 67% (39-86%) |
| Product type | 9 | 10 | 3 | 0 | 47% (27-68%) |
No invented sizes or weights (0/22). Product type is scored by word overlap with ABO's type label, which is often
vague ("Home Furniture And Decor", "Janitorial Supply" for a waste bin); many "wrong" answers are reasonable names
(e.g. "bar stool" vs "Stool Seating"). Unscorable = the answer or the key has no recognised colour/material word
("Textured", "Woven", "Multicolored"). Test split (78) only at the freeze.

## 11/21 night: improvement round set-up, freeze run, leakage fix

- Web app with a real photo (stool B07B7B21QY): extraction 25 s, then confirm, generate Amazon (74 s incl. main
  image), score 95. Known soft false positive: the judge flags shopper keywords in search terms ("kitchen stool")
  that come from the confirmed use scenarios. Bestseller hints still show weak terms ("free", "easily").
- Leakage guard: 2 of the 100 evaluation ASINs are also in the Amazon Reviews 2023 reference data (B07FFQMLK9,
  B07VC8B7GP). The wastebasket was its own competitor / shopper candidate in earlier dev runs (1 of 22 products).
  Evaluation ASINs are now removed from the reference products and bestseller examples (`evaluation_asins()`).
  Job 36 (uniqueness v2) started before the fix.
- Improvement plan (research: GEO, E-GEO, CORE, permutation self-consistency, JaccDiv, Q-STRUM):
  our planning document "ShelfReady optimization plan, 2026-11-21" in the team folder "01 Progress and plan". Pre-registered adoption rules are in it and in the
  docstrings of `eval/exp_shopper_v2.py` and `eval/exp_uniqueness_v2.py`. Dev only; jobs 36, 37, 40.
- Freeze day: `eval/freeze_run.sh` (manifest, judge holdout + category holdout with and without rules, copy with
  zero-shot, checker, retry, homogeneity, extraction, shopper, uniqueness). Rehearsal on 3 dev products = job 39.
  Test-split shopper/uniqueness product set frozen now: `data/eval/abo100/freeze_setup_test.json` (47 of 78 test
  products whose leaf has the written shopper questions).
- For the team (team folder "02 Labeling and evaluation"): answer-key check sheet for the 78 test products (23 rows with automatic hints first),
  20 generated sentences to label (`eval/human/c20_generated_2026-11-21.jsonl` holds them for scoring the judge),
  usability kit (facilitator script, product sheets, manual template, record sheet with SUS formulas).
- README tested from a fresh copy (venv, tests 180 passed, frontend build, demo server, the README API calls);
  added reference-data and reproduce-the-evaluation sections; scene images no longer described as optional.

## 11/22: improvement round results (dev, pre-registered rules)

### AI shopper v2 (`shopper2_20261121-230803`, 22 products, held-out questions, 3 models, 2 orders, lean prompt)
| Variant | Top-3 (held-out) | Change vs base (95% CI) | mistral | New must-fix | Facts in first 700 chars |
|---|---|---|---|---|---|
| base | 35.1% | - | 42.0% | 0 | 42% |
| v0 (11/20 question rewrite) | 36.5% | +1.3 (-2.8 to +5.9) | 47.7% | 2 | 35% |
| s1 front-loading (no model) | 28.8% | -6.3 (-10.9 to -2.3) | 40.5% | 0 | 77% |
| s2 E-GEO instruction | 33.3% | -1.8 (-6.5 to +2.6) | 39.8% | 4 | 40% |
| s3 meta-optimized instruction | 38.4% | +3.3 (-2.9 to +9.4) | 45.8% | 9 | 40% |
- Test-retest of the unchanged listing (independent orders): 32.9% vs 35.1%, difference -2.2 (-9.2 to +4.0); the mean
  absolute per-product difference is 11 points. Differences of a few points are within measurement noise.
- Meta-optimization (8 train products, dev questions, llama): base 43.8%, E-GEO instruction 59.4%, iteration 1 68.8%
  (kept), iteration 2 57.8%. The gain on the tuning questions does not carry to held-out questions (+3.3, CI crosses 0),
  and the optimized instruction ("use the shoppers' exact words") added 9 new must-fix fact problems: optimizing for
  the ranker pushes the writer toward unsupported claims.
- Front-loading nearly doubles the facts a shopper sees (42% -> 77%) and still lowers the top-3 rate: visibility of
  the few facts we have is not the bottleneck.
- Decision (pre-registered): no variant adopted. The freeze run keeps SHOPPER_VARIANTS=base,v0 (current method vs
  base) on the 47 covered test products.

### Anti-homogenization v2 (`uniqueness2_*`, 22 products, Amazon)
- u1 contrastive rewrite NOT adopted: centered similarity -0.0008 (CI -0.0023 to +0.0003), generic-claim share 0.0
  change, 6 new must-fix problems. It does cut shared 3-grams with competitors (4.5% -> 3.2%, CI below 0).
- u0 (current rewrite) moves rarely stated facts into the first 700 characters: 41% -> 80% (+39 points, CI +26 to
  +53), 0 new must-fix, retention 100%. Whole-listing similarity -0.1% as before. (Job 36 ran before the leakage fix;
  1 of 22 products had itself among its competitors.)

### Freeze rehearsal (`freeze_dev_20261122-1601`, 3 dev products) and Docker
- Every step exit 0: tests, judge dev (0.84 / 1.00 / 0.92, same as 11/20), copy (zero-shot 45.6, facts_norag 97.8,
  full 96.7 on these 3 products), checker (66/66 planted errors found, 0 false alarms on 36 legitimate cases), retry,
  homogeneity, extraction, shopper, uniqueness. Estimated test-split run: about 10-11 hours.
- Judge report header now states the real label source (all labels by people) instead of the old "AI annotations".
- Docker (job 41): clean copy without data, `docker compose up --build` 13.7 min first build, /health ok, /docs 200,
  page 200, product -> pipeline (Amazon 100, Walmart 85, custom 100 in demo mode) -> ZIP export 200.

## 2026-11-23

### Pre-freeze fixes
- Demo Walmart 85: not a bug. The Docker check called /pipeline without confirming the sample card, so only the
  confirmed facts were usable and the description had 91 words (< 150); the check correctly asked for more facts.
  With every sample fact confirmed: Amazon 100, Walmart 100 (165 words), custom 100. Added
  `POST /products/{id}/facts/confirm` (the API twin of "Confirm all filled values", optional `keys`) and a README
  note so the instructor's API run confirms first. Template still never pads.
- Bestseller hints: weak words ("free", "easily", "please", "however", ...) added to `GENERIC_TERMS`; phrases that
  start or end on a function word ("turn when", "inches but", "easily swap") dropped. Tests 183 passed.

## 2026-11-24

### Branches and what changed (pushed to GitHub; `main` merged on 11/24 evening, latest `c941118`)
- Common start `pre-freeze-2026-11-24` = the 11/23 code (183 tests).
- Web page: AI shopper marked Experimental with a note that results vary and rewriting did not reliably raise the
  top-3 rate (also in README Limits); demo-card values the user did not type are tagged "Sample" instead of
  "Seller"; fact-card completeness hint ("N confirmed facts; Walmart needs about 8 to reach its word minimum without
  filler"), counted like the word-minimum check; `completeness` in the product responses, `facts_recommended` per
  platform.
- Experiments (supplementary, dev only, not in `eval/freeze_run.sh`): `card_from_item(features=True)` builds
  `FeatureItem`s (plain dicts crashed the backend); `card_at_level` L0-L3; `eval/exp_facts_curve.py`;
  `exp_uniqueness_v2` gains `--features 5`, `--competitors-from-base`, `--variants`, `--reseed`;
  `shopper.evaluate_pointwise`, `visible_facts_v2`, `frontload_semantic` (variant s1b),
  `eval/exp_shopper_pointwise.py`, `eval/human/shopper_calibration.py`.

### 2-product trial of the fact-count curve (commit `abeb80b`, dev, L1/L3, MODE=local) - not reportable
- L3 - L1 top-3 +0.056 (95% CI -0.22 to +0.33); L1 per-product retest difference 0.139; L3 had 6 more fact errors.
- Wardrobe `B07B3XXD3P`, L3 Amazon listing: centimeters written as inches and H/W/D order mixed up. The checks caught
  it, but the unrepaired text went to the shoppers. Fix (`d126813`): each level is checked and, like the web app,
  repaired when a must-fix problem is found; the counts before repair are kept ("as_generated"). `--no-repair`
  measures the listing as generated. Note: L1 is therefore the repaired L1, which equals the `base` of
  `exp_shopper_v2` whenever L1 has no must-fix problem.

## 2026-11-25

### Code check of `main` `c941118` (downloaded snapshot, SHA-256 1a0f617a...)
- 198 tests pass (demo mode); frontend builds.
- Added: `exp_facts_curve` summary has a `decision` block that applies the reading below criterion by criterion;
  products whose top-3 rate is missing at a level (every shopper call failed) are left out instead of counted as 0;
  `n_facts_ui` (the web page's count) next to `n_facts` so the curve translates into the recommended number;
  `eval/compare_runs.py` pairs two uniqueness2 runs product by product. 201 tests.

### Pre-registered readings (written before any 22-product run of these analyses)
All are supplementary analyses on the 22 development products, added after the 11/21-22 improvement round. The main
measures and `eval/freeze_run.sh` are unchanged.
- Fact-count curve (`exp_facts_curve`, L3 vs L1): "more facts help" only if the change is > 0, its 95% interval is
  above 0, the change is larger than the measurement noise (largest absolute bound of the 95% interval of the L1
  retest difference, a mean over the same products), mistral alone is not worse (change >= 0), and the final L3
  listings have no more must-fix fact problems than L1. Otherwise: "adding facts did not reliably raise the top-3
  rate". The stricter per-product reading (change > mean absolute per-product retest difference) is reported next
  to it, not used for the decision. 22 products can detect about 8-10 points; smaller effects read as "not seen".
  Recommended fact count: the smallest level after which the next level adds < 2 points with an interval crossing 0
  and the Walmart pass rate and score stop rising; reported as a conservative whole number, using `n_facts_ui`.
- Uniqueness retest (`--features none` vs `--features 5`, both `--competitors-from-base --variants base,u0`):
  descriptive only, read with `eval/compare_runs.py` (paired by product); `rare_visible_share` is not comparable
  between the two (different number of facts).
- Pointwise scoring (`exp_shopper_pointwise`): usable as a supplementary measure if the mean absolute per-product
  retest difference of the percentile is at most 0.055 (half of the top-3 rate's 0.11) and no model puts 60% or
  more of its scores on one value. It never replaces the held-out top-3 rate.
- Corrected front-loading s1b: the 11/21 adoption rules (held-out change > 0 with CI lower bound > -1 point,
  mistral not worse, 0 new must-fix problems, larger than the retest difference). Adopted into the product only if
  the whole team agrees before 11/28 noon.
- Calibration (`shopper_calibration`): a model at >= 80% of the people-vs-people agreement is a believable ruler;
  near 0.30 the shopper results are reported as exploratory. A strong model is reported next to the small ones.

## 11/25 afternoon: axis labels on sizes (found in the 2-product trial, before any 22-product run)

- Trial on 2 dev products (facts_curve_20261125-130916, not reported): the wardrobe B07B3XXD3P listing wrote
  "50.0 x 150.0 x 178.0 cm (H x W x D)". The fact card only has "50.0 x 150.0 x 178.0 centimeters" with no order;
  the real product is H 178 x W 150 x D 50. The numbers match the card, so the checker reported 0 fact errors.
- Fix (`factcheck.check_axis_labels`): an axis label ("H x W x D", "WxH", "height x width x depth") that the
  confirmed facts do not contain is a must-fix issue (`unsupported_attribute`); the repair step removes the label.
  The same label written in the facts is allowed. Prompts are unchanged. Tests: `backend/test_axis_labels.py`.
- Made before the 22-product fact-count runs started, so those runs use one checker version throughout.
- Known and not changed: this item's eval-set colour is "Black" while the original listing says Pine. The eval
  set is shared and frozen; the item is noted here instead of edited.

## 11/30 to 12/01: freeze run on the test split (run on the second Mac)

- The first Mac could not run the freeze on 11/29, so we ran it one day late on the second Mac (48 GB), code 58c6717 (code unchanged since 11/25, last code commit d4280c5; the later commits are result files only), `SHOPPER_VARIANTS=base,v0`, fresh answer cache `data/cache_freeze_test_1130.sqlite` (no answers from another machine).
- First start 11/30 15:05 (`freeze_test_20261130-1505`, `copy_20261130-150642`) was stopped by hand with Ctrl+C at 16:59 during 03_copy (38 of 78 products) because the Mac had to be moved and its charger kept disconnecting. No result of that attempt was read; its folders are kept as an aborted attempt and are not reported.
- Second start 11/30 21:10, finished 12/01 02:24, all steps exit 0: `eval/results/freeze_test_20261130-2110`. It reused the same cache file, so the judge steps and the first 38 copy products replayed the answers generated in the afternoon on the same Mac with the same code; nothing was changed between the two starts.
- One shopper product failed (B076VLCB22, AttributeError: 'float' object has no attribute 'split'), so the shopper step has 46 of 47 products. Not fixed (code frozen); reported as is.
- Known issues left unchanged at the freeze and reported as limitations: calibration counts a model's empty top-3 answer as 0; checker false positives "beech wood" vs material Beech and "clear numbers" as a colour; eval-set colour of B07B3XXD3P.
- Imprecise bestseller category matches (found on 12/04 while checking the documentation, by matching the eval products' names against the two bestseller files, no model calls): a few products match a loosely related leaf, for example tableware matched to Countertop Dishwashers and a jar and a storage box matched to Egg Trays (both leaves come from `bestsellers_Appliances.json`). Their bestseller examples and common terms are therefore weak style references. Not changed (code and data frozen); reported as a limitation.
- Shopper answers without labels (found after the freeze, read from the answer caches): about 22% of the shopper answers on test (219 of 1051 with no valid label, 17 with only 1-2) and about 24% on dev give product names instead of the labels A-J and are scored as "not in top 3". The top-3 rates are therefore lower bounds. Not corrected (code frozen). The v0-vs-base comparison is paired on the same questions and candidates, so it should be affected alike for both versions; the cache does not record model or version, so this was not verified per version.
- Judge report labelling: in `eval/freeze_run.sh` step 01 ("model only") already applies rules v4 (`factcheck.judge_sentences` ends with `apply_deterministic`), and step 02 applies them again to the same saved predictions, so `judge_*_model_only.md` and `judge_*.md` are identical and both must be reported as "llama3.1:8b + rules v4". A true model-only figure can be recomputed from the saved predictions with `--combine ... --no-rules` (no model calls); if done, it is stored in `eval/results/freeze_test_20261130-2110_reanalysis/` as a post-freeze reanalysis.

## Translation of Chinese text (2026-12-04)

After the freeze we translated every piece of Chinese text left in the repository into English, so that all tracked files are in English. We changed only free text: annotator notes and comments, Chinese full-width punctuation, and Chinese inside product titles or model output. No label, id, number, score or result changed, no experiment was re-run, and the tests still pass (205).

- `eval/judge_set/v2/human_labels_v2.csv`: 72 cells in 46 rows, all in `comment_1`, `comment_2`, `comment_3` (our three annotators' notes, translated faithfully) plus 3 cells in `unsupported_words_2` and `unsupported_words_3` where only full-width punctuation became ASCII. The label columns are unchanged.
- `eval/judge_set/judge_set_v3.jsonl` (frozen file): the `note` field of 5 sentences (K024, K059, K062, K089, K094), where the Chinese words for "changed to" and "kept" in the re-vote record became English. All 195 labels and every other field are unchanged.
- `eval/judge_set/v3/returned_raw.json` (70 values) and `eval/judge_set/v3/B_majority.json` (45 values): our annotators' notes and their Chinese glosses of the sentences, translated into English; full-width punctuation in two `unsupported_words` values became ASCII. Labels unchanged.
- `eval/judge_set/v3/merge.py`: one text string added to a note for J008, translated. No logic changed.
- `eval/human/calibration_2026-11-29/survey.csv`: 3 Amazon product titles used full-width brackets and a full-width comma; they became `[ ]` and `,`. Answer letters and the key are unchanged.
- `eval/results/copy_20261118-174102` and `eval/results/copy_20261118-175151` (`audit.csv`, `results.json`, development runs of 11/18): one generated description where the text model switched to Chinese mid-sentence. We replaced the Chinese words with "[model output was in Chinese here; translation: tidy condition.]", so the record still shows that the model produced Chinese there. Scores in these files are unchanged.

Checksums: only one changed file is listed in a freeze manifest. `eval/judge_set/judge_set_v3.jsonl` was `bb9edaff6d08736ef28f8aae72b85530` in the manifests of the freeze runs (including `eval/results/freeze_test_20261130-2110/manifest.txt`) and is now `a867df33a47c0f07f5d50e9f5da1f002`. The mismatch comes only from translating the 5 `note` fields above; the frozen runs used the file before this change, and the labels they were scored against are identical. We did not edit the manifests.

Bestseller reference files: we added `data/processed/bestsellers_Home_and_Kitchen.json` and
`data/processed/bestsellers_Appliances.json` to the repository (both last written on 11/25, before the freeze). The
freeze read the original files: Home_and_Kitchen md5 `a6fc1711e51ad69f0d2b73b52b11ab21` (1,532,446 bytes) and
Appliances md5 `089efdec696b721f72707ab1e0e2767d` (1,162,745 bytes); we keep copies of these originals outside the
repository. In the committed copies we changed only string values that came from Amazon product text: full-width
brackets and punctuation became ASCII (for example a full-width left bracket became "[" and a full-width comma
became ","), and the one Chinese word in the Appliances file (meaning "imported", in the features of an example product, not a common term) became "imported". That is
594 strings in the Home_and_Kitchen file and 512 in the Appliances file; keys, order, counts, ratings and ASINs are
unchanged. New md5: Home_and_Kitchen `4683fee53365cff500e5cf41ae1d76fc` (1,530,095 bytes), Appliances
`a35c6589c1e4fe3a69b6f927ca5f4834` (1,160,752 bytes). Because the text changed slightly, bestseller matching and
prompts built from these copies can differ very slightly from the freeze.

## 2026-12-04: reproduction check and changes after the freeze

Reproduction check (fresh copy of `e2ca7b9` on the first Mac, following only the README; working copies in a
separate folder, not in the repository):
- Docker, demo mode: web page and API docs open; every call in "Try the API" works; all three sample listings score
  100 after confirming the facts; all six export formats download. Port 8000 was taken by another project's
  container, so the check used 8010 (README now says how).
- Docker, local mode: the container reaches Ollama on the host (`host.docker.internal`), reads a photo of
  `B07B3XXD3P` into a correct fact card and writes the Amazon listing in 45 s (score 95). The main image failed
  (no rembg in the image, threshold segmentation found no product), and `/pipeline` answered 422 although the
  listing was saved; fixed below.
- Fresh environment, empty answer cache, `SPLIT=dev LIMIT=3 JUDGE_SPLITS=dev bash eval/freeze_run.sh`: all 10 steps
  exit 0 in 59 minutes; every run is `demo_or_synthetic: false`. Same numbers as the 11/22 rehearsal on the same Mac:
  judge F1 0.92, checker 66/66 with 0 false alarms, copy scores 45.6 / 97.8 / 96.7, extraction, retry, homogeneity
  and uniqueness base and u0 identical. u1 differs slightly from run to run: its rewrite prompt lists the
  competitors' stock phrases, and phrases with equal counts come out in an order that depends on Python's hash
  seed (`stock_phrases` counts word triples taken from sets), which `eval/freeze_run.sh` does not fix. u1 was not
  adopted, so no reported decision depends on it; its numbers in the freeze run cannot be reproduced exactly.
- Reference data rebuilt from the public sources with the README commands (13 minutes): the same 206,452 products
  with the same ASINs, the same 180,503 questions, the same 100 images. The rebuilt Home_and_Kitchen bestseller file
  has the same 15 categories and examples; two categories (Barstools, Recliners) list tied common terms in a
  different order. The README commands do not rebuild the Appliances file, which gives the bestseller examples of
  6 of the 100 evaluation products; both files are now committed.
- Committed ASCII copies vs the originals the freeze read: the same bestseller category and examples for all 100
  evaluation products; for 16 (7 dev, 9 test) the example text differs in punctuation only.
- Second computer, same code and data: the first 2 test products re-run on the first Mac and compared with the
  freeze run (second Mac). Category-holdout judge identical (F1 0.77); holdout judge 0.75 vs 0.71 (precision 0.62 vs
  0.58, recall 0.94 both); extraction values identical; the generated copy differs, so some per-listing scores
  differ (for example 95 vs 100). Verification only; no reported number changes.

Changes after the freeze (none changes a reported result):
- Web pages redesigned (PR #2, frontend only): introduction page at `#/`, the app at `#/app`. The demo-mode UI
  walk-through (`eval/ui_e2e_demo.py`) passes on the new pages: fact card, platforms, generate, keep and partial
  regenerate, scene images, save and check, export; no console errors.
- `/pipeline` keeps the listings when the main image cannot be made and reports the problem in `main_images_error`.
  No frozen experiment calls `/pipeline`, but `backend/main.py` (`69a49dff041c74bb8a0850524b295e20` in
  `eval/results/freeze_test_20261130-2110/manifest.txt`) and `backend/test_week3.py` (one new test) no longer match
  their checksums there. With `eval/judge_set/judge_set_v3.jsonl` (see above) these are the only three of the 57
  listed files that differ. We did not edit the manifests.
- `eval/freeze_run.sh` writes the manifest checksums with `md5 -r` when `md5sum` is missing. The script itself is not
  in the manifest.
- README: port conflict, local mode needs a photo and the reference data in `./data`, Docker has no rembg, what to
  expect on the same and on another computer.

Re-check of the merged code (`f160d03`, same Mac, 12/04 afternoon):
- As the instructor would: fresh copy, fresh `.venv` with `backend/requirements.txt` and
  `backend/requirements-dev.txt` only, the data pack unzipped at the repository root, empty answer cache,
  `SPLIT=dev LIMIT=3 JUDGE_SPLITS=dev bash eval/freeze_run.sh`: all 10 steps exit 0 in 58 minutes; copy, checker,
  extraction, retry, homogeneity and shopper summaries identical to the morning rehearsal; judge F1 0.92;
  uniqueness base and u0 identical, u1 different (hash seed, see above).
- Docker: demo mode scores 100 on all three platforms; local mode with the `B07B3XXD3P` photo returns the Amazon
  listing (score 95) with `main_images_error` instead of failing.
