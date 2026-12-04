# ShelfReady Weeks 2 and 3 work plan

**Working version v1, 2026-11-16, submission date 2026-12-04**

This version follows our latest three-person proposal and the combined revision comments of 11/16, and it replaces the work plan in our original two-week plan. The platforms are Amazon, Walmart and custom platforms. The deliverables are main images, scene images, listing copy, three kinds of checks, automatic repair, AI shopper optimization, anti-homogenization optimization and export with a report. We do not publish automatically through platform APIs.

We judge task status by code, tests and evaluation records; a planned date is not proof that a feature is done. Quantitative numbers are targets still to be verified, and we do not write them as achieved results.

## 1. Roles and how we work together

| Role | Main responsibility | Main handoffs |
|---|---|---|
| A: images and anti-homogenization | Product segmentation, main and scene images, fidelity, competitor similarity and review features; preparing images for evaluation | Gives C the image task results and failure states; gives B the differentiating attributes and their evidence |
| B: copy and rules | Fact card, units, rule configuration and checks, RAG, automatic repair, consistency, AI shopper simulation and rewriting | Gives C stable APIs and check results; shares the grounded rewrite function with A |
| C: web app and engineering | FastAPI and React integration, persistence, versions, background jobs, export, Docker; organizing the user studies | Maintains the API notes and end-to-end acceptance; helps with evaluation scripts and data preparation |

Each task has one owner and one cross-checker. The mapping from roles to names follows what our team already agreed; we do not add a fourth person because of the default author line in the rule suggestions. Tasks A and B are heavier, so on 11/18 we reassign data and evaluation work using measured time.

We submit code on separate branches in small PRs. For changes to the shared `main.py` and `App.jsx` we agree on the interface first and run the tests before merging; we do not overwrite each other's branches. After merging into the main branch we add tags such as `week2` and `feature-freeze`.

## 2. Timeline and checkpoints

| Date | A | B | C | What can be checked that day |
|---|---|---|---|---|
| 11/17 to 11/18 | Image feasibility test on 3 products; clean up labels | Rule foundation, context test cases, fact and unit design | Data model, APIs, persistence; start recruiting for both human studies | Rule tests, image timing records, API notes and sample list |
| 11/19 to 11/20 | Minimal main and scene image flow, fidelity API | Fact checks, at most 3 partial repairs, consistency | Edit and save, version invalidation, job status; joint test on 3 products | Edit, save, check and export stay consistent; failures can be explained |
| 11/21 to 11/23 | Fidelity edge cases; anti-homogenization diagnosis | RAG; shopper diagnosis and grounded rewriting; shared rewriter | Custom platforms, optimization panel, export; timing pilot | Both optimization features can apply suggestions, save and re-check |
| 11/24 to 11/25 | Joint test of images and anti-homogenization | Fix rule and fact regressions; prepare the formal experiments | End to end on three platforms; check on a second machine | `week2`: the core flow runs, and known gaps are clearly recorded |
| 11/26 | Rest | Rest | Rest | No delivery depends on this day |
| 11/27 to 11/28 | Small-sample trial of the image experiments | Trial of the evaluation scripts; check denominators and the held-out set | User pilot, error paths and export checks | Formal evaluation plan, parameters and surveys ready |
| 11/29 | Freeze image methods and competitor pool | Freeze rules, prompts, models and data | Feature freeze and release candidate | `feature-freeze`; after that we only fix defects and re-run the affected experiments |
| 11/30 to 12/01 | Formal experiments and preference study | Formal copy, shopper and retry experiments | User tests, timing, demo recordings | Metrics, sample sizes, failure cases and raw records complete |
| 12/02 to 12/03 | Figures, video, image methods | Methods, results, limitations | README, report, slides, re-test on a clean machine | Submit a candidate version; cross-review within the team |
| 12/04 | Check the submission together | Check the submission together | Submission and final version tag | Runnable code, report, demo and reproduction notes |

## 3. Week 2 task list

### W2-01A Rule foundation and Week 1 defect fixes

**Owner B, checked by C; priority P0; no model needed; target 11/18.**

- Make text and list types explicit; separate the generation target from the valid count range; stay compatible with the old `count` setting.
- Strip whitespace before checking required fields, and count only real items; return readable problems for wrong types instead of crashing.
- Each constraint can be defined as hard or soft on its own, and the required level is not affected by length suggestions.
- Walmart: target 5 features, valid range 3 to 10, at most 80 characters each; general description at least 150 words, one paragraph; category coverage is handled in W2-01B.
- Tell leading list markers apart from normal hyphens; add checks for repeated items, placeholder values, field-level phrases and URLs; merge overlapping hits.
- Make field notes and structured constraints actually reach the model prompt; generation schema, post-processing and checks use the same configuration.
- Handle characters and UTF-8 bytes separately; report unknown configuration keys and contradictory ranges early.
- Mark unverified Amazon limits as project suggestions or pending verification; do not block on Item Highlights as if it were a general official requirement.

