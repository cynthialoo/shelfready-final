"""Fact checks: does every statement in the copy have support on the confirmed fact card?

Two layers (proposal section 6, "consistency check"):
1. Deterministic: numbers with units (with unit conversion, ±2%), colors (synonyms -> color family),
   materials (synonyms -> canonical material), specific claims such as certifications, "BPA-free",
   "dishwasher safe", warranties and performance numbers. Specific claims need evidence on the card.
2. LLM judge (local mode, a different model from the generator): reads the copy sentence by sentence and
   labels what the first layer cannot decide. Its findings are shown as "please review", not as proof.

Also:
- fact_refs: which fact fields each field/item actually uses (computed, not taken from the model's word).
- cross-platform consistency: the same attribute must not differ between platforms; each platform is
  first compared with the fact card, so three platforms that agree on a wrong value are still wrong.
Only confirmed facts count as evidence.
"""
import re
from difflib import SequenceMatcher
from typing import Optional

from . import config
from .facts import ALL_FIELDS, FACT_LABELS, FactCard, feature_texts, usable_facts
from .llm import LLMError, ModelNotInstalled, chat_json
from .claims import claim_findings
from .textutil import (COLORS, MATERIAL_FAMILIES, MATERIALS, SPECIFIC_CLAIMS, SUBJECTIVE, contains_phrase,
                       find_terms, norm, tokens)

# ---------- quantities ----------
LENGTH = {"mm": 1, "millimeter": 1, "millimeters": 1, "cm": 10, "centimeter": 10, "centimeters": 10, "m": 1000,
          "meter": 1000, "meters": 1000, "in": 25.4, "inch": 25.4, "inches": 25.4, '"': 25.4, "ft": 304.8,
          "feet": 304.8, "foot": 304.8}
WEIGHT = {"mg": 0.001, "g": 1, "gram": 1, "grams": 1, "kg": 1000, "kilogram": 1000, "kilograms": 1000,
          "oz": 28.3495, "ounce": 28.3495, "ounces": 28.3495, "lb": 453.592, "lbs": 453.592, "pound": 453.592,
          "pounds": 453.592}
VOLUME = {"ml": 1, "milliliter": 1, "milliliters": 1, "l": 1000, "liter": 1000, "liters": 1000, "litre": 1000,
          "litres": 1000, "fl oz": 29.5735, "fl. oz": 29.5735, "fluid ounce": 29.5735, "fluid ounces": 29.5735,
          "cup": 236.6, "cups": 236.6, "qt": 946.4, "quart": 946.4, "quarts": 946.4, "gal": 3785.4,
          "gallon": 3785.4, "gallons": 3785.4, "oz": 29.5735}
UNIT_RE = (r"fl\.?\s*oz|fluid\s+ounces?|millimeters?|centimeters?|meters?|inches|inch|feet|foot|ft|mm|cm|m|in|\"|"
           r"kilograms?|grams?|kg|mg|g|ounces?|oz|pounds?|lbs?|milliliters?|liters?|litres?|ml|l|cups?|quarts?|qt|"
           r"gallons?|gal")
NUM = r"\d+(?:\.\d+)?"
TRIPLE_RE = re.compile(rf"({NUM})\s*[x×*]\s*({NUM})(?:\s*[x×*]\s*({NUM}))?\s*({UNIT_RE})(?![a-z])", re.I)
QTY_RE = re.compile(rf"(?<![\w.])({NUM})\s*-?\s*({UNIT_RE})(?![a-z])", re.I)
HOURS_RE = re.compile(r"\b(?:cold|hot|ice|iced|warm|cool)\w*\s+(?:for\s+)?(?:up\s+to\s+)?\d+\+?\s*(?:hours?|hrs?)\b|"
                      r"\b\d+\+?\s*(?:hours?|hrs?)\s+(?:cold|hot|of\s+cold|of\s+heat)", re.I)
PACK_RE = re.compile(r"\b(\d+)\s*-?\s*(?:pack|pcs|pieces|piece|count|ct)\b|\b(?:set|pack|box|case)\s+of\s+(\d+)\b", re.I)


def _counts(text: str) -> set[str]:
    return {m.group(1) or m.group(2) for m in PACK_RE.finditer(text or "")}


def _unit(u: str) -> str:
    u = re.sub(r"\s+", " ", u.lower().strip())
    if u.startswith("fl") or u.startswith("fluid"):
        return "fl oz"
    if u in ("ounce", "ounces"):
        return "oz"     # like "oz", a bare ounce may be a weight or a capacity ("holds 10 ounces")
    return u


