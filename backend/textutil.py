"""Small text tools shared by fact checks, retrieval and the two optimization features.

Pure Python + NumPy so the default Docker image stays small. Local mode can swap TF-IDF for real
embeddings (Ollama), see similarity.py.
"""
import math
import re
from collections import Counter
from typing import Iterable, Optional

import numpy as np

STOPWORDS = set("""a an and are as at be by for from in into is it its of on or that the this to with without you your our
we will can not all any has have more most no one only other so than up use used very per each also just about over
under after before while out off own same too s t do does did was were been being these those they them their there
here which who whom what when where why how if then else make makes made get gets got set""".split())
FUNCTION_WORDS = STOPWORDS | {"&", "+", "-"}

TOKEN_RE = re.compile(r"[a-z0-9]+(?:['’\-][a-z0-9]+)*")


def tokens(text: str, stop: bool = True) -> list[str]:
    words = TOKEN_RE.findall((text or "").lower())
    return [w for w in words if not (stop and w in STOPWORDS)]


def norm(text: str) -> str:
    return " ".join(tokens(text, stop=False))


def contains_phrase(haystack: str, phrase: str) -> bool:
    """Whole-word phrase match on normalized text (hyphens and spaces are equivalent)."""
    h = " " + norm(haystack).replace("-", " ") + " "
    p = " " + norm(phrase).replace("-", " ") + " "
    return p.strip() != "" and p in h


def listing_text(fields: dict) -> str:
    parts = []
    for v in (fields or {}).values():
        if isinstance(v, list):
            parts.extend(str(x) for x in v)
        elif v:
            parts.append(str(v))
    return "\n".join(parts)


# ---------- vectors ----------

class TfIdf:
    """Fit on a corpus; transform texts into L2-normalized vectors (unigrams + bigrams)."""

    def __init__(self, docs: Iterable[str], bigrams: bool = True):
        self.bigrams = bigrams
        docs = list(docs)
        df = Counter()
        for d in docs:
            df.update(set(self._grams(d)))
        self.vocab = {t: i for i, t in enumerate(sorted(df))}
        n = max(len(docs), 1)
        self.idf = np.array([math.log((1 + n) / (1 + df[t])) + 1 for t in sorted(df)], dtype=float)

    def _grams(self, text: str) -> list[str]:
        w = tokens(text)
        return w + ([f"{a} {b}" for a, b in zip(w, w[1:])] if self.bigrams else [])

    def transform(self, texts: Iterable[str]) -> np.ndarray:
        texts = list(texts)
        m = np.zeros((len(texts), len(self.vocab)), dtype=float)
        for r, t in enumerate(texts):
            for g, c in Counter(self._grams(t)).items():
                if g in self.vocab:
                    m[r, self.vocab[g]] = (1 + math.log(c)) * self.idf[self.vocab[g]]
        n = np.linalg.norm(m, axis=1, keepdims=True)
        n[n == 0] = 1
        return m / n


class SparseIndex:
    """TF-IDF cosine search over many documents without dense matrices (a dense matrix of 1,000 leaf categories x
    200,000 terms would need gigabytes). Same weights as TfIdf."""

    def __init__(self, docs: Iterable[str], bigrams: bool = True):
        docs = list(docs)
        self.tfidf = TfIdf(docs, bigrams)
        self.n = len(docs)
        self.postings: dict[int, list[tuple[int, float]]] = {}
        for i, d in enumerate(docs):
            for t, w in self._vector(d).items():
                self.postings.setdefault(t, []).append((i, w))

    def _vector(self, text: str) -> dict[int, float]:
        v = {}
        for g, c in Counter(self.tfidf._grams(text)).items():
            j = self.tfidf.vocab.get(g)
            if j is not None:
                v[j] = (1 + math.log(c)) * self.tfidf.idf[j]
        norm_ = math.sqrt(sum(x * x for x in v.values())) or 1.0
        return {j: x / norm_ for j, x in v.items()}

    def scores(self, text: str) -> np.ndarray:
        out = np.zeros(self.n)
        for j, w in self._vector(text).items():
            for i, dw in self.postings.get(j, ()):
                out[i] += w * dw
        return out


