"""FastAPI entry point. Start with: uvicorn backend.main:app --reload

Every endpoint works through the API alone (see /docs); the web page uses the same endpoints.
Products, fact cards, listing versions, images, check reports and jobs are stored in SQLite (data/store.sqlite)
and the data/media folder, so they survive a restart.
"""
import asyncio
from pathlib import Path
from typing import Literal, Optional

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

from . import config, export, fidelity, images, jobs, optimize, scene, store
from .checks import check_compliance
from .facts import ALL_FIELDS, DEMO_FILE, FactCard, extract_fact_card, identity_problems, unconfirmed
from .generate import generate_listing, regenerate_unapproved
from .llm import LLMError
from .platforms import (PlatformProfile, delete_custom_profile, load_custom_profiles, load_profiles,
                        save_custom_profile)
from .repair import repair_listing
from .review import add_consistency, completeness, must_fix, review_listing, review_sync

app = FastAPI(title="ShelfReady API", version="0.3.0",
              description="One input, multiple marketplaces: fact card -> images and copy per platform, "
                          "checked against platform rules and the confirmed facts.")

BUILTIN = load_profiles()          # load and validate built-in platform profiles at startup
PROFILES = BUILTIN                 # kept for backwards compatibility (tests, scripts)
DEMO_PHOTO = Path(__file__).parent / "demo_data" / "demo_product.jpg"


def profiles() -> dict[str, PlatformProfile]:
    return {**BUILTIN, **load_custom_profiles()}


# ---------- helpers ----------

def get_product(product_id: str) -> dict:
    p = store.get_product(product_id)
    if p is None:
        raise HTTPException(404, "Product not found. Create it first with POST /products.")
    return p


def get_profile(platform_id: str) -> PlatformProfile:
    all_p = profiles()
    if platform_id not in all_p:
        raise HTTPException(404, f"Unknown platform: {platform_id}")
    return all_p[platform_id]


def card_of(product: dict) -> FactCard:
    return FactCard(**product["facts"])


def item_view(listing: dict, product: dict) -> dict:
    """A stored listing version as the web page and the API return it."""
    p = profiles().get(listing["platform"])
    stale = listing["facts_version"] != product["facts_version"]
    report = listing["report"] or {}
    return {"platform": p.name if p else listing["platform"], "platform_id": listing["platform"],
            "fields": listing["fields"], "check": report, "version": listing["version"],
            "source": listing["source"], "facts_version": listing["facts_version"],
            "profile_version": listing["profile_version"], "stale": stale,
            "profile_changed": bool(p) and p.version != listing["profile_version"],
            "export_status": export.export_status(listing, stale), "note": listing["note"]}


def save_version(product: dict, profile: PlatformProfile, fields: dict, source: str, report: dict, note: str = "") -> dict:
    return store.add_listing(product["id"], profile.id, fields, source, product["facts_version"], profile.version,
                             report, note)


def run(coro):
    """Run async work from sync code paths (jobs)."""
    return asyncio.run(coro)


async def refresh_consistency(product: dict) -> list[dict]:
    """Re-run cross-platform checks on the latest version of every platform and store them in the reports."""
    latest = store.latest_listings(product["id"])
    if len(latest) < 2:
        return []
    reports = {}
    for pid, item in latest.items():
        rep = item["report"] or {}
        rep["issues"] = [i for i in rep.get("issues", []) if i.get("rule") != "cross_platform_inconsistent"]
        rep["must_fix"] = sum(1 for i in rep["issues"] if must_fix(i))
        rep["status"] = "red" if rep["must_fix"] else ("yellow" if rep["issues"] else "green")
        reports[pid] = rep
    issues = add_consistency(reports, {pid: it["fields"] for pid, it in latest.items()})
    for pid, item in latest.items():
        store.set_report(item["id"], reports[pid])
    return issues


# ---------- health and platforms ----------