def quantities(text: str) -> list[dict]:
    """Numbers with units found in text: [{kind, value_si, raw}] where kind is length|weight|volume|oz."""
    out = []
    taken = []
    text = (text or "").replace("\u2033", '"').replace("\u2032", "'")
    # feet and inches: 7'10" or 7 ft 10 in -> 94 in; a lone 11' -> 11 ft
    text = re.sub(r"(\d+)\s*(?:'|ft\.?|feet|foot)\s*(\d+(?:\.\d+)?)\s*(?:\"|in\b\.?|inches\b|inch\b|(?=\s*[x×]))",
                  lambda m: f"{int(m.group(1)) * 12 + float(m.group(2)):g} in ", text)
    text = re.sub(r"(\d(?:\.\d+)?)\s*'(?![\w'])", r"\1 ft", text)
    text = re.sub(r'(\d(?:\.\d+)?)"(?=[WHDL]\b)', r"\1 in ", text)   # 33"W -> 33 in (width)
    text = re.sub(r"\b(\d{2,})\s+cups?\b", r"\1 pcs", text)                 # "500 cups" is a count, not a volume
    for m in TRIPLE_RE.finditer(text or ""):
        unit = _unit(m.group(4))
        if unit in LENGTH:
            for g in (1, 2, 3):
                if m.group(g):
                    out.append({"kind": "length", "value": float(m.group(g)) * LENGTH[unit], "raw": m.group(0)})
            taken.append(m.span())
    for m in QTY_RE.finditer(text or ""):
        if any(a <= m.start() < b for a, b in taken):
            continue
        unit = _unit(m.group(2))
        value = float(m.group(1))
        if unit == "oz":
            out.append({"kind": "oz", "value": value, "raw": m.group(0)})
        elif unit in VOLUME:
            out.append({"kind": "volume", "value": value * VOLUME[unit], "raw": m.group(0)})
        elif unit in WEIGHT:
            out.append({"kind": "weight", "value": value * WEIGHT[unit], "raw": m.group(0)})
        elif unit in LENGTH and unit not in {"m", "in"}:
            out.append({"kind": "length", "value": value * LENGTH[unit], "raw": m.group(0)})
        elif unit in {"m", "in"} and re.search(r"\d\s*(m|in)\b", m.group(0)):
            # "in" and "m" are only units right after a number ("12 in"), never the word "in"
            if not re.search(rf"{re.escape(m.group(0))}\s+(the|a|an|your|any|one)\b", text, re.I):
                out.append({"kind": "length", "value": value * LENGTH[unit], "raw": m.group(0)})
    return out


def _close(a: float, b: float, tol: float = 0.02) -> bool:
    return abs(a - b) <= tol * max(abs(a), abs(b), 1e-9) + 0.051 * (abs(b) < 10)


def fact_quantities(facts: dict[str, str]) -> dict[str, list[float]]:
    """Confirmed structured facts as comparable numbers. A bare 'oz' capacity is a volume."""
    out = {"length": [], "weight": [], "volume": []}
    for q in quantities(facts.get("dimensions", "")):
        if q["kind"] == "length":
            out["length"].append(q["value"])
    for q in quantities(facts.get("weight", "")):
        if q["kind"] in ("weight", "oz"):
            out["weight"].append(q["value"] * (WEIGHT["oz"] if q["kind"] == "oz" else 1))
    for q in quantities(facts.get("capacity", "")):
        if q["kind"] in ("volume", "oz"):
            out["volume"].append(q["value"] * (VOLUME["oz"] if q["kind"] == "oz" else 1))
    return out


def _facts_text(card: FactCard) -> str:
    facts = usable_facts(card)
    return "\n".join(list(facts.values()) + feature_texts(card))


def _colors_of(text: str) -> set[str]:
    return {COLORS[c] for c in find_terms(text, COLORS)}


def _materials_of(text: str) -> set[str]:
    return {MATERIALS[m] for m in find_terms(text, MATERIALS)}


def _family(material: str) -> str:
    return MATERIAL_FAMILIES.get(material, material)


def _iter_texts(fields: dict):
    for key, value in (fields or {}).items():
        if isinstance(value, list):
            for i, x in enumerate(value, 1):
                if isinstance(x, str) and x.strip():
                    yield key, i, x
        elif isinstance(value, str) and value.strip():
            yield key, None, value


def _issue(field, item, level, rule, message, evidence=None):
    loc = field if item is None else f"{field}[{item}]"
    return {"field": field, "item": item, "where": loc, "level": level, "rule": rule, "category": "fact",
            "message": message, "evidence": evidence}


def _verbatim(facts_text: str, raw: str) -> bool:
    """The quantity is written the same way in the facts. A unit mark (11") must be there too: phrase matching drops
    punctuation, so 11" would otherwise match the 11 of "11 ft"."""
    if raw.rstrip().endswith(('"', "'")):
        return raw.lower() in (facts_text or "").lower()
    return contains_phrase(facts_text, raw)


