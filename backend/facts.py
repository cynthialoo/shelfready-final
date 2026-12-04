"""Fact card: photos + description + brand/model -> structured product facts.

Three kinds of fields (see proposal section 6):
- photo (visible in the photo): product name, color, material, shape, pattern
- inferred (needs confirmation): category, target audience, use scenarios
- seller (seller-provided): brand, model, dimensions, weight, capacity, origin -> the model must NOT fill these;
  they come only from seller input, or from numbers found by regex in the seller's description

What "confirmed" means (one rule everywhere): confirmed=True only when the seller typed the value or clicked
Confirm. Model output is never confirmed automatically, and only confirmed facts are used to write copy.
Key features follow the same rule, so they cannot become a back door for sizes, capacities or certifications.
"""
import json
import re
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, field_validator

from . import config
from .llm import chat_json

# "sample": a value of the built-in demo product that nobody typed or read (demo mode only)
Source = Literal["seller", "photo", "inferred", "model_lookup", "competitor_ref", "sample"]

PLACEHOLDERS = {"unknown", "n/a", "na", "none", "null", "not applicable", "not specified", "unspecified",
                "tbd", "-", "--", "?", "no", "nil", "not available", "not visible", "unclear", "copy pending"}


def clean_value(value: Optional[str]) -> Optional[str]:
    """Placeholder answers such as "Unknown" or "N/A" mean empty. Only whole-value matches are removed,
    so normal text such as "in/around" or a model number "XTBD7" is kept."""
    if value is None:
        return None
    v = " ".join(str(value).split())
    return None if not v or v.casefold().strip(" .") in PLACEHOLDERS else v


class FactValue(BaseModel):
    value: Optional[str] = None
    source: Optional[Source] = None
    confirmed: bool = False        # True only after the seller typed it or clicked Confirm
    note: Optional[str] = None     # e.g. why a value needs attention ("bare oz: weight or capacity?")

    @field_validator("value", mode="before")
    @classmethod
    def _clean(cls, v):
        return clean_value(v)


class FeatureItem(BaseModel):
    text: str
    source: Optional[Source] = "seller"
    confirmed: bool = True


class FactCard(BaseModel):
    product_name: FactValue = FactValue()
    # visible in the photo
    color: FactValue = FactValue()
    material: FactValue = FactValue()
    shape: FactValue = FactValue()
    pattern: FactValue = FactValue()
    # inferred, needs confirmation
    category: FactValue = FactValue()
    target_audience: FactValue = FactValue()
    use_scenarios: FactValue = FactValue()
    # seller-provided
    brand: FactValue = FactValue()
    model: FactValue = FactValue()
    dimensions: FactValue = FactValue()
    weight: FactValue = FactValue()
    capacity: FactValue = FactValue()
    origin: FactValue = FactValue()          # country of origin, seller-provided
    # key features; a plain string is accepted and treated as typed by the seller
    key_features: list[FeatureItem] = []

    @field_validator("key_features", mode="before")
    @classmethod
    def _features(cls, items):
        out = []
        for x in items or []:
            if isinstance(x, str):
                x = {"text": x, "source": "seller", "confirmed": True}
            elif isinstance(x, FeatureItem):
                x = x.model_dump()
            text = clean_value(x.get("text"))
            if text:
                out.append({**x, "text": text})
        return out


PHOTO_FIELDS = ["product_name", "color", "material", "shape", "pattern"]
INFERRED_FIELDS = ["category", "target_audience", "use_scenarios"]
SELLER_FIELDS = ["brand", "model", "dimensions", "weight", "capacity", "origin"]
ALL_FIELDS = PHOTO_FIELDS + INFERRED_FIELDS + SELLER_FIELDS

FACT_LABELS = {
    "product_name": "Product", "brand": "Brand", "model": "Model", "color": "Color",
    "material": "Material", "shape": "Shape", "pattern": "Pattern", "category": "Category",
    "target_audience": "Target audience", "use_scenarios": "Use scenarios",
    "dimensions": "Dimensions", "weight": "Weight", "capacity": "Capacity", "origin": "Made in",
}


def usable_facts(card: FactCard) -> dict[str, str]:
    """The facts that copy may use: confirmed and non-empty."""
    out = {}
    for key in ALL_FIELDS:
        fv = getattr(card, key)
        if fv.value and fv.confirmed:
            out[key] = fv.value
    return out


