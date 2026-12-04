"""Claim lexicon (rule v4, 2026-11-18): phrases that need evidence beyond the fact card.

A hit is only a candidate. It becomes a finding when the card does not back it:
- the phrase (or a fact that backs it, e.g. compostable -> sustainable) is on the card,
- or the sentence negates it ("not dishwasher safe", "hardware not included"),
- or, for "-resistant / -proof", the card's material typically has that property (polyester -> stain-resistant),
- or, for "includes X" / "compatible with X", the object X is on the card.

Used by both layers: check_fields (hard issue, so generation repairs it) and the fact reviewer (an unsupported
verdict even when the model said supported). One list, so the reviewer, the generator and the labels agree.
"""
import re

from .textutil import contains_phrase, norm, tokens

NEGATION = re.compile(r"\b(?:not|no|never|without|non)\b[\w\s-]{0,20}$", re.I)

# fixed phrases: on the card, or backed by a listed fact, or else unsupported
FIXED = {
    "eco": ["recycled", "recyclable", "eco friendly", "eco-friendly", "eco-conscious", "sustainable",
            "biodegradable", "compostable", "organic", "environmentally friendly", "planet friendly"],
    "certification": ["certified", "fda approved", "fda-approved", "fda", "ul listed", "ul-listed", "nsf",
                      "energy star", "ansi", "bpi", "clinically proven", "lab tested", "dermatologist tested",
                      "patented", "award winning", "award-winning"],
    "policy": ["warranty", "guarantee", "guaranteed", "money back", "money-back", "free returns", "refund",
               "returns for"],
    "health_safety": ["non toxic", "non-toxic", "nontoxic", "toxin free", "toxin-free", "toxins", "harmful chemicals",
                      "bpa free", "bpa-free", "lead free", "lead-free", "pfas free", "pfoa free", "phthalate free",
                      "child safe", "child-safe", "kid safe", "kid-safe", "baby safe", "food grade", "food-grade",
                      "food safe", "food-safe", "hypoallergenic", "antibacterial", "anti-bacterial", "antimicrobial",
                      "shatterproof", "shatter proof", "shatter-proof"],
    "care": ["dishwasher safe", "dishwasher-safe", "microwave safe", "microwave-safe", "oven safe", "oven-safe",
             "freezer safe", "freezer-safe", "machine washable", "machine-washable", "machine wash",
             "machine-wash"],
    "origin_process": ["made in usa", "made in the usa", "made to order", "made-to-order", "custom made",
                       "handmade", "hand made", "vegan", "cruelty free", "cruelty-free", "gluten free"],
}
SAFE_FOR = re.compile(r"\bsafe\s+(?:for|around|with)\s+(?:kids|children|babies|toddlers|infants|pets|little ones)\b",
                      re.I)
SUPERLATIVE = re.compile(r"\b(?:you(?:'ll| will)?\s+ever\s+(?:own|need|buy|use|have|find)|of\s+all\s+time|"
                         r"best[- ]in[- ]class|number\s+one|#1|world'?s\s+(?:best|first|finest))\b", re.I)
RESIST = re.compile(r"\b((?:[a-z]+(?:\s+and\s+|/))?([a-z]+)[- ]?(resistant|proof|repellent))\b", re.I)
INCLUDED = re.compile(r"\b((?:[\w-]+\s+){0,3}[\w-]+)\s+(?:is\s+|are\s+)?included\b|"
                      r"\b(?:includes|comes\s+with|supplied\s+with|complete\s+with)\s+([^.;,]+)", re.I)
WITH_PARTS = re.compile(r"\b(?:with|including|plus)\s+(?:the\s+|all\s+(?:the\s+)?)?(?:standard\s+|mounting\s+|necessary\s+|"
                        r"installation\s+|matching\s+)*(hardware|screws|brackets|batteries|battery|bulbs?|remote|"
                        r"anchors|hooks|wall\s+anchors)\b", re.I)
COMPATIBLE = re.compile(r"\b(?:compatible\s+with|works\s+with)\s+([^.;,]+)", re.I)