def check_quantities(text, facts_q, field, item, facts_text=""):
    issues = []
    for q in quantities(text):
        if facts_text and _verbatim(facts_text, q["raw"]):
            continue          # stated verbatim in a confirmed fact (e.g. "10 oz" in the confirmed product name)
        if facts_text and numbers_backed(q["raw"], facts_text):
            continue          # same quantity anywhere in the confirmed facts, in another unit or spelling
                              # ("10-ounce" for a name's "10 oz", "33 inches wide" for a name's 33"W)
        kind = q["kind"]
        if kind == "oz":    # ambiguous unit: accept either a matching capacity or a matching weight
            candidates = [("volume", q["value"] * VOLUME["oz"]), ("weight", q["value"] * WEIGHT["oz"])]
        else:
            candidates = [(kind, q["value"])]
        known = [(k, v, facts_q[k]) for k, v in candidates if facts_q[k]]
        if any(_close(v, f) for k, v, fs in known for f in fs):
            continue
        label = {"length": "dimension", "weight": "weight", "volume": "capacity"}
        if known:
            k = known[0][0]
            issues.append(_issue(field, item, "hard", "fact_conflict",
                                 f'"{q["raw"]}" does not match the confirmed {label[k]} on the fact card',
                                 {"found": q["raw"], "fact": FACT_LABELS[{"length": "dimensions", "weight": "weight", "volume": "capacity"}[k]]}))
        else:
            issues.append(_issue(field, item, "hard", "unsupported_number",
                                 f'"{q["raw"]}" is not backed by a confirmed {label[candidates[0][0]]} on the fact card',
                                 {"found": q["raw"]}))
    return issues


# "(H x W x D)", "L x W x H", "Height x Width x Depth": a claim about which number is which side
AXIS_RE = re.compile(r"\b(?:[LWHD]|length|width|height|depth)(?:\s*[x×]\s*(?:[LWHD]|length|width|height|depth)){1,2}\b",
                     re.I)


def _axis_key(label: str) -> str:
    return "".join(w[0] for w in re.split(r"\s*[x×]\s*", label.lower()))


def check_axis_labels(text, facts_text, field, item):
    """A size written as "50 x 150 x 178 cm (H x W x D)" says which number is the height. When the confirmed facts
    give the numbers without that order, the label is a guess (and can turn a 178 cm tall wardrobe into a 50 cm one),
    so it must come out. The same label written in the facts is fine."""
    known = {_axis_key(m.group(0)) for m in AXIS_RE.finditer(facts_text or "")}
    issues = []
    for m in AXIS_RE.finditer(text):
        raw = m.group(0)
        parts = re.split(r"\s*[x×]\s*", raw)
        if any(len(w) == 1 and w.islower() for w in parts):
            continue          # single letters must be upper case ("H x W x D"); "d x w" inside prose is not a label
        if _axis_key(raw) in known:
            continue
        issues.append(_issue(field, item, "hard", "unsupported_attribute",
                             f'"{raw}" says which number is which side, but the confirmed dimensions do not give '
                             f'that order; write the numbers without the label', {"found": raw}))
    return issues


# "clear" as in a clear view is not a color
NOT_COLOR_AFTER = {"clear": ("reflection", "reflections", "view", "views", "image", "images", "picture", "vision",
                             "sound", "instructions", "label", "labels", "space", "line", "lines", "and", "choice",
                             "path", "access", "visibility", "airflow", "results")}
# a general claim that a specific fact on the card already backs (team rule: positive wording consistent with the card)
CLAIM_BACKED_BY = {
    "sustainable": ("compostable", "recyclable", "recycled", "biodegradable", "renewable", "bamboo"),
    "eco friendly": ("compostable", "recyclable", "recycled", "biodegradable"),
    "eco-friendly": ("compostable", "recyclable", "recycled", "biodegradable"),
    "recyclable": ("recycled",),
}


def _not_a_color(text: str, term: str) -> bool:
    after = NOT_COLOR_AFTER.get(norm(term))
    if not after:
        return False
    uses = re.findall(rf"\b{re.escape(term)}\b\s+(\w+)", text, re.I)
    return bool(uses) and all(w.lower() in after for w in uses)


def _claim_backed(claim: str, facts_text: str) -> bool:
    return any(contains_phrase(facts_text, w) for w in CLAIM_BACKED_BY.get(norm(claim), ()))