@app.get("/health")
def health():
    return {"status": "ok", "mode": config.MODE, "platforms": list(profiles()),
            "models": {"vision": config.VISION_MODEL, "text": config.TEXT_MODEL, "judge": config.JUDGE_MODEL,
                       "shopper_dev": config.SHOPPER_DEV_MODELS, "shopper_holdout": config.SHOPPER_HOLDOUT_MODEL,
                       "embed": config.EMBED_MODEL} if config.MODE != "demo" else "none (demo mode)",
            "image_backend": config.IMAGE_BACKEND, "max_repairs": config.MAX_REPAIRS}


@app.get("/platforms")
def platforms():
    return [p.summary() for p in profiles().values()]


@app.get("/platforms/{platform_id}")
def platform_detail(platform_id: str):
    return get_profile(platform_id).model_dump(mode="json")


@app.post("/platforms/custom")
def save_custom(profile: dict):
    """Create or replace a seller-defined platform. Same format as the built-in YAML profiles."""
    if profile.get("id") in BUILTIN:
        raise HTTPException(400, "This id belongs to a built-in platform. Copy it under a new id instead.")
    try:
        p = PlatformProfile(**{**profile, "custom": True})
        save_custom_profile(p)
    except (ValidationError, ValueError) as e:
        raise HTTPException(422, str(e))
    return p.summary()


@app.delete("/platforms/custom/{platform_id}")
def delete_custom(platform_id: str):
    if not delete_custom_profile(platform_id):
        raise HTTPException(404, "No custom platform with this id")
    return {"deleted": platform_id}


# ---------- products and fact cards ----------

@app.post("/products")
async def create_product(
    images_: list[UploadFile | str] = File(default=[], alias="images"),   # Swagger sends "" when no file is chosen
    description: str = Form(""),
    brand: str = Form(""),
    model: str = Form(""),
):
    """Upload photos and text; returns a draft fact card. Model output is never pre-confirmed."""
    image_bytes = [await f.read() for f in images_ if not isinstance(f, str)][:5]
    if config.MODE != "demo" and not image_bytes:
        raise HTTPException(400, "Please upload at least one product photo.")
    try:
        card = await extract_fact_card(image_bytes, description, brand, model)
    except LLMError as e:
        raise HTTPException(502, str(e))
    product_id = store.create_product(card.model_dump(), {"description": description})
    stored = []
    for data in image_bytes or ([DEMO_PHOTO.read_bytes()] if config.MODE == "demo" else []):
        stored.append(store.add_image(product_id, "original", data, "jpg",
                                      meta={"synthetic_demo_photo": not image_bytes}))
    return {"product_id": product_id, "facts": card, "facts_version": 1, "mode": config.MODE,
            "unconfirmed": unconfirmed(card), "problems": identity_problems(card), "images": stored,
            "completeness": completeness(card, profiles())}


@app.get("/products")
def products_list():
    return store.list_products()


@app.get("/products/{product_id}")
def product_detail(product_id: str):
    p = get_product(product_id)
    card = card_of(p)
    return {"product_id": p["id"], "facts": card, "facts_version": p["facts_version"],
            "unconfirmed": unconfirmed(card), "problems": identity_problems(card),
            "completeness": completeness(card, profiles()),
            "listings": {pid: item_view(it, p) for pid, it in store.latest_listings(p["id"]).items()},
            "images": store.list_images(p["id"])}


@app.put("/products/{product_id}/facts")
def save_facts(product_id: str, card: FactCard):
    """Save the fact card. A change bumps its version, so older listings and checks are marked stale."""
    p = get_product(product_id)
    version = store.save_facts(product_id, card.model_dump())
    stale = [pid for pid, it in store.latest_listings(product_id).items() if it["facts_version"] != version]
    return {"product_id": product_id, "facts": card, "facts_version": version, "unconfirmed": unconfirmed(card),
            "problems": identity_problems(card), "completeness": completeness(card, profiles()),
            "stale_listings": stale, "changed": version != p["facts_version"]}


@app.post("/products/{product_id}/facts/confirm")
def confirm_facts(product_id: str, keys: Optional[list[str]] = Query(None)):
    """The API twin of the page's "Confirm all filled values" button: mark the filled facts (all of them, or only
    `keys`) and the key features as confirmed, so a listing may use them. Values are not changed."""
    card = card_of(get_product(product_id))
    for k in ALL_FIELDS:
        fv = getattr(card, k)
        if fv.value and (keys is None or k in keys):
            fv.confirmed = True
    if keys is None or "key_features" in keys:
        for feat in card.key_features:
            feat.confirmed = True
    return save_facts(product_id, card)


