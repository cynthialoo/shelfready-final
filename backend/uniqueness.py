"""5.2 Anti-homogenization: how similar is our listing to ~20 competitors, and what can make it distinct?

1. Competitors: ~20 products from the same leaf category in the reference data, nearest by title/features,
   price within ±50% when both prices are known. The product itself and near-duplicate variants are excluded.
2. Similarity: MEAN cosine similarity of our listing to the competitors is the main metric; the maximum is
   reported too (it catches near copies). Embeddings: Ollama (local mode) or TF-IDF (demo, labelled).
3. "Everyone says it": competitor bullet sentences are clustered; a cluster used by >= 50% of competitors is a
   common claim. Our bullets that fall into such a cluster are flagged as generic.
4. Differentiators: for each confirmed fact, uniqueness (how few competitors state the same value) x customer
   interest (how often reviews of these products talk about that aspect; sentiment is shown alongside).
   Wording: "less often mentioned by similar listings", never "only you have it": a competitor that does not
   mention something may still have it.
5. Rewrite: generic bullets are replaced with the top differentiators stated from the fact card; basic facts
   (size, material, ...) that the listing already stated are kept. Then the normal checks run again.
"""
import re
from typing import Optional

import numpy as np

from . import config, reference
from .facts import FACT_LABELS, FactCard, feature_texts, usable_facts
from .llm import LLMError, ModelNotInstalled, embed
from .platforms import PlatformProfile
from .textutil import ASPECTS, TfIdf, contains_phrase, cosine_matrix, kmeans, listing_text, sentiment, tokens

SKIP = {"brand", "model", "category", "product_name"}


def find_competitors(card: FactCard, k: Optional[int] = None) -> dict:
    f = usable_facts(card)
    query = " ".join([f.get("product_name", ""), f.get("category", ""), *feature_texts(card)])
    # brand names out: "Stone & Beam" in a title matched a catalog page instead of the product type
    clean = reference.strip_identity(re.sub(r"amazon\s+brand", " ", query, flags=re.I), f.get("brand"))
    leaf = reference.bestseller_leaf(clean) or reference.best_leaf_category(clean)
    comps = reference.find_similar(query, k or config.UNIQUENESS_COMPETITORS, exclude_title=f.get("product_name", ""),
                                   leaf_category=leaf)
    return {"leaf_category": leaf, "competitors": comps, "data_source": reference.dataset()["source"],
            "synthetic": reference.dataset()["synthetic"]}


async def vectors(texts: list[str], fit_on: Optional[list[str]] = None) -> tuple[np.ndarray, str]:
    if config.MODE != "demo":
        try:
            return np.array(await embed(texts)), f"embeddings ({config.EMBED_MODEL})"
        except ModelNotInstalled as e:
            vec = TfIdf((fit_on or []) + texts)
            return vec.transform(texts), f"TF-IDF fallback; not semantic embeddings. {e}"
        except LLMError:
            pass
    vec = TfIdf((fit_on or []) + texts)
    return vec.transform(texts), "TF-IDF (demo / fallback; not semantic embeddings)"


async def similarity(our_text: str, competitors: list[dict]) -> dict:
    comp_texts = [reference.product_text(c) for c in competitors]
    m, backend = await vectors([our_text] + comp_texts)
    sims = cosine_matrix(m[:1], m[1:])[0] if len(comp_texts) else np.array([])
    return {"mean": round(float(sims.mean()), 4) if len(sims) else None,
            "max": round(float(sims.max()), 4) if len(sims) else None,
            "per_competitor": [{"asin": c.get("asin"), "title": c.get("title"), "similarity": round(float(s), 4)}
                               for c, s in zip(competitors, sims)], "backend": backend}