def feature_texts(card: FactCard, confirmed_only: bool = True) -> list[str]:
    return [f.text for f in card.key_features if f.confirmed or not confirmed_only]


def unconfirmed(card: FactCard) -> list[str]:
    keys = [k for k in ALL_FIELDS if getattr(card, k).value and not getattr(card, k).confirmed]
    keys += [f"key_features[{i}]" for i, f in enumerate(card.key_features, 1) if not f.confirmed]
    return keys


def identity_problems(card: FactCard) -> list[str]:
    """Is there enough confirmed product information to write a listing without guessing?
    A brand alone is not enough: we need to know what the product is and something about it."""
    facts = usable_facts(card)
    problems = []
    if not (facts.get("product_name") or facts.get("category")):
        problems.append("Confirm what the product is (product name or category).")
    descriptive = [k for k in ("color", "material", "shape", "pattern", "dimensions", "capacity", "weight") if k in facts]
    if not descriptive and not feature_texts(card):
        problems.append("Confirm at least one product attribute or key feature (for example color or material).")
    return problems


# The model may only output fields it can see or reasonably infer. Size and weight are not in the schema at all.
VISION_SCHEMA = {
    "type": "object",
    "properties": {
        **{k: {"type": "string"} for k in PHOTO_FIELDS + INFERRED_FIELDS},
        "key_features": {"type": "array", "items": {"type": "string"}},
    },
    "required": PHOTO_FIELDS + INFERRED_FIELDS + ["key_features"],
}

VISION_SYSTEM = (
    "You are a careful e-commerce catalog assistant. Look at the product photos and the seller's text. "
    "Fill only what you can actually see or reasonably infer. If you are not sure, use an empty string "
    "(never write 'Unknown' or 'N/A'). Never guess sizes, weights, capacities, prices or certifications, "
    "and do not put numbers with units into key_features. "
    "key_features: 3-6 short, concrete features that are visible in the photos or stated by the seller. "
    "Answer in English."
)

# Second try when the first answer left every photo field empty (seen in week 1 on a small wall-mirror photo):
# a shorter, simpler question often gets at least the product type, color and material.
VISION_RETRY_SYSTEM = (
    "Look at the product photo. What is this product, what is its main color and what is its main material? "
    "Fill product_name, category, color and material. Use an empty string for anything you cannot see. "
    "Answer in English."
)

# ---------- Find spec numbers in the seller's description with regex ----------
NUM = r"(\d+(?:\.\d+)?)"
DIM_RE = re.compile(NUM + r"\s*[x×*]\s*" + NUM + r"(?:\s*[x×*]\s*" + NUM + r")?\s*(cm|mm|in|inch|inches|\")", re.I)
WEIGHT_RE = re.compile(NUM + r"\s*(kg|g|lbs?|pounds?|oz|ounces?)\b(?!\s*capacity)", re.I)
CAPACITY_RE = re.compile(NUM + r"\s*(fl\.?\s*oz|ml|l|liters?|litres?|qt|quarts?|gal|gallons?|cups?)\b", re.I)
OZ_CAPACITY_RE = re.compile(r"(?:\b(?:holds?|capacity(?:\s+of)?:?)\s*" + NUM + r"\s*(?:oz|ounces?)\b)|(?:"
                            + NUM + r"\s*(?:oz|ounces?)\s+capacity\b)", re.I)
OZ_WEIGHT_CONTEXT_RE = re.compile(r"\b(?:net\s+weight|weighs?|weight)\s*:?\s*" + NUM + r"\s*(?:oz|ounces?)\b", re.I)