@app.post("/products/{product_id}/images")
async def add_images(product_id: str, images_: list[UploadFile] = File(alias="images")):
    get_product(product_id)
    return [store.add_image(product_id, "original", await f.read(), "jpg") for f in images_[:5]]


@app.get("/products/{product_id}/images")
def list_images(product_id: str):
    get_product(product_id)
    return store.list_images(product_id)


@app.get("/media/{image_id}")
def media(image_id: str):
    img = store.get_image(image_id)
    if img is None or not Path(img["path"]).exists():
        raise HTTPException(404, "Image not found")
    return FileResponse(img["path"])


# ---------- copy ----------

class ListingRequest(BaseModel):
    product_id: str
    platforms: list[str]
    regenerate: bool = False      # True: skip the cache and write a new version (Regenerate button)
    auto_repair: bool = True      # repair must-fix problems (first generation + at most MAX_REPAIRS attempts)
    use_rag: bool = True


@app.post("/listing")
async def listing(req: ListingRequest):
    """Generate copy for each selected platform, check it, repair must-fix problems, and save every version."""
    product = get_product(req.product_id)
    card = card_of(product)
    problems = identity_problems(card)
    if problems:
        raise HTTPException(422, "Not enough confirmed facts to write a listing: " + " ".join(problems))
    results = {}
    for pid in req.platforms:
        profile = get_profile(pid)
        meta: dict = {}
        try:
            fields = await generate_listing(card, profile, force=req.regenerate, use_rag=req.use_rag, meta=meta)
            report = await review_listing(fields, profile, card)
        except LLMError as e:
            raise HTTPException(502, str(e))
        source = "regenerate" if req.regenerate else "generate"
        saved = save_version(product, profile, fields, source, report,
                             note=f"prompt {meta.get('prompt_version')}; RAG examples {len(meta.get('rag_examples', []))}")
        repair = None
        if req.auto_repair and report["must_fix"]:
            try:
                repair = await repair_listing(card, profile, fields, report)
            except LLMError as e:
                raise HTTPException(502, str(e))
            if repair["chosen_attempt"] > 0:
                saved = save_version(product, profile, repair["fields"], "repair", repair["report"],
                                     note=f"auto-repair: chosen attempt {repair['chosen_attempt']} of {repair['attempts']}")
        results[pid] = {"saved": saved, "repair": repair, "rag_examples": meta.get("rag_examples", []),
                        "bestsellers": meta.get("bestsellers", {})}
    await refresh_consistency(product)
    product = get_product(req.product_id)
    out = {}
    for pid, r in results.items():
        latest = store.latest_listing(product["id"], pid)
        view = item_view(latest, product)
        if r["repair"]:
            view["repair"] = {k: v for k, v in r["repair"].items() if k not in ("fields", "report")}
            view["repair"]["rounds"] = [{k: v for k, v in rd.items() if k not in ("report", "fields")} |
                                        {"must_fix": rd["report"]["must_fix"], "score": rd["report"]["score"]}
                                        for rd in r["repair"]["rounds"]]
        view["rag_examples"] = r["rag_examples"]
        view["bestsellers"] = r["bestsellers"]
        out[pid] = view
    return out


class SaveRequest(BaseModel):
    fields: dict
    note: str = ""
    source: Literal["edit", "optimize_shopper", "optimize_uniqueness", "optimize_both"] = "edit"


@app.put("/listings/{product_id}/{platform_id}")
async def save_listing(product_id: str, platform_id: str, req: SaveRequest):
    """Save the seller's edits as a new version, check that exact text, and update cross-platform checks."""
    product = get_product(product_id)
    profile = get_profile(platform_id)
    card = card_of(product)
    report = await review_listing(req.fields, profile, card)
    save_version(product, profile, req.fields, req.source, report, req.note)
    await refresh_consistency(product)
    return item_view(store.latest_listing(product_id, platform_id), get_product(product_id))