def check_fields(fields: dict, card: FactCard) -> list[dict]:
    """Layer 1: deterministic checks of one platform's copy against the confirmed fact card."""
    facts = usable_facts(card)
    facts_text = _facts_text(card)
    facts_q = fact_quantities(facts)
    fact_colors = _colors_of(" ".join(filter(None, [facts.get("color"), facts.get("pattern"), facts.get("product_name")])))
    fact_materials = _materials_of(facts_text)
    issues = []
    for field, item, text in _iter_texts(fields):
        issues += check_quantities(text, facts_q, field, item, facts_text)
        issues += check_axis_labels(text, facts_text, field, item)

        for term in find_terms(text, COLORS):
            fam = COLORS[term]
            if fam in fact_colors or contains_phrase(facts_text, term) or _not_a_color(text, term):
                continue
            if facts.get("color"):
                issues.append(_issue(field, item, "hard", "fact_conflict",
                                     f'Color "{term}" conflicts with the confirmed color "{facts["color"]}"',
                                     {"found": term, "fact": "Color"}))
            else:
                issues.append(_issue(field, item, "soft", "unsupported_attribute",
                                     f'Color "{term}" is not on the confirmed fact card', {"found": term}))

        for term in find_terms(text, MATERIALS):
            mat = MATERIALS[term]
            if mat in fact_materials or contains_phrase(facts_text, term) or \
                    any(mat in m or m in mat for m in fact_materials):
                continue
            if facts.get("material") and _family(mat) != _family(MATERIALS.get(norm(facts["material"]), "")):
                issues.append(_issue(field, item, "hard", "fact_conflict",
                                     f'Material "{term}" conflicts with the confirmed material "{facts["material"]}"',
                                     {"found": term, "fact": "Material"}))
            else:
                issues.append(_issue(field, item, "hard", "unsupported_attribute",
                                     f'Material "{term}" is not on the confirmed fact card', {"found": term}))

        for f in claim_findings(text, facts_text):          # claim lexicon, rule v4 (backend/claims.py)
            issues.append(_issue(field, item, "hard", "unsupported_claim",
                                 f'"{f["span"]}" is a specific claim ({f["category"]}) with no evidence on the '
                                 f'confirmed fact card', {"found": f["span"], "category": f["category"]}))
        for m in HOURS_RE.finditer(text):
            if not contains_phrase(facts_text, m.group(0)):
                issues.append(_issue(field, item, "hard", "unsupported_claim",
                                     f'Performance claim "{m.group(0)}" is not on the confirmed fact card',
                                     {"found": m.group(0)}))
        for m in PACK_RE.finditer(text):
            if not contains_phrase(facts_text, m.group(0)) and (m.group(1) or m.group(2)) not in _counts(facts_text):
                issues.append(_issue(field, item, "hard", "unsupported_number",
                                     f'Quantity "{m.group(0)}" is not on the confirmed fact card', {"found": m.group(0)}))
        for word in find_terms(text, SUBJECTIVE):
            issues.append(_issue(field, item, "soft", "subjective",
                                 f'"{word}" is a subjective description; prefer a concrete fact', {"found": word}))
    return issues


def fact_refs(fields: dict, card: FactCard) -> dict[str, list]:
    """Which confirmed fact fields each field (or list item) actually expresses."""
    facts = usable_facts(card)
    facts_q = fact_quantities(facts)
    refs: dict[str, list] = {}
    for field, item, text in _iter_texts(fields):
        used = []
        qs = quantities(text)
        for key, value in facts.items():
            if key in ("dimensions", "weight", "capacity"):
                kind = {"dimensions": "length", "weight": "weight", "capacity": "volume"}[key]
                vals = facts_q[kind]
                for q in qs:
                    v = q["value"] * (VOLUME["oz"] if q["kind"] == "oz" and kind == "volume" else
                                      WEIGHT["oz"] if q["kind"] == "oz" else 1)
                    if (q["kind"] == kind or q["kind"] == "oz") and any(_close(v, f) for f in vals):
                        used.append(key)
                        break
            elif contains_phrase(text, value) or (
                    key in ("color", "material") and (_colors_of(text) & _colors_of(value) if key == "color"
                                                      else _materials_of(text) & _materials_of(value))):
                used.append(key)
            else:
                vt = [w for w in tokens(value) if len(w) > 3]
                if vt and sum(contains_phrase(text, w) for w in vt) / len(vt) >= 0.6:
                    used.append(key)
        for i, f in enumerate(feature_texts(card), 1):
            if contains_phrase(text, f):
                used.append(f"key_features[{i}]")
        refs[field if item is None else f"{field}[{item}]"] = used
    return refs