**Code locations:** `backend/platforms.py`, `checks.py`, `generate.py`, platform YAML files, regression tests.

**Acceptance:** blank titles and empty lists no longer pass; model number #1042 and the technical name HTTP Adapter are not flagged by mistake; the same URL is not penalized twice; Walmart 3 and 10 features are valid, 2 and 11 are not; the 149 and 150 word boundary is correct; byte limits work; the original four-step demo still runs. The short demo description should honestly show the word-count failure; we do not add invented content to get a green result.

### W2-01B Context rules and source records

**Owner B, checked by A; depends on 01A; 11/18 to 11/20.**

- Store each rule's source, site, category, version, effective date and verification status; keep project preferences separate from official requirements.
- Use brand, model number and category context: the brand exception for Amazon title characters, the function-word exception for repeated words, and Walmart's brand or licensing, year and category exceptions.
- A year cannot be judged only by the range 1900 to 2099; 2000 ml and model numbers are not flagged as years automatically.
- Capitalization and emoji checks run per field; valid brands, units and technical symbols are kept.
- Add context detection for ranking claims, to catch expressions such as a standalone #1 that a phrase list would miss.
- Use the signed-in category templates to verify Amazon bullet length, end punctuation, description and search term rules; where we cannot get evidence, we keep the rule as pending verification and do not write a general hard limit.
- The report shows every implemented and unimplemented check explicitly; a green checker result does not guarantee that a platform accepts the listing.

**Acceptance:** every rule has a positive example, a violation and an exception; counterexamples with brands, years, units and abbreviations are not flagged by mistake. Input that falls under a legal link exception goes to manual review, instead of claiming that the platform bans every URL.

### W2-02 Fact card cleanup, units and evidence

**Owner B, checked by A; 11/18 to 11/20.**

- Clear placeholder values such as Unknown or N/A for the whole field; the backend checks whether there is enough product identity information, not just whether all fields are empty.
- `fl oz` is already supported and stays; fix the missed extraction of `12 oz capacity` and the ambiguity of a bare oz. The category is only a hint, so `net weight 12 oz` is still a mass; when unsure, the value waits for confirmation.
- Unify source, model guess and user confirmation status; correct the meaning of photo fields being set to confirmed=true directly. The generator filters facts by a clear policy on which facts can be used.
- Key features also carry source and evidence, and cannot bypass the structured limits on size, capacity, certification and so on.
- Numbers and units, colors and materials are checked deterministically first; image-text matching and an LLM reviewer cover the complex cases; unknown items are shown as pending review.
- Specific unsupported claims and fact conflicts must be repaired; subjective wording is graded separately.

**Acceptance:** the Week 1 cases (empty fields, wooden frame, Unknown, eco-friendly and so on) are covered; without enough facts we do not generate definite product claims. After cleaning the answer key we compare resolutions on the same products, without assuming a single cause for the material problems.

### W2-03 Partial repair and cross-platform consistency

**Owner B, checked by C; depends on the version API of 01A, 02 and 04; 11/19 to 11/23.**

- Repair is triggered by must-fix problems, not only by "total score below 80".
- After the first output, at most 3 attempts, changing only the failing fields or images; first remove fact and hard problems, then compare suggestions.
- Save each round's version, problems and time; if it still fails, a person takes over. Format-parsing retries and content repairs are counted separately.
- Cache skipping, random seed and temperature are controlled separately; the current random Regenerate cannot stand in for automatic correction.
- Each platform is compared with the shared fact card; three platforms that make the same mistake still count as an error.

**Acceptance:** a version scoring 95 with a must-fix problem is still repaired; a high-scoring version with a hard problem cannot replace a candidate without one; the number of retries has a limit; facts are checked again after they change.

### W2-04 Persistence, edit and save, and APIs

**Owner C, checked by B; P0; 11/17 to 11/20.**

- Use SQLite and a file folder to store products, fact cards, copy versions, images, reports and custom rules; make the link between uploaded photos and products explicit.
- Separate the pure checking role of `/check` from the save API; manual edits, Regenerate, automatic repair and optimization rewrites share one save path.
- After facts change, old listings and checks are marked out of date; export reads an explicit saved version.
- Put `claims.yaml` and platform configuration in separate folders; unify image API names and the job result structure.
- Use an export API that includes the product id, for example `/export/{product_id}?format=zip`, to avoid route conflicts.