def cosine_matrix(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    an = np.linalg.norm(a, axis=1, keepdims=True)
    bn = np.linalg.norm(b, axis=1, keepdims=True)
    an[an == 0] = 1
    bn[bn == 0] = 1
    return (a / an) @ (b / bn).T


def kmeans(x: np.ndarray, k: int, seed: int = 0, iters: int = 50) -> np.ndarray:
    """Cosine k-means (spherical). Returns a cluster label per row."""
    n = len(x)
    if n == 0:
        return np.array([], dtype=int)
    k = max(1, min(k, n))
    xn = x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-12)
    rng = np.random.default_rng(seed)
    # k-means++ style seeding on cosine distance
    centers = [xn[rng.integers(n)]]
    for _ in range(1, k):
        d = 1 - np.max(xn @ np.array(centers).T, axis=1)
        d = np.clip(d, 0, None)
        p = d / d.sum() if d.sum() > 0 else None
        centers.append(xn[rng.choice(n, p=p)])
    c = np.array(centers)
    labels = np.zeros(n, dtype=int)
    for _ in range(iters):
        new = np.argmax(xn @ c.T, axis=1)
        if np.array_equal(new, labels) and _ > 0:
            break
        labels = new
        for j in range(k):
            members = xn[labels == j]
            if len(members):
                m = members.mean(axis=0)
                c[j] = m / max(np.linalg.norm(m), 1e-12)
    return labels


# ---------- lexicons ----------

# color name -> base color family
COLORS = {
    "black": "black", "jet black": "black", "onyx": "black", "charcoal": "gray", "graphite": "gray",
    "white": "white", "ivory": "white", "cream": "white", "off-white": "white", "pearl": "white",
    "gray": "gray", "grey": "gray", "silver": "gray", "slate": "gray", "stone": "gray",
    "red": "red", "crimson": "red", "burgundy": "red", "maroon": "red", "wine": "red", "scarlet": "red",
    "pink": "pink", "rose": "pink", "blush": "pink", "magenta": "pink", "fuchsia": "pink",
    "orange": "orange", "coral": "orange", "peach": "orange", "rust": "orange", "terracotta": "orange",
    "yellow": "yellow", "mustard": "yellow", "gold": "yellow", "golden": "yellow", "lemon": "yellow",
    "green": "green", "sage": "green", "sage green": "green", "olive": "green", "mint": "green",
    "emerald": "green", "forest green": "green", "lime": "green", "teal": "blue",
    "blue": "blue", "navy": "blue", "navy blue": "blue", "royal blue": "blue", "sky blue": "blue",
    "cobalt": "blue", "turquoise": "blue", "aqua": "blue", "denim": "blue",
    "purple": "purple", "violet": "purple", "lavender": "purple", "lilac": "purple", "plum": "purple",
    "brown": "brown", "tan": "brown", "beige": "brown", "khaki": "brown", "chocolate": "brown",
    "walnut": "brown", "espresso": "brown", "taupe": "brown", "camel": "brown", "bronze": "brown",
    "brass": "yellow", "copper": "orange", "clear": "clear", "transparent": "clear", "multicolor": "multi",
}

# material phrase -> canonical material (family)
MATERIALS = {
    "stainless steel": "stainless steel", "18/8 stainless steel": "stainless steel", "ss": "stainless steel",
    "steel": "steel", "carbon steel": "steel", "iron": "iron", "cast iron": "iron",
    "aluminum": "aluminum", "aluminium": "aluminum", "brass": "brass", "copper": "copper",
    "plastic": "plastic", "polypropylene": "plastic", "abs": "plastic", "polycarbonate": "plastic",
    "tritan": "plastic", "acrylic": "plastic", "pet": "plastic", "pvc": "plastic",
    "glass": "glass", "borosilicate glass": "glass", "ceramic": "ceramic", "porcelain": "ceramic",
    "stoneware": "ceramic", "wood": "wood", "wooden": "wood", "bamboo": "bamboo", "oak": "wood",
    "walnut wood": "wood", "pine": "wood", "mdf": "wood", "cotton": "cotton", "wool": "wool",
    "polyester": "polyester", "nylon": "nylon", "linen": "linen", "silk": "silk", "leather": "leather",
    "faux leather": "faux leather", "vegan leather": "faux leather", "silicone": "silicone",
    "rubber": "rubber", "paper": "paper", "cardboard": "paper", "marble": "stone", "granite": "stone",
    "concrete": "stone", "foam": "foam", "memory foam": "foam", "velvet": "velvet", "jute": "jute",
    "rattan": "rattan", "wicker": "rattan", "textile": "textile", "fabric": "textile",
}
MATERIAL_FAMILIES = {"stainless steel": "metal", "steel": "metal", "iron": "metal", "aluminum": "metal",
                     "brass": "metal", "copper": "metal", "cotton": "textile", "wool": "textile",
                     "polyester": "textile", "nylon": "textile", "linen": "textile", "silk": "textile",
                     "velvet": "textile", "textile": "textile", "jute": "textile"}