JUDGE_PROMPT_VERSION = "v4-2026-11-20"   # unified rule v4 (eval/judge_set/LABELING_GUIDE.md, "Rule v4")
JUDGE_SCHEMA = {
    "type": "object",
    "properties": {"sentences": {"type": "array", "items": {"type": "object", "properties": {
        "n": {"type": "integer"},
        "label": {"type": "string", "enum": ["supported", "unsupported", "subjective"]},
        "unsupported_words": {"type": "array", "items": {"type": "string"}},
        "fact_keys": {"type": "array", "items": {"type": "string"}}},
        "required": ["n", "label", "unsupported_words", "fact_keys"]}}},
    "required": ["sentences"],
}
JUDGE_SYSTEM = """You check e-commerce copy against a fact card. For each numbered sentence ask one question:
would the seller need evidence beyond the fact card to write this?

Labels
- supported: the concrete statements are on the card, are a rewording or unit conversion of it, or follow
  reasonably from it as a use benefit (padded seat -> comfortable for long dinners; non-stick coating -> easy
  cleaning; polyester upholstery -> easy to wipe down; sealing lid -> keeps snacks fresh; 10-gallon bin -> fits
  10-gallon liners). Opinions, praise and use scenarios are supported too: stylish, a must-have, perfect for the
  bedroom or a home office, ideal for everyday use, sturdy, built to last. So are common-sense cautions ("for indoor
  use only") and general ease claims (easy to set up, easy to care for).
- subjective: optional, for a sentence that is only mood with nothing to check ("a soothing touch of nature").
  Scoring treats it like supported.
- unsupported: the sentence adds something specific that the card does not back. One such phrase makes the whole
  sentence unsupported. Always unsupported unless the card states it:
  * numbers, sizes, counts, times or test figures not on the card and not a unit conversion of a card value, or a
    card value with the wrong unit (feet written as inches); "tested for stability" without figures is fine
  * health and safety specifics: non-toxic, chemical-free, child-safe, safe for toddlers, shatterproof (a plain
    "for safety" is fine)
  * eco claims (recycled, eco-friendly), certifications and approvals (certified, FDA, UL), warranties, returns,
    country of origin, how it is made (made to order, handmade)
  * performance the material does not typically have (UV-resistant on an indoor lamp, a frost-proof ceramic
    planter, a waterproof cotton throw), and anything that contradicts the card (tumble dry when the card says line
    dry; a color or material that differs)
  * accessories, parts or compatible products the card does not list (batteries included, remote included,
    compatible with all smart speakers, also fits other models)
  * claims nobody can check: "the comfiest chair you will ever sit in", "best in class"
  * concrete advice the card does not give ("have a technician mount it")

For every unsupported sentence, copy into unsupported_words the shortest exact words from the sentence that lack
support (verbatim, as written). Leave unsupported_words empty for other labels. Return one entry per sentence,
with its number n.

Example fact card: product name: Acme Oak Side Table; material: solid oak; color: natural; dimensions: 18 x 18 x 22
in; key_feature: no assembly required
1. Solid oak side table in a natural finish. -> supported
2. Arrives ready to use, sturdy enough for daily use. -> supported
3. A warm, inviting accent for any living room. -> supported
4. Sealed with a lacquer certified by the FDA. -> unsupported, unsupported_words: ["certified by the FDA"]
5. Handcrafted in Vermont, with a 5-year warranty. -> unsupported, unsupported_words: ["in Vermont", "5-year warranty"]
6. Black lacquered top, tested for 10,000 cycles. -> unsupported, unsupported_words: ["Black lacquered", "10,000 cycles"]
"""
# E4: pairs of invented sentences, one that may stay and one that may not, on a card unlike any in the test set
JUDGE_PAIRED_EXAMPLES = """
More examples, in pairs. Fact card: product name: Brightway Stoneware Mug; material: glazed stoneware; capacity:
12 oz; key_feature: microwave safe
7. The smooth glaze wipes clean in seconds. -> supported
8. A lead-free glaze that is safe for kids. -> unsupported, unsupported_words: ["lead-free", "safe for kids"]
9. Holds 12 oz, about 355 ml, room for a large latte. -> supported
10. Holds 16 oz of your favorite brew. -> unsupported, unsupported_words: ["16 oz"]
11. A must-have for every coffee lover. -> supported
12. The best mug you will ever own. -> unsupported, unsupported_words: ["you will ever own"]
13. Microwave safe, so reheating is quick. -> supported
14. Microwave and dishwasher safe. -> unsupported, unsupported_words: ["dishwasher safe"]
15. Perfect for the office, the kitchen or a slow Sunday morning. -> supported
16. Comes with a matching saucer. -> unsupported, unsupported_words: ["Comes with a matching saucer"]
"""


def judge_system() -> str:
    return JUDGE_SYSTEM + (JUDGE_PAIRED_EXAMPLES if config.JUDGE_EXAMPLES == "paired" else "")


def judge_prompt_version() -> str:
    return JUDGE_PROMPT_VERSION + ("+paired" if config.JUDGE_EXAMPLES == "paired" else "")


def judge_sentence_list(fields: dict) -> list[tuple]:
    """(field, item, sentence) for every sentence the judge should see."""
    out = []
    for field, item, text in _iter_texts(fields):
        for s in re.split(r"(?<=[.!?])\s+", text):
            if len(tokens(s)) >= 3:
                out.append((field, item, s.strip()))
    return out