**Acceptance:** edit, save, check and export give the same content; concurrent edits get version conflict handling; state survives a restart; an old check never passes as the current result.

### W2-05 Main images, scene images and fidelity

**Owner A, checked by C; 11/17 to 11/25, technical check by 11/18 at the latest.**

- Test 3 products first to settle the real image generation device or service, model, dependencies, time and memory; a CPU demo does not count as a real image generation test.
- Main image: segmentation, background, fill ratio, aspect ratio, size, file size and whether the product is complete.
- Scene images: ControlNet or SD background generation, paste back the original product, blending; output 2 to 3 images, with background jobs and failure states.
- Fidelity: after aligning the product region, compute DINOv2/CLIP, Delta E and OCR; OCR is not applicable when there is no text.
- Keep three comparison groups: direct img2img, ControlNet, and background generation plus paste back; check edges, shadows and scene plausibility by hand.

**Acceptance:** images are linked to product versions; failures can be retried or handled by hand; metrics can be reproduced; identical product pixels are not taken as a substitute for scene quality. If the technical check fails, we clearly revise the proposal and the experiment scope; we do not silently drop the module.

### W2-06 RAG, competitor data and custom platforms

**A and B for data and generation, C for the form; 11/21 to 11/25.**

- Build a coverage table of relevant references for the evaluation products; remove brands, model numbers and seller boilerplate, and keep meaningful technical attributes.
- Exclude the tested product itself and near-duplicate variants; certification keywords are only hints for evidence, not product facts.
- Custom platforms use the same configuration model; save, validation and error feedback are complete, and existing custom profiles can be migrated.

**Acceptance:** we can show the source and purpose of every reference; when relevant competitors are missing we skip and report it clearly, instead of filling in unrelated products; a new platform can go through generation, checks and export.

### W2-07 AI shopper optimization

**Owner B, integration by C; start 11/21, minimal loop by 11/25, freeze 11/29.**

- 10 similar candidates, 2 to 3 models, each question shuffled 3 times per model.
- Reason for not being recommended, then missing information, then a rewrite based on the fact card, then save and re-check, then evaluate again.
- Freeze the held-out questions and one model early, used only in the final test; development evaluation must not contaminate the held-out set.
- Deliver the API, an entry point in the web page and a before and after comparison, not just a ranking script.

**Acceptance:** the rewrite actually changes the saved copy and adds no facts; experiments with the same candidates and the same order are reproducible; the top-3 metric and new unsupported claims are reported together.

### W2-08 Anti-homogenization optimization

**Owner A, rewriting by B, integration by C; in parallel with 07.**

- About 20 similar relevant competitors; mean similarity is the main metric, maximum similarity is supplementary.
- Cluster selling points; uniqueness of real attributes times review attention frequency and sentiment; rule scores do not replace buyer attention.
- Write the differentiating attributes into the listing, keep the basic information and re-check; the copy says "less often mentioned by similar listings", not "only you have this".
- Calibrate thresholds on the development set; do not create low similarity by deleting necessary information or going off topic.

**Acceptance:** real rewrites with version comparisons; report fact consistency, information completeness and similarity change together; prepare the same samples for comparing the two features alone and combined.

### W2-09 Export, deployment and end to end

**Owner C, checked by A and B; 11/21 to 11/25.**

- Text, generic CSV, image ZIP, HTML, JSON-LD and the check report; state each format's purpose and version.
- Tell an approved export apart from a draft with warnings; unchecked items cannot show "all passed".
- Validate JSON-LD syntax and facts; do not invent prices or ratings to qualify for rich results.
- Test what is actually implemented in CPU demo, local and the planned API mode, and state what is not implemented; after adding model dependencies, test again on the target machine architecture.

**Acceptance:** a second machine runs it by following the README; failure paths and timeouts are visible; exports match the page content; no hard-coded demo success numbers.

## 4. Week 3 evaluation and delivery

### W3-01 Data and experiment freeze (preparation starts 11/17)

A and B together prepare about 100 stratified ABO samples, a clean answer key, the development and test split and relevant competitors. For the checker we plant errors in about 100 samples and add legitimate counterexamples; we record sample counts and error counts separately. If an expensive experiment uses a predefined subset, we state the number for each item and do not present it as a conclusion on the full set.

On 11/29 we freeze code, rules, data, prompts, model identifiers, sampling parameters and candidate orders. Any fix after the freeze must state its reason, and we re-run the affected experiments.

### W3-02 Experiment matrix (11/30 to 12/01)

