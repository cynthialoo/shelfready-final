# ShelfReady

One input, multiple marketplaces: upload product photos, confirm a product fact card, and get images and listing
copy for Amazon, Walmart and your own custom platforms, checked against each platform's rules and against the
confirmed facts before export.

Status: feature-complete; development-set results in `report/notes.md`. Evaluation: `eval/README.md`; the one-shot
freeze-day run is `eval/freeze_run.sh` (see "Reproduce the evaluation" below).

This repository is a single-commit snapshot of our development repository at commit `2651a6a` (2026-12-04). Commit
ids mentioned in `report/notes.md` and in the result folders (for example the freeze code `58c6717`) refer to the
development repository; its full history is available on request. The data pack is attached to the release `v1.0`
of this repository (see "Reference data").

## What it does

1. **Fact card.** A vision model reads the photos; sizes, weights and capacities come only from the seller's text.
   Nothing the model reads is used until the seller confirms it.
2. **Copy per platform.** Only confirmed facts, the platform's rule profile and a few same-category reference
   listings (RAG) go into the prompt. Every field is checked: platform rules (lengths, counts, words, banned
   phrases, repeated keywords, capitalization, characters, years, ranking claims), facts (numbers with unit
   conversion, colors, materials, certifications and other specific claims; an LLM judge in local mode), and
   consistency between platforms. Must-fix problems are repaired automatically (at most 3 attempts, only the
   failing fields, stopping early when a round does not reduce the problems); the rest goes to manual review.
3. **Images.** Main images: segmentation, platform background, fill ratio and size, then checked. Scene images (Stable Diffusion, about a minute each on Apple Silicon):
   background-only generation with the original product pasted back, plus two baselines (img2img, ControlNet)
   for comparison, each with a fidelity check (DINOv2/CLIP similarity, Delta E00 colour difference, OCR).
4. **Optimize.** AI shopper simulation (top-3 among 10 similar products, several models, 3 orders, held-out
   questions and model) and anti-homogenization (similarity to ~20 competitors, common claims, differentiating
   facts weighted by review interest). Both rewrite only with confirmed facts and are checked again.
5. **Export.** Text, CSV, image ZIP with check report, and for custom platforms an HTML block and schema.org
   JSON-LD. Every export records the listing, fact-card and rule versions; versions with must-fix problems are
   exported as drafts.

Everything is saved (SQLite + `data/media`): edits, every version, images, reports and jobs survive a restart.

## Run with Docker (no setup, demo mode)

```bash
docker compose up --build
# open http://localhost:8000      (web app)
# open http://localhost:8000/docs (API docs)
```

If port 8000 is already in use on your computer ("Bind for 0.0.0.0:8000 failed: port is already allocated"), change
`"8000:8000"` to `"8010:8000"` in `docker-compose.yml` and open http://localhost:8010 instead.

Demo mode needs no model and no API key. It uses a sample fact card and photo, template-based copy (only the
confirmed facts), placeholder scene backgrounds and a small **synthetic** reference set. All checks run for real.
Results in demo mode are for demonstration, not evaluation.

Some sample facts start unconfirmed on purpose (the system never writes from a fact the seller has not
confirmed). Click **Confirm all filled values** on the fact card, or call `POST /products/<id>/facts/confirm`,
before generating: with every fact confirmed all three sample listings score 100. Leave them unconfirmed and
Walmart's description stays under its 150-word minimum, and the check asks for more facts instead of padding.

## Local models (free)