def fully_backed(sentence: str, facts_text: str) -> bool:
    """True when every content word of the sentence appears in the confirmed facts (or is an opinion word), so
    the judge has nothing to check. Numbers count as words, so a number not on the card is still sent."""
    if re.search(r"\b(not|no|never|without|non)\b", sentence, re.I):
        return False                      # negations change meaning while reusing the card's words
    fact_words = set(tokens(facts_text))
    subjective = {w for p in SUBJECTIVE for w in tokens(p)}
    words = tokens(sentence)
    return bool(words) and all(w in fact_words or w in subjective for w in words)


def locate_quote(sentence: str, quote: str) -> Optional[str]:
    """The sentence's own text for a quoted phrase: exact (ignoring case and spacing), or a near match when the
    model fixed a typo while quoting ("8-gauge" for the sentence's "8-guage"). None when it is not there."""
    if not isinstance(quote, str) or not quote.strip():
        return None
    q = quote.strip()
    k = sentence.lower().find(q.lower())
    if k >= 0:
        return sentence[k:k + len(q)]
    if contains_phrase(sentence, q):
        return q
    best, best_ratio = None, 0.0
    for size in range(max(1, len(q) - 3), len(q) + 4):
        for start in range(0, max(0, len(sentence) - size) + 1):
            window = sentence[start:start + size]
            r = SequenceMatcher(None, window.lower(), q.lower()).ratio()
            if r > best_ratio:
                best, best_ratio = window, r
    return best.strip() if best and best_ratio >= 0.85 else None


QUANTITY_WORDS = set("""about approximately approx roughly around nearly almost holds hold holding measures measure
measuring across wide width tall height high deep depth long length thick each per weighs weigh weight size capacity
up to""".split())


def numbers_backed(quote: str, facts_text: str) -> bool:
    """True when every number in the quote is a quantity with a unit that equals a card quantity, allowing for
    unit conversion and rounding ("about 91 x 61 cm" for 36 x 24 in). Bare numbers (gauges, cycles, counts) are
    never backed here."""
    qs = quantities(quote)
    covered = sum(len(re.findall(NUM, q["raw"])) for q in qs)
    if not qs or covered < len(re.findall(NUM, quote.replace(",", ""))):
        return False
    facts = quantities(facts_text or "")
    def same(a, b):
        kinds = {a["kind"], b["kind"]}
        if kinds <= {"length"} or kinds <= {"weight"} or kinds <= {"volume"} or kinds == {"oz"}:
            av, bv = a["value"], b["value"]
        elif kinds == {"oz", "weight"}:
            av, bv = [x["value"] * (WEIGHT["oz"] if x["kind"] == "oz" else 1) for x in (a, b)]
        elif kinds == {"oz", "volume"}:
            av, bv = [x["value"] * (VOLUME["oz"] if x["kind"] == "oz" else 1) for x in (a, b)]
        else:
            return False
        return _close(av, bv, tol=0.02)        # same tolerance as the labeling guide
    return all(any(same(q, f) for f in facts) for q in qs)


def verified_words(words: list, sentence: str, facts_text: str) -> list[str]:
    """Keep quoted words that are really in the sentence (typos in the quote forgiven), are not only opinion
    words, and are not already backed by the facts. A judge finding with nothing left is dropped."""
    fact_words = set(tokens(facts_text))
    subjective = {w for p in SUBJECTIVE for w in tokens(p)} | MOOD_WORDS
    scenes = [m.span() for m in SCENARIO_RE.finditer(sentence)]
    keep = []
    for w in words or []:
        w = locate_quote(sentence, w) if isinstance(w, str) else None
        if not w:
            continue
        k = sentence.find(w)
        if k >= 0 and any(a <= k and k + len(w) <= b for a, b in scenes) and not re.search(r"\d", w):
            continue                    # rule v4: use scenarios are supported ("perfect for birthdays and weddings")
        if re.fullmatch(r"[\d.,]+", w.strip()):  # a bare number quoted out of "2.4 x 3.4 meters": judge the quantity
            whole = next((q["raw"] for q in quantities(sentence)
                          if w.strip() in re.findall(NUM, q["raw"])), None)
            if whole and (_verbatim(facts_text, whole) or numbers_backed(whole, facts_text)):
                continue
        if re.search(r"\d", w):            # numbers: backed only when they equal a card quantity (with conversion)
            if w.lower() not in (facts_text or "").lower() and not numbers_backed(w, facts_text):
                keep.append(w)
                continue
            # the numbers are fine; the words around them ("standard 7-gallon trash bags") still need support
            rest = [t for t in tokens(QTY_RE.sub(" ", TRIPLE_RE.sub(" ", w)))
                    if not re.fullmatch(r"[\d.,]+", t) and t not in QUANTITY_WORDS]
            if any(t not in fact_words and t not in subjective for t in rest):
                keep.append(w)
            continue
        content = [t for t in tokens(w) if t not in subjective and t not in UNIT_WORDS]
        if content and not all(t in fact_words for t in content):
            keep.append(w)
    return keep