class KeepRequest(BaseModel):
    keep: dict                 # list field -> indexes the seller approved; text field -> true (approved) / false


@app.post("/listings/{product_id}/{platform_id}/regenerate-unapproved")
async def regenerate_unapproved_items(product_id: str, platform_id: str, req: KeepRequest):
    """Second round: keep what the seller ticked, rewrite only the rest of the latest saved version, check it and
    save it as a new version. Approved text is never changed (not even by auto-repair)."""
    product = get_product(product_id)
    profile = get_profile(platform_id)
    card = card_of(product)
    latest = store.latest_listing(product_id, platform_id)
    if latest is None:
        raise HTTPException(404, "Generate this listing first")
    keys = {f.key for f in profile.fields}
    bad = [k for k in req.keep if k not in keys]
    if bad:
        raise HTTPException(422, f"Unknown field(s) for {profile.name}: {', '.join(bad)}")
    try:
        fields = await regenerate_unapproved(card, profile, latest["fields"], req.keep)
        report = await review_listing(fields, profile, card)
    except LLMError as e:
        raise HTTPException(502, str(e))
    changed = sum(1 for k in req.keep for a, b in zip(
        latest["fields"][k] if isinstance(latest["fields"][k], list) else [latest["fields"][k]],
        fields[k] if isinstance(fields[k], list) else [fields[k]]) if a != b)
    kept = sum(len(v) if isinstance(v, list) else int(v is True) for v in req.keep.values())
    save_version(product, profile, fields, "regenerate_partial", report,
                 note=f"kept {kept} approved item(s), rewrote {changed}")
    await refresh_consistency(product)
    view = item_view(store.latest_listing(product_id, platform_id), get_product(product_id))
    view["partial"] = {"kept": kept, "rewritten": changed}
    return view


@app.get("/listings/{product_id}/{platform_id}/history")
def listing_history(product_id: str, platform_id: str):
    product = get_product(product_id)
    return [{**item_view(it, product), "created": it["created"]} for it in store.listing_history(product_id, platform_id)]


@app.post("/listings/{product_id}/{platform_id}/restore/{version}")
async def restore_version(product_id: str, platform_id: str, version: int):
    product = get_product(product_id)
    old = store.get_listing_version(product_id, platform_id, version)
    if old is None:
        raise HTTPException(404, "No such version")
    profile = get_profile(platform_id)
    report = await review_listing(old["fields"], profile, card_of(product))
    save_version(product, profile, old["fields"], "restore", report, f"restored from version {version}")
    await refresh_consistency(product)
    return item_view(store.latest_listing(product_id, platform_id), get_product(product_id))


class RepairRequest(BaseModel):
    product_id: str
    platform: str
    include_soft: bool = False
    keep: Optional[dict] = None    # the seller's approved text, never changed by repair


@app.post("/repair")
async def repair(req: RepairRequest):
    """Repair the latest version: only failing fields, at most MAX_REPAIRS attempts, then manual review."""
    product = get_product(req.product_id)
    profile = get_profile(req.platform)
    latest = store.latest_listing(req.product_id, req.platform)
    if latest is None:
        raise HTTPException(404, "Generate a listing for this platform first.")
    card = card_of(product)
    report = await review_listing(latest["fields"], profile, card)
    try:
        result = await repair_listing(card, profile, latest["fields"], report, include_soft=req.include_soft,
                                      keep=req.keep)
    except LLMError as e:
        raise HTTPException(502, str(e))
    if result["chosen_attempt"] > 0:
        save_version(product, profile, result["fields"], "repair", result["report"],
                     f"repair: chosen attempt {result['chosen_attempt']} of {result['attempts']}")
    await refresh_consistency(product)
    view = item_view(store.latest_listing(req.product_id, req.platform), get_product(req.product_id))
    view["repair"] = {k: v for k, v in result.items() if k not in ("fields", "report", "rounds")}
    view["repair"]["rounds"] = [{"attempt": r["attempt"], "changed": r["changed"], "seconds": r["seconds"],
                                 "must_fix": r["report"]["must_fix"], "score": r["report"]["score"]}
                                for r in result["rounds"]]
    return view


# ---------- checks ----------