| Experiment | Comparison | What we report |
|---|---|---|
| Copy | Zero-shot; fact card + RAG; plus checks and repair | Attribute accuracy, unsupported claims, rule pass rate |
| Images | img2img; ControlNet; background generation + paste back of the original product | DINOv2/CLIP, Delta E, OCR, human impression |
| Checker | Planted known errors and legitimate counterexamples | Precision, recall and false positive examples per type |
| Retry | 0 vs at most 3 attempts | Final pass rate, attempts, time, manual intervention |
| Shopper | Original vs rewrite, development and held-out reported separately | Top-3, top-1, new unsupported claims |
| Anti-homogenization | Generic copy vs grounded differentiation | Mean similarity, fact consistency, human-rated distinctiveness |
| Feature combination | Shopper only, anti-homogenization only, shopper then anti-homogenization | Trade-off between recommendation rate and similarity, information retention |

### W3-03 Human studies (recruiting 11/17, pilot 11/27 to 11/28, formal 11/30 to 12/01)

C organizes them, and A and B provide examples.

- **Usability, 5 to 8 people:** compare doing the same task by hand and with ShelfReady, including correction time; balance the order, and record completion quality and SUS.
- **Preference, 10 to 15 people:** anonymous pairwise comparisons of versions of the same product in random order, asking about trust, willingness to click and distinctiveness; analyze with Bradley-Terry, rater agreement and Spearman as in the proposal.
- Participants may overlap between the two studies, but tasks, questions and sample sizes are kept separate. Model-simulated recommendation is not real platform performance; for small samples we report the uncertainty.

### W3-04 Counting rules for the metrics

| Target | How we count |
|---|---|
| First-round pass rate at least 90% | All pre-registered samples, fixed rules, reported per platform; failures and timeouts included |
| Exported version 100% | Also report successful export coverage, drafts, manual intervention and failures; do not count only the successes |
| Time reduced by at least 70% | Paired manual and tool tasks with the same completion quality, including corrections |
| Top-3 up by at least 15 percentage points | Paired before and after the rewrite; held-out questions and model not used in development |
| Mean similarity down by at least 20% | Fixed competitor pool, relative drop; explain how unusual denominators are handled |
| Distinctiveness preference at least 60% | From the matching human study question; SUS cannot replace it |
| Fact consistency at least 95%, unsupported at most 2% | Clear unit of attributes and claims; automatic checks plus human spot checks |

"The shopper rewrite adds no unsupported claims" is recorded separately as new errors; the overall unsupported rate is counted on its own. Every metric keeps its sample size and failure examples, not just the mean.

### W3-05 Final delivery (12/02 to 12/04)

README and how to run, methods and limitations, experiment data and figures, report, slides, demo video, and a record of reproducing on a clean machine. For each model experiment we record the commit, model version, inputs, raw outputs, cache hits, sampling parameters and time. Synthetic demo examples are labelled separately and never mixed into real experiments.

## 5. First GitHub implementation batch and later PRs

Our first branch is planned as `codex/week2-rule-foundation`, implementing **W2-01A** and this plan. We fix the deterministic rule foundation first, and keep the Week 1 API and page flow compatible.

This batch does not claim to have finished fact checking, brand and category context exceptions, save and repair, automatic retries, image generation or the two optimizations. They follow the dependencies above; we suggest that the next batch does **W2-04 saved versions** and **W2-02 fact evidence** first, then W2-03.

Verification for the first batch: run `python -m pytest backend -q`; the tests cover the existing flow and regressions for the real defects we found. The release record is `week2-rule-foundation.md` in the same folder. The test suite must not skip tests because of newly added folders.

## 6. Scope and risk handling

11/18 is the key checkpoint for image compute and data coverage. If we fall behind, we first cut extra platforms, complex dashboards and non-essential online scraping, choose one real image generation backend, and state the subsets for expensive experiments in advance. Dropping scene images, fidelity, the core rewriting or the human preference study is a change to the proposal scope: we must update the methods, experiments and targets together, and we do not quietly give these up as optional "bonus" items.

Rule references: [Walmart content](https://marketplacelearn.walmart.com/guides/Item%20setup/Item%20content,%20imagery,%20and%20media/Product-Detail-Page:-overview), [Walmart images](https://marketplacelearn.walmart.com/guides/Item%20setup/Item%20content%2C%20imagery%2C%20and%20media/Product-detail-page:-Image-guidelines-&-requirements), [Amazon title update](https://sellercentral.amazon.com/seller-forums/discussions/t/e590b18e-8710-4263-a0d8-4aeb66700ba0), [Amazon bullet update](https://sellercentral.amazon.com/seller-forums/discussions/t/65f8e647-977d-49ac-9036-2049b96720b2). The scope of these rules and the signed-in templates still need verification under W2-01B.
