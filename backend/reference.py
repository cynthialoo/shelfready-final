"""Reference data: real listings, reviews and shopper questions used for RAG, the AI shopper and uniqueness.

Files (JSON Lines, produced by data/scripts/build_reference.py from Amazon Reviews 2023 and Amazon Q/A):
    <REFERENCE_DIR>/reference/products.jsonl   {asin, title, brand, features, description, leaf_category, price, rating, rating_number}
    <REFERENCE_DIR>/reference/reviews.jsonl    {asin, rating, text}
    <REFERENCE_DIR>/reference/questions.jsonl  {question, leaf_category, kind}   kind = recommendation | other
When no real reference data has been built yet, a small SYNTHETIC set for the demo product is used and every
result says so (source = "synthetic demo data"). Synthetic data must never be reported as an experiment result.
"""
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Optional

import numpy as np

from . import config
from .textutil import SparseIndex, TfIdf, cosine_matrix, norm, tokens


def _read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    # split on "\n" only: splitlines() also breaks on \u2028 and similar characters inside product titles
    return [json.loads(line) for line in path.read_text(encoding="utf-8").split("\n") if line.strip()]


def evaluation_asins() -> set:
    """ASINs of the evaluation products (abo30, abo100). Some ABO products are also in Amazon Reviews 2023; they
    must never be their own competitor, shopper candidate or bestseller example (found 2 of 100 on 11/21)."""
    root = Path(__file__).resolve().parent.parent / "data" / "eval"
    ids = set()
    for path in (root / "abo100" / "eval_set.json", root / "abo30" / "products.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        rows = data["items"] if isinstance(data, dict) else data
        ids |= {r.get("item_id") for r in rows if r.get("item_id")}
    return ids


@lru_cache(maxsize=4)
def _load(ref_dir: str) -> dict:
    d = Path(ref_dir)
    held_out = evaluation_asins()
    return {"products": [p for p in _read_jsonl(d / "products.jsonl") if p.get("asin") not in held_out],
            "reviews": [r for r in _read_jsonl(d / "reviews.jsonl") if r.get("asin") not in held_out],
            "questions": _read_jsonl(d / "questions.jsonl")}


def dataset() -> dict:
    real = Path(config.REFERENCE_DIR) / "reference"
    data = _load(str(real))
    if data["products"]:
        return {**data, "source": f"reference data ({real})", "synthetic": False}
    demo = _load(config.DEMO_REFERENCE_DIR)
    return {**demo, "source": "synthetic demo data (backend/demo_data/reference)", "synthetic": True}


def product_text(p: dict) -> str:
    return " ".join([p.get("title", ""), " ".join(p.get("features") or []), p.get("description", "")])


VARIANT_OVERLAP = 0.6
DENSE_LIMIT = 5000              # bigger pools use the sparse index (a dense matrix over 200k products needs TBs)


def _exclude(p: dict, exclude_asins: set, exclude_title: str) -> bool:
    if p.get("asin") in exclude_asins:
        return True
    if exclude_title:
        a, b = set(tokens(p.get("title", ""))), set(tokens(exclude_title))
        # near-duplicate or colour/trim variant of the test product ("... Decorative Trim, Nickel" vs
        # "... Standard Trim, Brass" share 0.69 of their words)
        if a and b and len(a & b) / len(a | b) > VARIANT_OVERLAP:
            return True
    return False


def find_similar(query: str, k: int, exclude_asins: Optional[set] = None, exclude_title: str = "",
                 leaf_category: Optional[str] = None, price: Optional[float] = None) -> list[dict]:
    """Nearest reference products by TF-IDF over title + features; same leaf category when known.
    Price filter (±50%) only when both prices are known."""
    data = dataset()
    pool = [p for p in data["products"] if not _exclude(p, exclude_asins or set(), exclude_title)]
    if leaf_category:
        same = [p for p in pool if p.get("leaf_category") == leaf_category]
        pool = same or pool
    if price:
        priced = [p for p in pool if _price(p) and 0.5 * price <= _price(p) <= 1.5 * price]
        pool = priced if len(priced) >= k else pool
    if not pool:
        return []
    texts = [product_text(p) for p in pool]
    if len(pool) > DENSE_LIMIT:
        sims = np.asarray(SparseIndex(texts).scores(query), dtype=float)
    else:
        vec = TfIdf(texts + [query])
        sims = cosine_matrix(vec.transform([query]), vec.transform(texts))[0]
    order = np.argsort(-sims)[:k]
    return [{**pool[i], "similarity": round(float(sims[i]), 3)} for i in order]


def _price(p: dict) -> Optional[float]:
    try:
        return float(str(p.get("price", "")).replace("$", "").replace(",", "").split()[0])
    except (ValueError, IndexError):
        return None


@lru_cache(maxsize=4)
def _leaf_index(source: str, n_products: int):
    groups: dict[str, list[str]] = {}
    for p in dataset()["products"]:
        if p.get("leaf_category"):
            groups.setdefault(p["leaf_category"], []).append(p.get("title", ""))
    # leaves with very few products are usually catalog or brand pages ("DYRP Catalog", "Kerr & Co."), not
    # product types; skip them whenever real leaves exist. The leaf name counts more than any one title.
    names = [n for n in groups if len(groups[n]) >= MIN_LEAF_PRODUCTS] or list(groups)
    docs = [" ".join([n, _singular(n)] * 3 + groups[n][:50]) for n in names]
    return names, (SparseIndex(docs) if names else None)


def best_leaf_category(query: str) -> Optional[str]:
    data = dataset()
    names, index = _leaf_index(data["source"], len(data["products"]))
    if not names:
        return None
    sims = index.scores(query)
    return names[int(np.argmax(sims))] if sims.max() > 0 else None


def reviews_for(asins: list[str]) -> list[dict]:
    wanted = set(asins)
    return [r for r in dataset()["reviews"] if r.get("asin") in wanted]


def questions_for(leaf_category: Optional[str], kind: str = "recommendation") -> list[dict]:
    qs = [q for q in dataset()["questions"] if q.get("kind", "recommendation") == kind]
    if leaf_category:
        same = [q for q in qs if q.get("leaf_category") == leaf_category]
        qs = same or qs
    return qs


LEAF_MIN_SIMILARITY = 0.05      # below this, no bestseller leaf category matches the product
EXAMPLE_MIN_SIMILARITY = 0.10   # below this, a bestseller is not close enough to be a style reference
LEAF_EXAMPLE_MIN_SIMILARITY = 0.02   # inside a matched leaf the leaf already guarantees the product type; long
                                     # feature lists keep TF-IDF scores low (a sectional sofa scores 0.04)
MIN_LEAF_PRODUCTS = 20          # smaller reference leaves are not used for leaf matching
GENERIC_TERMS = set("""help helps helping place great easy perfect best quality new design use using used make
makes keep keeps provide provides need needs want get your our also just well like way time day item items product
products perfect ideal home house free easily easier quickly simply simple every once however please note
include includes included including contains comes come around instead some many much really even still while
better good nice lovely enjoy experience allowing ensure designed specially specifically""".split())
EDGE_WORDS = {"but", "if", "between", "through", "during", "because", "though", "although", "until", "since",
              "easily", "quickly", "simply", "please", "note", "however", "once", "every", "even", "still", "really"}
NO_REFERENCE_NOTE = "No similar bestsellers found for this category"


def _bestseller_groups() -> dict[str, dict]:
    """leaf category -> {examples, common_terms, origin} from data/processed/bestsellers_*.json."""
    groups: dict[str, dict] = {}
    held_out = evaluation_asins()
    for path in sorted(Path(config.REFERENCE_DIR).glob("bestsellers_*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for leaf, info in data.items():
            groups[leaf] = {"examples": [{**e, "leaf_category": leaf, "origin": path.name}
                                         for e in info.get("examples", []) if e.get("asin") not in held_out],
                            "common_terms": info.get("common_terms", []), "origin": path.name}
    return groups


def _singular(name: str) -> str:
    """"Recliners" -> "Recliner", "Sofas & Couches" -> "Sofa & Couch": the product says bed, the leaf says Beds."""
    return " ".join(re.sub(r"(?<=[a-z])(es|s)$", "", w) if re.search(r"(ches|shes|xes)$", w)
                    else re.sub(r"(?<=[a-z])s$", "", w) for w in name.split())


def _match_leaf(query: str, groups: dict[str, dict]) -> tuple[Optional[str], float]:
    """The bestseller leaf category whose name (weighted) and example titles best match the product."""
    names = list(groups)
    if not names or not query.strip():
        return None, 0.0
    # brand names out of both sides: Amazon's own brands (Rivet, Stone & Beam) sell sofas and beds alike
    docs = [" ".join([n, _singular(n)] * 3 + [strip_identity(e.get("title", ""), e.get("brand"))
                                               for e in groups[n]["examples"][:20]]) for n in names]
    vec = TfIdf(docs + [query])
    sims = cosine_matrix(vec.transform([query]), vec.transform(docs))[0]
    best = int(np.argmax(sims))
    return (names[best], float(sims[best])) if sims[best] >= LEAF_MIN_SIMILARITY else (None, float(sims[best]))


def useful_terms(common_terms: list[dict], examples: list[dict]) -> list[str]:
    """Bestseller terms worth acting on: no part numbers or sizes (any digit), no brand names, no generic or
    opinion words, and, when the data records it, used by at least 3 different brands."""
    from .textutil import STOPWORDS, SUBJECTIVE
    brands = {norm(e.get("brand") or "") for e in examples if e.get("brand")}
    brand_words = {w for b in brands for w in b.split()}
    opinion = {w for p in SUBJECTIVE for w in tokens(p)}
    out = []
    for t in common_terms:
        term = t.get("term", "")
        words = term.split()
        if not words or any(ch.isdigit() for ch in term):
            continue
        if t.get("n_brands") is not None and t["n_brands"] < 3:
            continue
        if any(w in brand_words for w in words) or all(w in GENERIC_TERMS | opinion or len(w) < 4 for w in words):
            continue
        weak = STOPWORDS | EDGE_WORDS                      # "turn when", "inches but", "easily swap"; "bpa free" stays
        if len(words) > 1 and (words[0] in weak or words[-1] in weak):
            continue
        out.append(term)
    return out


def bestseller_reference(query: str, facts_text: str, k: int = 3, exclude_title: str = "",
                         n_terms: int = 5) -> dict:
    """Style references for generation: the matching bestseller leaf category, its closest bestsellers, and its
    common terms split into those the confirmed facts already cover (state them clearly) and those to ask the
    seller about (never written into the copy). Falls back to many-rated reference products when no bestseller
    file exists. Empty examples plus a note when nothing is similar enough."""
    groups = _bestseller_groups()
    leaf, leaf_sim = _match_leaf(query, groups)
    if groups and leaf is None:
        return {"examples": [], "leaf_category": None, "terms_on_card": [], "ask_seller": [],
                "note": NO_REFERENCE_NOTE}
    if leaf:
        pool, common = groups[leaf]["examples"], groups[leaf]["common_terms"]
    else:
        pool = sorted(dataset()["products"], key=lambda p: -(p.get("rating_number") or 0))[:200]
        common = []
    pool = [e for e in pool if not _exclude(e, set(), exclude_title)]
    examples = []
    if pool:
        vec = TfIdf([product_text(e) for e in pool] + [query])
        sims = cosine_matrix(vec.transform([query]), vec.transform([product_text(e) for e in pool]))[0]
        floor = LEAF_EXAMPLE_MIN_SIMILARITY if leaf else EXAMPLE_MIN_SIMILARITY
        order = [i for i in np.argsort(-sims) if sims[i] >= floor][:k]
        examples = [{"title": pool[i].get("title"), "features": (pool[i].get("features") or [])[:5],
                     "leaf_category": pool[i].get("leaf_category", leaf), "similarity": round(float(sims[i]), 3),
                     "origin": pool[i].get("origin", dataset()["source"])} for i in order]
    terms = useful_terms(common, pool) if leaf else []        # leaf-level terms: the leaf matched
    from .textutil import contains_phrase
    on_card = [t for t in terms if contains_phrase(facts_text, t)][:n_terms]
    ask = [t for t in terms if not contains_phrase(facts_text, t)][:n_terms]
    return {"examples": examples, "leaf_category": leaf, "leaf_similarity": round(leaf_sim, 3),
            "terms_on_card": on_card, "ask_seller": ask, "note": "" if examples else NO_REFERENCE_NOTE}


def bestseller_leaf(query: str) -> Optional[str]:
    """The bestseller leaf category that matches the product, if any (same rule as bestseller_reference)."""
    return _match_leaf(query, _bestseller_groups())[0]


def bestseller_examples(query: str, k: int = 3, exclude_title: str = "") -> list[dict]:
    """Few-shot examples only (kept for scripts that just need the listings)."""
    return bestseller_reference(query, "", k, exclude_title)["examples"]


def strip_identity(text: str, brand: Optional[str]) -> str:
    """Remove brand names (and ASIN-like ids) so a model cannot pick a product from memory."""
    out = text
    if brand:
        for w in [brand] + brand.split():
            if len(w) > 2:
                out = _ireplace(out, w, "")
    return " ".join(t for t in out.split() if not (len(t) == 10 and t.upper().startswith("B0")))


def _ireplace(text: str, old: str, new: str) -> str:
    import re
    return re.sub(re.escape(old), new, text, flags=re.I)


def normalize(text: str) -> str:
    return norm(text)