# specific claims that need evidence in the fact card (certifications, safety, guarantees, performance)
SPECIFIC_CLAIMS = [
    "bpa free", "bpa-free", "fda approved", "fda-approved", "food grade", "food-grade", "dishwasher safe",
    "dishwasher-safe", "microwave safe", "oven safe", "freezer safe", "waterproof", "water resistant",
    "water-resistant", "leak proof", "leak-proof", "leakproof", "spill proof", "spill-proof", "shatterproof",
    "non toxic", "non-toxic", "eco friendly", "eco-friendly", "recyclable", "biodegradable", "compostable",
    "organic", "hypoallergenic", "antibacterial", "anti-bacterial", "ul listed", "nsf certified", "energy star",
    "lifetime warranty", "warranty", "money back", "guarantee", "guaranteed", "patented", "award winning",
    "award-winning", "made in usa", "made in the usa", "handmade", "hand made", "vegan", "gluten free",
    "cruelty free", "lead free", "lead-free", "pfas free", "pfoa free", "rust proof", "rust-proof",
    "scratch resistant", "scratch-resistant", "certified", "clinically proven", "sustainable",
]
# subjective words: not errors, but shown as suggestions so the copy stays concrete
SUBJECTIVE = ["high quality", "high-quality", "premium", "durable", "perfect", "amazing", "best", "ultimate",
              "superior", "luxurious", "stylish", "elegant", "beautiful", "top quality", "excellent",
              "world class", "revolutionary"]

# attribute -> words customers use when they talk about it (for reviews and questions)
ASPECTS = {
    "capacity": ["capacity", "oz", "ounce", "holds", "size", "big", "large", "small", "volume", "liter", "ml"],
    "dimensions": ["size", "fit", "fits", "dimension", "tall", "height", "width", "wide", "inch", "inches", "small", "compact"],
    "weight": ["weight", "heavy", "light", "lightweight", "pound", "lb"],
    "material": ["material", "steel", "plastic", "glass", "metal", "quality", "sturdy", "cheap", "flimsy", "wood"],
    "color": ["color", "colour", "shade", "finish", "looks", "pretty", "fade"],
    "shape": ["shape", "handle", "grip", "design", "slim", "tapered"],
    "pattern": ["pattern", "finish", "matte", "glossy", "print"],
    "use_scenarios": ["car", "office", "gym", "travel", "camping", "commute", "desk", "kitchen", "outdoor", "home"],
    "target_audience": ["kids", "gift", "students", "adults", "men", "women", "family"],
    "brand": ["brand"],
    "origin": ["made", "imported", "usa", "china"],
}
POSITIVE = set("""love great good excellent perfect sturdy easy nice happy works recommend beautiful
best comfortable solid amazing fits keeps quality durable well""".split())
NEGATIVE = set("""bad broke broken leak leaks leaking cheap flimsy poor return returned disappointed
hard difficult rust rusted dent dented smell smells hate worst cracked crack scratch scratched loose""".split())


def find_terms(text: str, lexicon: Iterable[str]) -> list[str]:
    """Longest-first, non-overlapping whole-word matches of lexicon phrases in text."""
    t = " " + norm(text).replace("-", " ") + " "
    found = []
    for phrase in sorted(set(lexicon), key=len, reverse=True):
        p = " " + norm(phrase).replace("-", " ") + " "
        if p.strip() and p in t:
            found.append(phrase)
            t = t.replace(p, " | ")
    return found


def sentiment(text: str) -> float:
    w = tokens(text, stop=False)
    pos = sum(x in POSITIVE for x in w)
    neg = sum(x in NEGATIVE for x in w)
    return 0.0 if pos + neg == 0 else (pos - neg) / (pos + neg)


def first_value(values: Optional[list]) -> Optional[str]:
    return values[0] if values else None