def parse_specs_detailed(text: str) -> tuple[dict[str, str], dict[str, str]]:
    """Returns (specs, notes). Notes explain values that are ambiguous and need the seller's attention."""
    specs, notes = {}, {}
    if m := DIM_RE.search(text):
        specs["dimensions"] = m.group(0).strip()
    if m := CAPACITY_RE.search(text):
        specs["capacity"] = m.group(0).strip()
    if "capacity" not in specs and (m := OZ_CAPACITY_RE.search(text)):
        specs["capacity"] = f"{m.group(1) or m.group(2)} oz"
    if m := OZ_WEIGHT_CONTEXT_RE.search(text):
        specs["weight"] = f"{m.group(1)} oz"
    # remove recognized capacities and context-labelled ounces before looking for other weights
    rest = OZ_WEIGHT_CONTEXT_RE.sub(" ", OZ_CAPACITY_RE.sub(" ", CAPACITY_RE.sub(" ", text)))
    weights = [m.group(0).strip() for m in WEIGHT_RE.finditer(rest)]
    is_oz = lambda w: w.lower().endswith(("oz", "ounce", "ounces"))
    clear = [w for w in weights if not is_oz(w)]      # g, kg, lb are always weight
    ounces = [w for w in weights if is_oz(w)]         # a bare oz can be weight or capacity
    if "weight" not in specs and clear:
        specs["weight"] = clear[0]
    if ounces:
        if "weight" in specs and "capacity" not in specs:
            specs["capacity"] = ounces[0]             # a clear weight exists, so the bare oz is more likely capacity
            notes["capacity"] = "Read from a bare 'oz'. Check that this is the capacity (fl oz), not a weight."
        elif "weight" not in specs:
            specs["weight"] = ounces[0]
            notes["weight"] = "Read from a bare 'oz'. Is this the weight, or the capacity (fl oz)?"
    return specs, notes


def parse_specs(text: str) -> dict[str, str]:
    return parse_specs_detailed(text)[0]


def seller_fields(description: str, brand: str, model: str) -> dict[str, FactValue]:
    out = {}
    if clean_value(brand):
        out["brand"] = FactValue(value=brand, source="seller", confirmed=True)
    if clean_value(model):
        out["model"] = FactValue(value=model, source="seller", confirmed=True)
    specs, notes = parse_specs_detailed(description)
    for k, v in specs.items():
        # numbers the seller wrote: source is seller, but the seller still confirms how they were read
        out[k] = FactValue(value=v, source="seller", confirmed=False, note=notes.get(k))
    return out


DEMO_FILE = Path(__file__).parent / "demo_data" / "demo_fact_card.json"


def for_vision(images: list[bytes]) -> list[bytes]:
    """Photos as the vision model gets them: RGB JPEG, longest side at most VISION_MAX_SIDE px. Phone and ABO
    originals are often 2000-3000 px (slow, and some encodings are refused by Ollama with HTTP 400)."""
    from .images import load_image, to_bytes
    out = []
    for data in images:
        try:
            img = load_image(data)
        except Exception:                                  # noqa: BLE001  not an image Pillow can read: send as is
            out.append(data)
            continue
        img.thumbnail((config.VISION_MAX_SIDE, config.VISION_MAX_SIDE))
        out.append(to_bytes(img, "JPEG", quality=90))
    return out


async def extract_fact_card(images: list[bytes], description: str, brand: str, model: str) -> FactCard:
    images = for_vision(images) if images and config.MODE != "demo" else images
    if config.MODE == "demo":
        card = FactCard(**json.loads(DEMO_FILE.read_text(encoding="utf-8")))
    else:
        user = f"Seller description: {description or '(none)'}\nBrand: {brand or '(unknown)'}\nModel: {model or '(unknown)'}"
        raw = await chat_json(config.VISION_MODEL, VISION_SYSTEM, user, VISION_SCHEMA, images=images)
        if images and not any(clean_value(raw.get(k)) for k in PHOTO_FIELDS):
            retry = await chat_json(config.VISION_MODEL, VISION_RETRY_SYSTEM, user, VISION_SCHEMA, images=images)
            raw = {**raw, **{k: v for k, v in retry.items() if v}}   # keep anything the first answer had
        card = FactCard()
        for k in PHOTO_FIELDS:
            if clean_value(raw.get(k)):
                setattr(card, k, FactValue(value=raw[k], source="photo", confirmed=False))
        for k in INFERRED_FIELDS:
            if clean_value(raw.get(k)):
                setattr(card, k, FactValue(value=raw[k], source="inferred", confirmed=False))
        card.key_features = [FeatureItem(text=f, source="photo", confirmed=False)
                             for f in raw.get("key_features", []) if clean_value(f)][:6]

    # seller-provided fields always win over demo data or model output
    for k, v in seller_fields(description, brand, model).items():
        setattr(card, k, v)
    return card