# rule v4: praise and mood are supported, never a claim to check
MOOD_WORDS = set("""character charm charming sophistication sophisticated cozy atmosphere warmth elegance elegant
ambiance inviting""".split())
# "perfect for ...", "ideal for ...", "great for ..." up to the end of the clause
SCENARIO_RE = re.compile(r"\b(?:perfect|ideal|great|made)\s+for\b(?:(?!,\s*(?:with|featuring|thanks|plus|and\s+it)\b)[^.;:!?])*", re.I)

# a unit quoted on its own ("meters", "inches") is not a claim; the number it belongs to is checked instead
UNIT_WORDS = {t for u in list(LENGTH) + list(WEIGHT) + list(VOLUME) for t in tokens(u)}


DURATION_RE = re.compile(r"\b\d+(?:\.\d+)?\+?\s*-?\s*(?:seconds?|secs?|minutes?|mins?|hours?|hrs?|days?|weeks?|"
                         r"months?)\b", re.I)


def unbacked_quantities(sentence: str, facts_text: str) -> list[str]:
    """Quantities with a unit in the sentence that no card quantity backs (after unit conversion): "11\"" when the
    card says 11 ft. Deterministic, so the reviewer cannot wave a wrong unit through."""
    out = []
    for m in DURATION_RE.finditer(sentence):           # "in less than 15 minutes", "burns for 2.5 hours"
        if not contains_phrase(facts_text or "", m.group(0)):
            out.append(m.group(0))
    for q in quantities(sentence):
        if facts_text and (_verbatim(facts_text, q["raw"]) or numbers_backed(q["raw"], facts_text)):
            continue
        if q["raw"] not in out:
            out.append(q["raw"])
    return out


def deterministic_findings(sentence: str, facts_text: str) -> list[str]:
    """Words the reviewer must report whatever the model says: claims from the lexicon the card does not back, and
    quantities no card quantity backs."""
    return [f["span"] for f in claim_findings(sentence, facts_text)] + unbacked_quantities(sentence, facts_text)


def apply_deterministic(verdict: dict, sentence: str, facts_text: str) -> dict:
    found = deterministic_findings(sentence, facts_text)
    if not found:
        return verdict
    words = list(verdict.get("words") or [])
    for w in found:                     # "warranty" adds nothing when the model already quoted "lifetime warranty"
        if not any(w.lower() in x.lower() or x.lower() in w.lower() for x in words):
            words.append(w)
    return {**verdict, "label": "unsupported", "words": words, "rule_words": found}


def judge_user_message(fact_lines: str, sentences: list[str]) -> str:
    return f"Fact card:\n{fact_lines}\n\nSentences:\n" + "\n".join(f"{i + 1}. {s}" for i, s in enumerate(sentences))


async def judge_sentences(fact_lines: str, facts_text: str, sentences: list[str], models: list[str]) -> list[dict]:
    """One verdict per sentence: {label, words, votes, skipped}. Sentences fully backed by the facts are not sent.
    With several models, the label is the majority (ties count as not unsupported); quoted words come from the
    models that voted unsupported. An unsupported verdict whose quoted words do not survive verification becomes
    'unverified' (reported, not counted)."""
    verdicts = [{"label": "supported", "words": [], "votes": {}, "skipped": True} if fully_backed(s, facts_text)
                else None for s in sentences]
    todo = [i for i, v in enumerate(verdicts) if v is None]
    if not todo:
        return [apply_deterministic(v, s, facts_text) for v, s in zip(verdicts, sentences)]
    user = judge_user_message(fact_lines, [sentences[i] for i in todo])
    per_model = {}
    for model in models:
        raw = await chat_json(model, judge_system(), user, JUDGE_SCHEMA, temperature=0, seed=7)
        rows = raw.get("sentences", [])
        by_n = {r.get("n"): r for r in rows if isinstance(r, dict) and isinstance(r.get("n"), int)}
        if len(by_n) < len(rows):
            by_n = {k + 1: r for k, r in enumerate(rows)}       # no usable numbers: fall back to order
        per_model[model] = by_n
    for k, i in enumerate(todo, 1):
        raw = {m: {"label": (per_model[m].get(k) or {}).get("label", "missing"),
                   "unsupported_words": (per_model[m].get(k) or {}).get("unsupported_words", []) or []}
               for m in models}
        verdicts[i] = {**combine_votes(raw, sentences[i], facts_text), "raw": raw, "skipped": False}
    return [apply_deterministic(v, s, facts_text) for v, s in zip(verdicts, sentences)]