class CheckRequest(BaseModel):
    platform: str
    listing: dict
    product_id: Optional[str] = None     # with a product, fact checks against its confirmed fact card run too


@app.post("/check")
@app.post("/check/compliance")
def check(req: CheckRequest):
    """Check a listing without saving it. Platform rules always; fact checks when product_id is given."""
    profile = get_profile(req.platform)
    if req.product_id:
        return review_sync(req.listing, profile, card_of(get_product(req.product_id)))
    return check_compliance(req.listing, profile)


class ProductRef(BaseModel):
    product_id: str


@app.post("/check/consistency")
async def check_consistency(req: ProductRef):
    """Every platform against the fact card, and the platforms against each other (latest versions)."""
    product = get_product(req.product_id)
    issues = await refresh_consistency(product)
    product = get_product(req.product_id)
    return {"cross_platform": issues,
            "platforms": {pid: item_view(it, product)["check"] for pid, it in store.latest_listings(product["id"]).items()}}


class FidelityRequest(BaseModel):
    product_id: str
    image_id: str


@app.post("/check/fidelity")
def check_fidelity(req: FidelityRequest):
    """Fidelity of a stored scene image (re-runs the comparison with the product's first photo)."""
    get_product(req.product_id)
    img = store.get_image(req.image_id)
    if img is None or img["product_id"] != req.product_id or img["kind"] != "scene":
        raise HTTPException(404, "Scene image not found for this product")
    originals = store.list_images(req.product_id, "original")
    if not originals:
        raise HTTPException(400, "The product has no original photo")
    from PIL import Image
    photo = Path(originals[0]["path"]).read_bytes()
    src = images.load_image(photo)
    m, _ = images.segment(src)
    canvas, mask, _ = scene.compose_for_scene(src, m, img["meta"].get("size", config.SCENE_SIZE))
    result = fidelity.compare(canvas, Image.open(img["path"]).convert("RGB"), mask)
    return {**result, "issues": fidelity.fidelity_issues(result, img["method"])}


# ---------- images ----------

class MainImageRequest(BaseModel):
    product_id: str
    platforms: list[str]
    image_id: Optional[str] = None       # which original photo; default: the first


@app.post("/main-image")
def main_image(req: MainImageRequest):
    """Compliant main image per platform: segmentation, background, fill ratio and size (no generative model)."""
    product = get_product(req.product_id)
    originals = store.list_images(req.product_id, "original")
    src = next((o for o in originals if o["id"] == req.image_id), originals[0] if originals else None)
    if src is None:
        raise HTTPException(400, "Upload a product photo first (POST /products/{id}/images).")
    data = Path(src["path"]).read_bytes()
    out = []
    for pid in req.platforms:
        rule = get_profile(pid).main_image
        try:
            img_bytes, ext, info = images.make_main_image(data, rule)
        except ValueError as e:
            raise HTTPException(422, str(e))
        n_images = 1 + len(store.list_images(req.product_id, "scene"))
        check_result = images.check_main_image(img_bytes, rule, image_count=n_images)
        out.append(store.add_image(req.product_id, "main", img_bytes, ext, platform=pid, method=info["segmenter"],
                                   meta={**info, "check": check_result, "source_image": src["id"]},
                                   facts_version=product["facts_version"]))
    return out


def refresh_image_counts(product_id: str) -> None:
    """Main-image checks count the product's images; scene images made later change that count."""
    n_images = 1 + len(store.list_images(product_id, "scene"))
    for img in store.list_images(product_id, "main"):
        check = (img.get("meta") or {}).get("check")
        profile = profiles().get(img.get("platform"))
        if check and profile:
            store.update_image_meta(img["id"], check=images.with_image_count(check, profile.main_image, n_images))


class SceneRequest(BaseModel):
    product_id: str
    methods: list[Literal["paste", "controlnet", "img2img"]] = ["paste"]
    count: int = Field(default=2, ge=1, le=3)
    seed: int = 0
    image_id: Optional[str] = None