# a fact that backs a general claim (team rule: positive wording consistent with the card)
BACKED_BY = {
    "sustainable": ["compostable", "recyclable", "recycled", "biodegradable", "renewable", "bamboo"],
    "eco friendly": ["compostable", "recyclable", "recycled", "biodegradable"],
    "eco-friendly": ["compostable", "recyclable", "recycled", "biodegradable"],
    "eco-conscious": ["compostable", "recyclable", "recycled", "biodegradable"],
    "recyclable": ["recycled"],
    "hypoallergenic": ["nickel-free", "nickel free"],
    "machine washable": ["machine wash"],
    "machine-washable": ["machine wash"],
    "dishwasher-safe": ["dishwasher safe"],
    "dishwasher safe": ["dishwasher-safe"],
}
# properties a material typically has (rule v4: typical positive descriptions may stay)
TYPICAL = {
    "stain": ["polyester", "performance fabric", "microfiber", "olefin", "laminate", "leather", "vinyl", "acrylic",
              "quartz", "glass", "stainless steel", "melamine", "polypropylene"],
    "scratch": ["tempered glass", "laminate", "stainless steel", "quartz", "porcelain", "ceramic", "hard-anodized",
                "melamine"],
    "rust": ["stainless steel", "aluminum", "aluminium", "brass", "copper", "plastic", "resin", "zinc alloy"],
    "water": ["vinyl", "silicone", "rubber", "plastic", "stainless steel", "polypropylene", "resin", "pvc"],
    "heat": ["silicone", "cast iron", "stainless steel", "ceramic", "borosilicate", "porcelain"],
    "wrinkle": ["polyester", "microfiber"],
    "slip": ["rubber", "vinyl-backed", "vinyl backed", "latex", "silicone", "non-slip"],
    "fade": [],
    "weather": ["teak", "aluminum", "resin wicker", "polypropylene", "powder-coated"],
    "shatter": ["acrylic", "polycarbonate", "plastic", "melamine"],
}


def _negated(text: str, start: int, end: int) -> bool:
    return bool(NEGATION.search(text[max(0, start - 25):start])) or \
        bool(re.match(r"\s+(?:not|sold\s+separately)\b", text[end:end + 20], re.I))


def _on_card(object_text: str, facts_text: str) -> bool:
    words = [t for t in tokens(object_text) if t not in {"a", "an", "the", "one", "two", "all", "most", "your", "its",
                                                         "standard", "and", "or", "of", "for", "with", "set"}]
    fact_words = set(tokens(facts_text))
    return bool(words) and all(w in fact_words or w.rstrip("s") in fact_words or w + "s" in fact_words
                               for w in words)


def claim_findings(text: str, facts_text: str) -> list[dict]:
    """[{span, category}] for claims in text that the card does not back."""
    out, seen = [], []

    def add(span, cat, start):
        if any(start >= a and start < b for a, b in seen):
            return
        seen.append((start, start + len(span)))
        out.append({"span": span, "category": cat})

    for cat, phrases in FIXED.items():
        for p in sorted(phrases, key=len, reverse=True):
            for m in re.finditer(rf"(?<![\w-]){re.escape(p)}(?![\w-])", text, re.I):
                if _negated(text, m.start(), m.end()):
                    continue
                if contains_phrase(facts_text, p) or \
                        any(contains_phrase(facts_text, b) for b in BACKED_BY.get(norm(p), BACKED_BY.get(p, []))):
                    continue
                add(m.group(0), cat, m.start())
    for m in SAFE_FOR.finditer(text):
        if not contains_phrase(facts_text, m.group(0)):
            add(m.group(0), "health_safety", m.start())
    for m in SUPERLATIVE.finditer(text):
        add(m.group(0), "superlative", m.start())
    for m in RESIST.finditer(text):
        stems = [s for s in re.split(r"\s+and\s+|/", m.group(1).lower()) if s]
        stems = [re.sub(r"[- ]?(resistant|proof|repellent)$", "", s) or m.group(2).lower() for s in stems]
        if _negated(text, m.start(), m.end()) or contains_phrase(facts_text, m.group(0)):
            continue
        ok = all(any(contains_phrase(facts_text, f"{s} {k}") or contains_phrase(facts_text, f"{s}-{k}")
                     for k in ("resistant", "proof", "repellent")) or
                 any(contains_phrase(facts_text, mat) for mat in TYPICAL.get(s, []))
                 for s in stems)
        if not ok:
            add(m.group(0), "performance", m.start())
    for m in INCLUDED.finditer(text):
        obj = m.group(1) or m.group(2)
        if _negated(text, m.start(), m.end()) or re.search(r"\bnot\b", m.group(0), re.I):
            continue
        if m.group(1):                         # "X included": the last noun phrase before "included"
            obj = re.split(r"\b(?:with|and|the|a|an|is|are|thanks\s+to)\b", obj, flags=re.I)[-1]
            if not obj.strip():                # "the included hardware": the noun comes after
                nxt = re.match(r"\s+((?:[\w-]+\s+){0,2}[\w-]+)", text[m.end():])
                obj = nxt.group(1) if nxt else ""
        if not _on_card(obj, facts_text) and not contains_phrase(facts_text, m.group(0)):
            add(m.group(0).strip(), "included", m.start())
    for m in WITH_PARTS.finditer(text):               # "ready to hang with standard hardware"
        if _negated(text, m.start(), m.end()) or _on_card(m.group(1), facts_text):
            continue
        add(m.group(0).strip(), "included", m.start())
    for m in COMPATIBLE.finditer(text):
        obj = m.group(1)
        if _on_card(obj, facts_text):
            continue
        if re.search(r"\d", obj):              # "standard 7-gallon trash bags": a size on the card may back it;
            continue                           # the reviewer decides
        add(m.group(0).strip(), "compatibility", m.start())
    return out