async def common_claims(competitors: list[dict], our_items: list[str], seed: int = 0) -> dict:
    sentences, owners = [], []
    for i, c in enumerate(competitors):
        for s in c.get("features") or []:
            if len(tokens(s)) >= 2:
                sentences.append(s)
                owners.append(i)
    if not sentences:
        return {"clusters": [], "generic_items": []}
    m, backend = await vectors(sentences + our_items)
    comp_m, our_m = m[: len(sentences)], m[len(sentences):]
    k = max(2, min(12, len(set(owners)) // 2 + 2, len(sentences)))
    labels = kmeans(comp_m, k, seed=seed)
    n = max(1, len(competitors))
    clusters = []
    for j in sorted(set(labels.tolist())):
        idx = np.where(labels == j)[0]
        share = len({owners[i] for i in idx}) / n
        centroid = comp_m[idx].mean(axis=0)
        rep = idx[int(np.argmax(comp_m[idx] @ centroid))]
        clusters.append({"id": int(j), "share": round(share, 3), "common": share >= 0.5, "size": int(len(idx)),
                         "example": sentences[rep], "centroid": centroid})
    threshold = 0.5 if backend.startswith("TF-IDF") else 0.75
    generic = []
    for i, item in enumerate(our_items):
        best, best_sim = None, -1.0
        for c in clusters:
            s = float(cosine_matrix(our_m[i:i + 1], c["centroid"][None, :])[0, 0])
            if s > best_sim:
                best, best_sim = c, s
        if best and best["common"] and best_sim >= threshold:
            generic.append({"item": i, "text": item, "cluster_example": best["example"],
                            "share": best["share"], "similarity": round(best_sim, 3)})
    for c in clusters:
        c.pop("centroid")
    return {"clusters": sorted(clusters, key=lambda c: -c["share"]), "generic_items": generic, "backend": backend}


def attribute_scores(card: FactCard, competitors: list[dict]) -> dict:
    facts = {k: v for k, v in usable_facts(card).items() if k not in SKIP}
    comp_texts = [reference.product_text(c) for c in competitors]
    reviews = reference.reviews_for([c.get("asin") for c in competitors])
    n = max(1, len(comp_texts))
    rows = []
    items = [(k, FACT_LABELS.get(k, k), v) for k, v in facts.items()] + \
            [("key_feature", "Key feature", f) for f in feature_texts(card)]
    for key, label, value in items:
        if key == "key_feature":
            vt = [w for w in tokens(value) if len(w) > 3]
            same = sum(1 for t in comp_texts if vt and sum(contains_phrase(t, w) for w in vt) / len(vt) >= 0.6)
            aspect_words = [w for words in ASPECTS.values() for w in words if contains_phrase(value, w)] or vt
        else:
            same = sum(1 for t in comp_texts if contains_phrase(t, value))
            aspect_words = ASPECTS.get(key, [])
        uniqueness = 1 - same / n
        mentions = [r for r in reviews if any(contains_phrase(r.get("text", ""), w) for w in aspect_words)]
        interest = len(mentions) / len(reviews) if reviews else None
        senti = float(np.mean([sentiment(r["text"]) for r in mentions])) if mentions else None
        rows.append({"fact": key, "label": label, "value": value, "uniqueness": round(uniqueness, 3),
                     "competitors_stating_it": same, "review_interest": None if interest is None else round(interest, 3),
                     "review_sentiment": None if senti is None else round(senti, 3)})
    max_interest = max([r["review_interest"] or 0 for r in rows] + [1e-9])
    for r in rows:
        care = (r["review_interest"] / max_interest) if r["review_interest"] is not None and reviews else 1.0
        r["score"] = round(r["uniqueness"] * care, 3)
        r["wording"] = ("less often mentioned by similar listings" if r["uniqueness"] >= 0.5
                        else "common among similar listings")
    rows.sort(key=lambda r: -r["score"])
    return {"attributes": rows, "reviews_used": len(reviews),
            "note": None if reviews else "No reviews found for these competitors; customer interest not measured."}


async def analyze(fields: dict, card: FactCard, profile: PlatformProfile, frozen: Optional[dict] = None) -> dict:
    comp = frozen or find_competitors(card)
    comps = comp["competitors"]
    our_text = listing_text(fields)
    list_field = next((f.key for f in profile.fields if f.is_list), None)
    our_items = list(fields.get(list_field) or []) if list_field else []
    sim = await similarity(our_text, comps)
    claims = await common_claims(comps, our_items)
    attrs = attribute_scores(card, comps)
    diffs = [a for a in attrs["attributes"] if a["uniqueness"] >= 0.5 and a["score"] > 0][:3]
    return {"leaf_category": comp["leaf_category"], "competitors": len(comps), "data_source": comp["data_source"],
            "synthetic": comp["synthetic"], "similarity": sim, "common_claims": claims, "attributes": attrs,
            "differentiators": diffs, "list_field": list_field,
            "frozen": {k: comp[k] for k in ("leaf_category", "competitors", "data_source", "synthetic")}}


def _statement(d: dict) -> str:
    return d["value"] if d["fact"] == "key_feature" else f"{d['label']}: {d['value']}"


async def rewrite(card: FactCard, profile: PlatformProfile, fields: dict, analysis: dict) -> dict:
    """Replace generic bullets with differentiators stated from the fact card; keep basic facts."""
    diffs = analysis["differentiators"]
    generic = analysis["common_claims"]["generic_items"]
    list_field = analysis["list_field"]
    if not diffs or not list_field:
        return dict(fields)
    if config.MODE != "demo":
        from .generate import regenerate_fields
        reasons = [f"Item {g['item'] + 1} (\"{g['text']}\") says what most similar listings say "
                   f"(e.g. \"{g['cluster_example']}\"). Replace it with a concrete fact." for g in generic]
        reasons.append("Make these confirmed facts prominent (they are less often mentioned by similar listings): "
                       + "; ".join(_statement(d) for d in diffs))
        reasons.append("Keep every size, capacity, material and other basic fact already stated.")
        return await regenerate_fields(card, profile, fields, {list_field: reasons}, attempt=60)
    out = dict(fields)
    items = list(out.get(list_field) or [])
    present = " ".join(items)
    new = [_statement(d) for d in diffs if not contains_phrase(present, d["value"])]
    for g in generic:
        if not new:
            break
        items[g["item"]] = new.pop(0)
    out[list_field] = items
    return out


def retained(before: dict, after: dict, card: FactCard) -> dict:
    """Basic facts stated before the rewrite must still be stated after it."""
    facts = usable_facts(card)
    b, a = listing_text(before), listing_text(after)
    kept = [k for k, v in facts.items() if contains_phrase(b, v)]
    lost = [k for k in kept if not contains_phrase(a, facts[k])]
    return {"stated_before": kept, "lost": lost, "retention": round(1 - len(lost) / len(kept), 3) if kept else 1.0}


# ---------- 11/21 improvement round (eval/exp_uniqueness_v2.py) ----------
# The whole-listing embedding similarity hardly moves within one leaf: every sofa listing is about a sofa. These
# measures look at what differs once the shared topic is taken out. The original measure is still reported.
VISIBLE_CHARS = 700


def _ngrams(text: str, n: int = 3) -> set:
    w = tokens(text)
    return {tuple(w[i:i + n]) for i in range(len(w) - n + 1)}


def stock_phrases(competitors: list[dict], k: int = 10, n: int = 3) -> list[str]:
    """Word sequences that many competitor listings share (the stock phrasing of this leaf)."""
    from collections import Counter
    counts = Counter()
    for c in competitors:
        counts.update(_ngrams(reference.product_text(c), n))
    common = [(g, m) for g, m in counts.most_common(200) if m >= max(3, len(competitors) // 4)
              and not all(len(x) <= 3 for x in g)]
    return [" ".join(g) for g, _ in common[:k]]


async def distinctiveness(fields: dict, card: FactCard, competitors: list[dict], list_items: list[str]) -> dict:
    ours = listing_text(fields)
    comp_texts = [reference.product_text(c) for c in competitors]
    m, backend = await vectors([ours] + comp_texts)
    m = np.asarray(m, dtype=float)
    raw = cosine_matrix(m[:1], m[1:])[0]
    centroid = m[1:].mean(axis=0, keepdims=True)
    centered = cosine_matrix(m[:1] - centroid, m[1:] - centroid)[0]
    mine = _ngrams(ours)
    jacc = [len(mine & _ngrams(t)) / max(1, len(mine | _ngrams(t))) for t in comp_texts]
    share_ours = len(mine & set().union(*[_ngrams(t) for t in comp_texts])) / max(1, len(mine)) if comp_texts else 0
    claims = await common_claims(competitors, list_items)
    attrs = attribute_scores(card, competitors)["attributes"]
    rare = [a for a in attrs if a["uniqueness"] >= 0.7]
    head = " ".join(ours.split())[:VISIBLE_CHARS]
    rare_seen = [a["value"] for a in rare if contains_phrase(head, a["value"])]
    return {"mean_sim": round(float(raw.mean()), 4), "centered_sim": round(float(centered.mean()), 4),
            "jaccard3_mean": round(float(np.mean(jacc)), 4), "jaccard3_max": round(float(np.max(jacc)), 4),
            "shared_3gram_share": round(share_ours, 4),
            "generic_share": round(len(claims["generic_items"]) / max(1, len(list_items)), 3),
            "rare_facts": len(rare), "rare_visible_share": round(len(rare_seen) / len(rare), 3) if rare else None,
            "backend": backend}


CONTRAST_NOTE = (
    "Make this listing stand apart from similar listings while staying exactly true. Similar listings in this category "
    "all say things like:\n{common}\nand reuse phrases such as: {phrases}.\nDo not open with or repeat those stock "
    "claims and phrases. Instead lead the title's second half and the first two bullets with these confirmed facts that "
    "similar listings rarely state: {rare}. Each bullet states one concrete fact from the card in plain words (what it "
    "is, its size/material/color/feature, what that means for the buyer). Keep every size, weight, material and color "
    "the current text states. Do not add any fact, number, feature, accessory or claim that is not on the fact card.")


async def rewrite_contrastive(card: FactCard, profile: PlatformProfile, fields: dict, competitors: list[dict]) -> dict:
    """Contrastive rewrite (aspect-level, in the spirit of STRUM / Q-STRUM contrastive summaries): tell the writer
    what everyone else says and which confirmed facts few of them state."""
    if config.MODE == "demo":
        return dict(fields)
    from .generate import regenerate_fields
    list_field = next((f.key for f in profile.fields if f.is_list), None)
    items = list(fields.get(list_field) or []) if list_field else []
    claims = await common_claims(competitors, items)
    common = [c["example"] for c in claims["clusters"] if c["common"]][:4] or \
             [c["example"] for c in claims["clusters"]][:3]
    rare = [_statement(a) for a in attribute_scores(card, competitors)["attributes"] if a["uniqueness"] >= 0.5][:5]
    if not rare:
        return dict(fields)
    note = CONTRAST_NOTE.format(common="\n".join(f"  - {c[:160]}" for c in common),
                                phrases=", ".join(f'"{p}"' for p in stock_phrases(competitors, 8)),
                                rare="; ".join(rare))
    targets = [f.key for f in profile.fields if f.key != "title" and (f.is_list or (f.max_chars or 9999) > 300)]
    problems = {k: ["Too similar to other listings in this category (see below)."] for k in targets[:2]}
    problems["title"] = ["Second half of the title should name a fact similar listings rarely state (see below)."]
    return await regenerate_fields(card, profile, fields, problems, attempt=80, extra_instructions=note)