@app.post("/scene-image")
def scene_image(req: SceneRequest):
    """Starts a background job (scene generation is slow). Poll GET /jobs/{id}."""
    product = get_product(req.product_id)
    originals = store.list_images(req.product_id, "original")
    src = next((o for o in originals if o["id"] == req.image_id), originals[0] if originals else None)
    if src is None:
        raise HTTPException(400, "Upload a product photo first.")
    card = card_of(product)

    def work(job_id):
        prompts = run(scene.scene_prompts(card, req.count))
        photo = Path(src["path"]).read_bytes()
        made = []
        for method in req.methods:
            for i, prompt in enumerate(prompts[: req.count]):
                out, meta = scene.generate_scene(photo, method, prompt, seed=req.seed + i)
                fid = fidelity.compare(meta.pop("_canvas"), out, meta.pop("_mask"))
                meta.update({"fidelity": fid, "issues": fidelity.fidelity_issues(fid, method), "source_image": src["id"]})
                made.append(store.add_image(req.product_id, "scene", images.to_bytes(out, "PNG"), "png",
                                            method=method, meta=meta, facts_version=product["facts_version"]))
        refresh_image_counts(req.product_id)
        return {"images": made}

    job_id = jobs.submit("scene_image", req.product_id, req.model_dump(), work)
    return {"job_id": job_id, "status": "queued", "image_backend": config.IMAGE_BACKEND,
            "note": None if config.IMAGE_BACKEND == "diffusers" else
            "Demo image backend: backgrounds are placeholders, not generated by a diffusion model."}


@app.get("/jobs/{job_id}")
def job_status(job_id: str):
    job = store.get_job(job_id)
    if job is None:
        raise HTTPException(404, "Job not found")
    return {**job, "progress": jobs.get_progress(job_id)}


# ---------- optimization (5.1, 5.2, 5.3) ----------

class OptimizeRequest(BaseModel):
    product_id: str
    platform: str
    mode: Literal["shopper", "uniqueness", "both"] = "both"
    split: Literal["dev", "final"] = "dev"   # "final" uses held-out questions and the held-out model
    apply: bool = False                      # save the rewritten copy as a new version
    background: bool = False                 # run as a job (the web page does this)
    refresh_setup: bool = False              # rebuild candidates/competitors instead of reusing the frozen ones
    quick: bool = True                       # quick AI shopper estimate (ignored for split="final")


async def _optimize(req: OptimizeRequest, job_id: Optional[str] = None) -> dict:
    product = get_product(req.product_id)
    profile = get_profile(req.platform)
    latest = store.latest_listing(req.product_id, req.platform)
    if latest is None:
        raise HTTPException(404, "Generate a listing for this platform first.")
    card = card_of(product)
    frozen = None if req.refresh_setup else store.latest_analysis(req.product_id, f"frozen:{req.platform}")
    report = await review_listing(latest["fields"], profile, card)
    progress = (lambda text: jobs.set_progress(job_id, text)) if job_id else None
    result = await optimize.optimize(card, profile, latest["fields"], report, req.mode, req.split, frozen,
                                     quick=req.quick, progress=progress)
    store.add_analysis(req.product_id, f"frozen:{req.platform}", {**(frozen or {}), **result["frozen"]})
    if req.apply:
        save_version(product, profile, result["fields"], f"optimize_{req.mode}", result["report"],
                     f"optimization ({req.mode}, {req.split})")
        await refresh_consistency(product)
    summary = {"mode": req.mode, "split": req.split, "quick": result["quick"], "applied": req.apply, "fields": result["fields"],
               "check": result["report"], "stages": [{k: v for k, v in s.items() if k not in ("fields", "report", "frozen")}
                                                     for s in result["stages"]]}
    store.add_analysis(req.product_id, f"optimize:{req.platform}", summary)
    return summary


@app.post("/optimize")
async def optimize_listing(req: OptimizeRequest):
    if req.background:
        job_id = jobs.submit("optimize", req.product_id, req.model_dump(), lambda _id: _optimize(req, _id))
        return {"job_id": job_id, "status": "queued"}
    try:
        return await _optimize(req)
    except LLMError as e:
        raise HTTPException(502, str(e))
    except ValueError as e:
        raise HTTPException(422, str(e))


class AnalyzeRequest(BaseModel):
    product_id: str
    platform: str
    split: Literal["dev", "final"] = "dev"
    apply: bool = False
    background: bool = False


