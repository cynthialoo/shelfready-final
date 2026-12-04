# Weeks 2 and 3 implementation record

2026-11-16. Baseline: `main` @ `631dba1` plus the W2-01A rule foundation (`report/week2-rule-foundation.md`).
Plan: `report/week2-week3-plan.md`. This record lists what is implemented and how it was verified. Planned
evaluation numbers are targets, not results.

## Implemented (by plan item)

| Item | What exists now | Main files |
|---|---|---|
| W2-01B context rules | Amazon word repeats (function words exempt), Walmart repeated keywords (brand exempt), mostly-capitals heuristic, banned characters with brand exception, emoji, year check that ignores sizes (`2000 ml`) and model numbers, ranking claims (`#1`, "best-selling") that ignore `Style #1042`; per-rule levels in the profiles | `checks.py`, `platforms.py`, `profiles/*.yaml` |
| W2-02 facts | placeholders (`Unknown`, `N/A`) become empty; `oz` read from context (`12 oz capacity`, `net weight 12 oz`, bare `oz` flagged); one meaning of "confirmed" (model output never pre-confirmed); key features carry source/confirmation; generation refuses when there is not enough confirmed identity; deterministic fact checks (numbers with unit conversion within plus or minus 2 %, colors, materials, specific claims, performance and pack-count claims, subjective words); computed `fact_refs`; LLM grounding judge in local mode (different model) | `facts.py`, `factcheck.py`, `review.py`, `textutil.py` |
| W2-03 repair | triggered by must-fix problems (not a score threshold); only failing fields; first generation + at most 3 repairs; best candidate by (fact errors, hard, soft, score); every round stored; manual review when problems remain; format retries counted separately; cache, seed and temperature controlled separately | `repair.py`, `generate.py`, `llm.py` |
| Cross-platform consistency | every platform against the fact card, then platforms against each other (color, material, capacity, weight) | `factcheck.py`, `main.py` |
| W2-04 persistence | SQLite + media folder: products, fact-card versions, every listing version (generate/edit/repair/optimize/restore) with fact-card and rule versions and its own report, images, jobs, analyses; stale detection; history and restore; `/export/{product_id}?format=` | `store.py`, `main.py` |
| W2-05 images | main image: rembg or flood-fill segmentation, platform background, fill ratio, size, 1:1, at most 5 MB; checks (background match, fill ratio, size, aspect, file size, OCR text, recommended image count as a suggestion). Scene: three methods (img2img, ControlNet, background-only inpainting + paste back with shadow) via diffusers; background jobs; fidelity (DINOv2/CLIP or labelled pixel proxy, Delta E00, OCR with "not applicable") | `images.py`, `scene.py`, `fidelity.py`, `jobs.py` |
| W2-06 RAG and data | same-category examples (bestseller file or reference data), test product and near duplicates excluded; reference loader; synthetic demo reference set (labelled) | `reference.py`, `demo_data/` |
| W2-07 AI shopper | 10 candidates (brand/ids removed), recommendation questions split dev/held-out by hash, development models vs one held-out model (final split only), 3 fixed orders, per-model rates and first-position bias, diagnosis (missing confirmed facts, things to ask the seller, not-chosen reasons), rewrite with confirmed facts only, re-check, re-measure on the same frozen setup | `shopper.py`, `optimize.py` |
| W2-08 uniqueness | ~20 competitors, mean (main) and max similarity, competitor claim clusters (at least 50 % = common), generic-item detection, uniqueness x review interest with sentiment, rewrite of generic items, basic-fact retention, "less often mentioned by similar listings" wording | `uniqueness.py`, `optimize.py` |
| 5.3 | `mode=both`: shopper then uniqueness, final unified check | `optimize.py` |
| W2-09 export and UI | text, CSV (labelled generic), ZIP (copy, CSV, images, Markdown/JSON report, manifest with versions), HTML block and JSON-LD for custom platforms (no invented offers/ratings; rich-result eligibility shown); approved vs draft vs stale. Web page: fact card with confirm states and notes, custom platform form (copy from an existing one), per-platform editor with save/version/history/restore/auto-fix, images tab, optimize tab, check & export | `export.py`, `frontend/src/*` |
| W3 | data scripts (ABO 100 + full-size images, answer-key cleaning and dev/test split, reviews, Q/A, reference build, coverage table); experiment scripts; statistics; human-study tools | `data/scripts/`, `eval/` |

## Verification done

- `python -m pytest backend eval -q`: **110 passed** (63 earlier + 40 new feature tests + 7 statistics tests).
- Web page driven end to end in a headless browser (demo mode): extract, confirm, custom platform, generate,
  edit with an unsupported claim, must-fix shown, auto-fix, version history, images (main + scene job),
  optimize (both), save as version, check & export. No console errors.
- Local-mode code paths exercised against a **fake** Ollama server that returns schema-valid JSON: extraction,
  generation, judge, repair, AI shopper with dev models and the held-out model only in the final split,
  embeddings. This proves the plumbing, not output quality.
- Every evaluation script run on 2 to 30 ABO products in demo mode (smoke test only). The checker run found and led
  to fixing a real false positive (a confirmed "10 oz" in the product name reported as a weight conflict).

## Not verified here (do this on the team's machines)

- Real model quality (Ollama models), real Stable Diffusion images, DINOv2/CLIP, rembg and OCR: no GPU and no
  model downloads were possible in this environment.
- `docker compose up --build`: Docker Hub was not reachable here; run it on a Mac (arm64) and an x86 machine.
- The download scripts against Hugging Face, the ABO bucket and the Q/A files (no access here). The Q/A file URL
  may have moved; the script takes `--url`.

## Known limits and decisions to review

- Demo mode writes from a fixed template of confirmed facts. With few confirmed facts, Walmart's 150-word
  description fails honestly instead of being padded.
- Material and color checks use lexicons (~70 colors, ~60 materials); unknown words are not checked. The LLM
  judge covers the rest in local mode and its findings are "please review", not proof.
- Similarity in demo mode is TF-IDF (labelled); local mode uses Ollama embeddings.
- The flood-fill segmenter is for plain studio backgrounds; install rembg for real photos.
- Walmart "at least four images" is a recommendation (soft), per the official page.

## Suggested next steps

1. On a Mac: `docker compose up --build` (demo), then `MODE=local` with the Ollama models in `.env.example`.
2. Run the data scripts (eval/README.md section 0), review `cleaning_log` and `coverage.csv`.
3. 11/18 image check: `IMAGE_BACKEND=diffusers DEVICE=mps python -m eval.exp_images --limit 3` and record time per
   image; decide the scene-image scope from that.
4. Dev-split runs to tune prompts; freeze on 11/29; then test-split runs and the two human studies.