def combine_votes(raw: dict, sentence: str, facts_text: str) -> dict:
    """raw: model -> {label, unsupported_words} for one sentence. Majority vote (ties count as not unsupported);
    quoted words come from the models that voted unsupported and must survive verification, else 'unverified'."""
    votes = {m: r.get("label", "missing") for m, r in raw.items()}
    if sum(v == "unsupported" for v in votes.values()) * 2 > len(votes):
        words = [w for m, r in raw.items() if votes[m] == "unsupported" for w in r.get("unsupported_words", [])]
        words = list(dict.fromkeys(verified_words(words, sentence, facts_text)))
        return {"label": "unsupported" if words else "unverified", "words": words, "votes": votes}
    labels = [v for v in votes.values() if v in ("supported", "subjective")]
    return {"label": max(sorted(set(labels)), key=labels.count) if labels else "missing", "words": [], "votes": votes}


def judge_models() -> list[str]:
    return config.JUDGE_MODELS or [config.JUDGE_MODEL]


async def judge(fields: dict, card: FactCard) -> tuple[list[dict], dict]:
    """Layer 2 (local mode only). Returns (issues, scope info)."""
    if config.MODE == "demo" or not config.USE_LLM_JUDGE:
        return [], {"llm_judge": "not run (demo mode)" if config.MODE == "demo" else "disabled"}
    models = judge_models()
    name = " + ".join(models)
    sentences = judge_sentence_list(fields)
    if not sentences:
        return [], {"llm_judge": name}
    facts = usable_facts(card)
    fact_lines = "\n".join(f"- {k}: {v}" for k, v in facts.items())
    fact_lines += "\n" + "\n".join(f"- key_feature: {f}" for f in feature_texts(card))
    try:
        verdicts = await judge_sentences(fact_lines, _facts_text(card), [s for _, _, s in sentences], models)
    except ModelNotInstalled as e:
        return [], {"llm_judge": f"not run. {e}"}     # e.g. "Model llama3.1:8b is not installed. Run: ollama pull ..."
    except LLMError as e:
        return [], {"llm_judge": f"failed: {e}"}
    issues = []
    for (field, item, s), v in zip(sentences, verdicts):
        # words the deterministic layer found are already hard issues from check_fields: report only the rest here
        model_words = [w for w in v.get("words", []) if w not in v.get("rule_words", [])]
        if v["label"] == "unsupported" and model_words:
            v = {**v, "words": model_words}
            quoted = "; ".join(f'"{w}"' for w in v["words"])
            issues.append(_issue(field, item, "soft", "judge_unsupported",
                                 f"The grounding judge found no support for {quoted} in: \"{s[:120]}\". Please review.",
                                 {"sentence": s, "words": v["words"], "judge": name}))
    info = {"llm_judge": name, "judge_prompt": judge_prompt_version(),
            "judge_sentences": {"sent": sum(not v["skipped"] for v in verdicts),
                                "skipped_fully_backed": sum(v["skipped"] for v in verdicts),
                                "dropped_unverified": sum(v["label"] == "unverified" for v in verdicts)}}
    return issues, info


def _attributes(fields: dict) -> dict[str, set]:
    text = " ".join(t for _, _, t in _iter_texts(fields))
    attrs = {"color": _colors_of(text), "material": {_family(m) for m in _materials_of(text)},
             "capacity": set(), "weight": set()}
    for q in quantities(text):
        if q["kind"] == "volume" or q["kind"] == "oz":
            v = q["value"] * (VOLUME["oz"] if q["kind"] == "oz" else 1)
            attrs["capacity"].add(round(v / 5) * 5)          # 5 ml buckets absorb rounding between units
        elif q["kind"] == "weight":
            attrs["weight"].add(round(q["value"] / 5) * 5)
    return attrs


def consistency(listings: dict[str, dict]) -> list[dict]:
    """Attributes that two platforms describe differently. listings: platform -> fields.
    Each platform is also checked against the fact card separately (check_fields)."""
    per = {p: _attributes(f) for p, f in listings.items()}
    issues = []
    names = sorted(per)
    for attr in ("color", "material", "capacity", "weight"):
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                va, vb = per[a][attr], per[b][attr]
                if va and vb and not (va & vb):
                    issues.append({"field": attr, "item": None, "where": attr, "level": "hard",
                                   "rule": "cross_platform_inconsistent", "category": "consistency",
                                   "platforms": [a, b],
                                   "message": f"{a} and {b} describe the {attr} differently",
                                   "evidence": {a: sorted(map(str, va)), b: sorted(map(str, vb))}})
    return issues