@app.post("/analyze/ai-shopper")
async def analyze_ai_shopper(req: AnalyzeRequest):
    """5.1: simulated AI shopper: top-3 rate, reasons we were not chosen, missing information and a rewrite."""
    return await optimize_listing(OptimizeRequest(**req.model_dump(), mode="shopper"))


@app.post("/analyze/uniqueness")
async def analyze_uniqueness(req: AnalyzeRequest):
    """5.2: similarity to ~20 competitors, common claims, differentiating facts and a rewrite."""
    return await optimize_listing(OptimizeRequest(**req.model_dump(exclude={"split"}), mode="uniqueness"))


# ---------- whole pipeline ----------

class PipelineRequest(BaseModel):
    product_id: str
    platforms: list[str]
    main_images: bool = True
    scene_images: bool = False
    scene_methods: list[Literal["paste", "controlnet", "img2img"]] = ["paste"]


@app.post("/pipeline")
async def pipeline(req: PipelineRequest):
    """Copy (with repair) for every platform, main images, optional scene-image job, consistency report."""
    product = get_product(req.product_id)
    out = {"listings": await listing(ListingRequest(product_id=req.product_id, platforms=req.platforms))}
    if req.main_images and store.list_images(req.product_id, "original"):
        try:   # a photo the segmenter cannot cut out must not discard the copy that was already made
            out["main_images"] = main_image(MainImageRequest(product_id=req.product_id, platforms=req.platforms))
        except HTTPException as e:
            out["main_images_error"] = e.detail
    if req.scene_images:
        out["scene_job"] = scene_image(SceneRequest(product_id=req.product_id, methods=req.scene_methods))
    out["consistency"] = await refresh_consistency(product)
    return out


# ---------- export ----------

@app.get("/export/{product_id}")
def export_product(product_id: str, format: Literal["text", "csv", "zip", "html", "jsonld", "report"] = "text",
                   platform: Optional[str] = Query(None, description="html/jsonld: which platform's copy (default: first custom)")):
    """Export the latest saved version of each platform. Product id and format are separate on purpose."""
    product = get_product(product_id)
    all_p = profiles()
    card = card_of(product)
    latest = store.latest_listings(product_id)
    items = {}
    for pid, it in latest.items():
        if pid not in all_p:
            continue
        stale = it["facts_version"] != product["facts_version"]
        items[pid] = {**it, "status": export.export_status(it, stale)}
    if format == "text":
        return PlainTextResponse(export.to_text(items, all_p) if items else "No listings generated yet.")
    if format == "csv":
        return Response(export.to_csv(items, all_p), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="shelfready_{product_id}.csv"'})
    imgs = store.list_images(product_id)
    consistency = [i for it in items.values() for i in (it.get("report") or {}).get("issues", [])
                   if i.get("rule") == "cross_platform_inconsistent"]
    if format == "report":
        return PlainTextResponse(export.report_markdown(product_id, items, all_p, imgs, consistency))
    if format == "zip":
        data = export.build_zip(product_id, card, items, all_p, imgs, consistency,
                                {"mode": config.MODE, "facts_version": product["facts_version"]})
        return Response(data, media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="shelfready_{product_id}.zip"'})
    target = platform or next((pid for pid in items if all_p[pid].custom), next(iter(items), None))
    if target not in items:
        raise HTTPException(404, "No listing for that platform")
    urls = [img["url"] for img in imgs if img["kind"] == "main" and img["platform"] == target][:1] + \
           [img["url"] for img in imgs if img["kind"] == "scene"][:3]
    ld = export.json_ld(card, items[target]["fields"], urls)
    if format == "jsonld":
        return JSONResponse({"jsonld": ld, "validation": export.json_ld_validation(ld)})
    return PlainTextResponse(export.to_html(card, items[target]["fields"], urls, ld), media_type="text/html")


# Built frontend files. Mounted last so the API routes above are matched first.
DIST = Path(__file__).parent.parent / "frontend" / "dist"
if DIST.exists():
    app.mount("/", StaticFiles(directory=DIST, html=True), name="frontend")