1. Install [Ollama](https://ollama.com/) and pull the models:
   ```bash
   ollama pull qwen2.5vl:7b        # fact card from photos
   ollama pull qwen2.5:7b          # copy writing and repair
   ollama pull llama3.1:8b         # grounding judge + AI shopper (development)
   ollama pull gemma3:4b           # AI shopper (development)
   ollama pull mistral:7b          # AI shopper (held-out, final test only)
   ollama pull nomic-embed-text    # embeddings for similarity
   ```
2. `cp .env.example .env`, set `MODE=local`, then `docker compose up --build`.
3. For real results, put the reference data in `data/processed/` first (see "Reference data"); the container reads
   the `./data` folder of the repository.
4. In local mode a product needs at least one photo: add `-F "images=@photo.jpg"` to the `POST /products` call in
   "Try the API", or upload a photo on the web page. The Docker image has no rembg, so the main image uses a simple
   threshold segmentation, which can fail on photos with busy backgrounds. `/pipeline` then still returns the
   listings and reports the image problem in `main_images_error`; for better cut-outs run natively with
   `requirements-local.txt` (next section).

## Real scene images and vision checks (run natively on the Mac)

Scene images use Stable Diffusion 1.5: our method generates only the background and pastes the original product
back (fidelity 10/10 on the development set, about 1 minute per image on an M-series Mac). `IMAGE_BACKEND=demo`
(the Docker default) shows placeholders instead.

Planned (optional): seller logo/style reference for scene images. The seller can upload a brand logo and 1-3 of
their earlier scene images; the scene generator follows that style, and the logo is placed unchanged where the
seller allows (never on the main image). Not implemented yet.

Docker on a Mac cannot use the GPU, so for Stable Diffusion run the backend directly:

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r backend/requirements.txt -r backend/requirements-local.txt
cd frontend && npm install && npm run build && cd ..
MODE=local IMAGE_BACKEND=diffusers DEVICE=mps uvicorn backend.main:app
```

The first scene image downloads the model weights (several GB). With `requirements-local.txt` installed, the
main image uses rembg segmentation, fidelity uses DINOv2, and OCR uses EasyOCR.

## Reference data (needed for real results)

Without it, local mode falls back to the small synthetic demo set and every result says so.

Two of these files are larger than GitHub's 100 MB per-file limit, so they are not in the repository:
`data/processed/meta_Home_and_Kitchen.parquet` (160 MB) and `data/processed/reference/products.jsonl` (291 MB).
The rest of `data/processed` is not committed either, except the two bestseller files used by the freeze
(`bestsellers_Home_and_Kitchen.json` and `bestsellers_Appliances.json`). In these two files we converted the
full-width brackets and punctuation from the original Amazon titles to ASCII and translated one Chinese word, so they
differ slightly from the files the freeze read; rebuilding them is optional. The data pack
`shelfready-data_2026-11-25.zip` (349 MB, SHA-256
`7c68459afa9458238816f3dd50a722d059bd4b212f356bc27817a85fb2d8be05`) is attached to the release `v1.0` of this
repository (Releases page): unzip it at the repository root to get `data/processed/` (including the original
bestseller files the freeze read) and the 100 evaluation images in `data/eval/abo100/images/`. It holds no model
answers, so every result is computed again. Otherwise rebuild the data with the commands below.
With network access (Hugging Face, the ABO bucket), from the repository root:

```bash
pip install -r data/scripts/requirements-data.txt
python data/scripts/download_amazon_meta.py --category Home_and_Kitchen --max-rows 2000000 --per-leaf 200 --min-ratings 5
python data/scripts/download_amazon_qa.py --category Home_and_Kitchen
python data/scripts/build_reference.py --categories Home_and_Kitchen --eval-set data/eval/abo100/eval_set.json
python data/scripts/make_abo100.py download      # the 100 evaluation products' images (selection is in the repo)
# optional: how the two bestseller files were made (this overwrites the committed copies; keep them instead)
python data/scripts/download_amazon_meta.py --category Home_and_Kitchen --max-rows 4000000 --light \
  --out-suffix _bestseller_leaves --leaves "Area Rugs,Barstools,Bedroom Armoires,Beds,Chairs,End Tables,Flat Sheets,Headboards,Recliners,Skillets,Sofas & Couches,Tea Lights,Wall Art,Wall Clocks,Wall-Mounted Mirrors,Wastebaskets"
python data/scripts/build_bestsellers.py --category Home_and_Kitchen --input meta_Home_and_Kitchen_bestseller_leaves.parquet
# the second bestseller file used at the freeze (built on 11/18 from 77,777 Appliances products, script defaults)
python data/scripts/download_amazon_meta.py --category Appliances
python data/scripts/build_bestsellers.py --category Appliances
```

Notes on what our runs actually used:

- The code loads every `data/processed/bestsellers_*.json`. Our runs, including the freeze, used two files:
  `bestsellers_Home_and_Kitchen.json` and `bestsellers_Appliances.json`. Without the Appliances file a few
  evaluation products match a different bestseller category, so their reference examples change.
- Bedroom Armoires is in the download list but had fewer than 5 bestsellers, so it is not in the bestseller file.
- `data/processed/reference/reviews.jsonl` was empty in our runs, so the review-interest weighting in
  anti-homogenization had no effect on our results.
- Rebuilding with current versions of the scripts and the public data may not give byte-identical files; the data
  pack holds the exact files we used.
- Checked on 12/04 on a second computer with the commands above: the same 206,452 reference products (same ASINs),
  the same 180,503 questions and the same 100 images as our runs; the rebuilt Home_and_Kitchen bestseller file has
  the same 15 categories and examples, but terms with equal scores can come out in a different order.
- With the committed (ASCII) bestseller copies, all 100 evaluation products get the same bestseller category and the
  same examples as at the freeze; for 16 of them (7 dev, 9 test) the example text differs in punctuation only. For
  an exact rerun, use the original files from the data pack.

## Reproduce the evaluation

Before running the freeze script:

1. Create `.venv` at the repository root (the script calls `.venv/bin/python`) and install
   `backend/requirements.txt` and `backend/requirements-dev.txt` (our freeze used only these).
   `data/scripts/requirements-data.txt` is needed only to rebuild the reference data, and
   `backend/requirements-local.txt` only for real scene images, which the freeze script does not generate.
2. Pull the 6 Ollama models listed under "Local models" and start Ollama.
3. Put the reference data in `data/processed` (data pack from the release `v1.0`, or rebuilt; see "Reference data").
4. Download the evaluation images: `python data/scripts/make_abo100.py download`.

The script writes code checksums with `md5sum`, or with `md5 -r` where `md5sum` is missing (macOS without
coreutils).

Local model outputs can differ slightly across hardware and Ollama versions. With the same model IDs, results
should be close to ours but not identical. Checked on 12/04: on the same computer, a fresh environment and an
empty answer cache reproduced the development rehearsal value for value (judge F1 0.92, 66/66 planted errors,
copy scores 45.6 / 97.8 / 96.7); on a second computer the data, rule checks and photo extraction matched, while
the generated copy, and with it some per-listing scores, differed by a few points. One exception on the same
computer: the u1 variant of the anti-homogenization experiment (not adopted) changes slightly from run to run,
because its prompt depends on Python's hash seed (see `report/notes.md`, 2026-12-04).

```bash
SPLIT=dev LIMIT=3 JUDGE_SPLITS=dev bash eval/freeze_run.sh   # rehearsal on 3 development products (~40 min)
SPLIT=test bash eval/freeze_run.sh                           # the frozen run, once (~12 h on an M-series Mac)
```

It runs the judge on the held-out sentence sets, the copy experiment (zero-shot / facts without bestsellers / full),
the checker test (planted errors), 0 vs 3 repairs,
homogeneity, photo extraction, the AI shopper and anti-homogenization, and writes a manifest of the frozen code,
models and prompt versions plus `RESULTS.md` with every result folder.

## Try the API

```bash
curl http://localhost:8000/health
curl -X POST http://localhost:8000/products -F "brand=Acme" -F "description=20 oz capacity, 300 g"
curl -X POST http://localhost:8000/products/<id>/facts/confirm   # = "Confirm all filled values"; edit with PUT /products/<id>/facts
curl -X POST http://localhost:8000/pipeline -H "Content-Type: application/json" \
  -d '{"product_id": "<id>", "platforms": ["amazon", "walmart", "custom_shop"]}'
curl -X POST http://localhost:8000/optimize -H "Content-Type: application/json" \
  -d '{"product_id": "<id>", "platform": "amazon", "mode": "both"}'
curl -o listing.zip "http://localhost:8000/export/<id>?format=zip"
```

Main endpoints: `/products`, `/products/{id}/facts`, `/products/{id}/facts/confirm`, `/listing`, `/listings/{id}/{platform}` (save edits,
history, restore), `/repair`, `/check/compliance`, `/check/consistency`, `/check/fidelity`, `/main-image`,
`/scene-image` + `/jobs/{id}`, `/optimize`, `/analyze/ai-shopper`, `/analyze/uniqueness`, `/pipeline`,
`/platforms/custom`, `/export/{id}?format=text|csv|zip|html|jsonld|report`.

## Develop

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r backend/requirements.txt -r backend/requirements-dev.txt
uvicorn backend.main:app --reload          # backend on :8000
cd frontend && npm install && npm run dev  # frontend on :5173
python -m pytest backend eval -q           # all tests (backend and evaluation helpers)
```

## Layout

```
backend/    FastAPI app: facts, generation, checks (rules, facts, consistency), repair, images, scene, fidelity,
            AI shopper, uniqueness, export, storage; platform rule profiles (YAML); demo data
frontend/   React + Vite four-step wizard
data/       download, sampling and reference-building scripts; processed data
eval/       experiments, statistics and human-study tools (see eval/README.md)
report/     notes, plans and implementation records
```

## Limits

- Checks cover the configured rules and the confirmed facts; a green result is not a guarantee that a marketplace
  accepts a listing. Some Amazon limits are marked as project targets pending category verification.
- The AI shopper is a simulation, not Alexa for Shopping or any real assistant. It is marked Experimental in the
  web page: its results vary between runs (the same listing measured twice differed by 11 points per product on
  average), and in our tests rewriting did not reliably raise the top-3 rate.
- No publishing through marketplace APIs, no inventory or pricing; JSON-LD contains no invented prices or ratings.

## Data

- Amazon Berkeley Objects (ABO), CC BY-NC 4.0 (the download page also states CC BY 4.0); cite the ABO paper.
- Amazon Reviews 2023 and Amazon Q/A data (McAuley Lab).
