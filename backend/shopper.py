"""5.1 AI shopper simulation: would an AI shopping assistant put our product in its top 3?

Setup (frozen per run so before/after are comparable):
  - 10 candidates = our listing + 9 similar products from the reference data (same leaf category);
    brand names and ids are removed so a model cannot choose from memory
  - recommendation-type shopper questions for that category, split by a fixed hash into
    development (70%) and held-out (30%) questions
  - every model sees every question 3 times with different candidate orders (fixed seeds)
  - development models are used while improving the listing; the held-out model and held-out questions are
    used only with split="final", so improvements are not tuned to one model
Diagnosis: what the questions ask about and what the chosen products state, that our CONFIRMED facts cover but
our listing does not say clearly. Rewrite: only those confirmed facts are added; nothing new is invented.
Limit: a simulated shopper is not Alexa for Shopping or any real assistant; results say so.
"""
import hashlib
import random
import re
from typing import Optional

import numpy as np

from . import config, reference
from .facts import FACT_LABELS, FactCard, feature_texts, usable_facts
from .llm import LLMError, ModelNotInstalled, chat_json
from .platforms import PlatformProfile
from .textutil import ASPECTS, TfIdf, contains_phrase, cosine_matrix, listing_text, tokens

LABELS = [chr(65 + i) for i in range(26)]
SKIP_FACTS = {"brand", "model", "category"}


def _h(s: str) -> int:
    return int(hashlib.sha256(s.encode()).hexdigest()[:8], 16)


def split_questions(questions: list[dict]) -> dict[str, list[dict]]:
    dev, hold = [], []
    for q in questions:
        (hold if _h(q["question"]) % 10 < 3 else dev).append(q)
    if not hold and len(dev) > 1:
        hold.append(dev.pop())
    return {"dev": dev, "final": hold}


def setup(card: FactCard, n_candidates: Optional[int] = None, leaf: Optional[str] = None,
          questions: Optional[list[str]] = None) -> dict:
    """Candidates and questions for this product; stored with the result so later runs reuse them.
    An experiment can fix the leaf category and the questions (eval/exp_shopper.py --setup)."""
    f = usable_facts(card)
    query = " ".join([f.get("product_name", ""), f.get("category", ""), *feature_texts(card)])
    leaf = leaf or reference.best_leaf_category(query)
    n = n_candidates or config.SHOPPER_CANDIDATES
    comps = reference.find_similar(query, n - 1, exclude_title=f.get("product_name", ""), leaf_category=leaf)
    if questions is not None:
        questions = [{"question": q, "leaf_category": leaf, "kind": "recommendation"} for q in questions]
    else:
        questions = reference.questions_for(leaf)
    same_leaf_q = [q for q in questions if q.get("leaf_category") == leaf]
    return {"leaf_category": leaf, "candidates": [{"asin": c.get("asin"), "brand": c.get("brand"),
                                                   "text": reference.product_text(c)} for c in comps],
            "questions": split_questions(same_leaf_q or questions), "data_source": reference.dataset()["source"],
            "synthetic": reference.dataset()["synthetic"],
            # coverage, so experiments can leave out products the reference data does not cover
            "candidates_same_leaf": sum(c.get("leaf_category") == leaf for c in comps),
            "questions_same_leaf": len(same_leaf_q),
            "top_similarity": max([c.get("similarity", 0) for c in comps] or [0])}


SHOPPER_SCHEMA = {
    "type": "object",
    "properties": {
        "top3": {"type": "array", "items": {"type": "string"}},
        "reasons": {"type": "array", "items": {"type": "object", "properties": {
            "label": {"type": "string"}, "reason": {"type": "string"}}, "required": ["label", "reason"]}},
        "not_chosen": {"type": "array", "items": {"type": "object", "properties": {
            "label": {"type": "string"}, "reason": {"type": "string"}}, "required": ["label", "reason"]}},
    },
    "required": ["top3", "reasons", "not_chosen"],
}
SHOPPER_SYSTEM = ("You are an AI shopping assistant. A customer asks a question. Choose the 3 products that best answer "
                  "it, using only what each listing says. Return their labels in order (best first) with a one-line "
                  "reason each, and a one-line reason for each product you did not choose.")


def _candidate_text(text: str, brand: Optional[str], limit: int = 700) -> str:
    return reference.strip_identity(" ".join(text.split()), brand)[:limit]


def _demo_choice(question: str, texts: list[str], rng: random.Random) -> dict:
    """Demo stand-in for an LLM shopper: lexical match + slight first-position bias + noise."""
    vec = TfIdf(texts + [question])
    sims = cosine_matrix(vec.transform([question]), vec.transform(texts))[0]
    scores = [s + (0.02 if i == 0 else 0) + rng.uniform(0, 0.03) for i, s in enumerate(sims)]
    order = list(np.argsort(scores)[::-1])
    q_terms = set(tokens(question))
    top = [LABELS[i] for i in order[:3]]
    reasons = [{"label": LABELS[i], "reason": "mentions " + ", ".join(sorted(q_terms & set(tokens(texts[i])))[:4])}
               for i in order[:3]]
    nc = [{"label": LABELS[i], "reason": "does not mention " + ", ".join(sorted(q_terms - set(tokens(texts[i])))[:4])}
          for i in order[3:]]
    return {"top3": top, "reasons": reasons, "not_chosen": nc}


async def ask(model: str, question: str, texts: list[str], seed: int) -> dict:
    if config.MODE == "demo":
        return _demo_choice(question, texts, random.Random(seed))
    lines = [f"Customer question: {question}", "", "Products:"]
    lines += [f"[{LABELS[i]}] {t}" for i, t in enumerate(texts)]
    raw = await chat_json(model, SHOPPER_SYSTEM, "\n".join(lines), SHOPPER_SCHEMA, temperature=0, seed=seed)
    raw["raw_top3"] = raw.get("top3", [])
    raw["top3"] = parse_labels(raw.get("top3", []), len(texts))[:3]
    return raw


def parse_labels(items, n: int) -> list[str]:
    """Labels from a model's top-3 list, whatever the wrapping: "C", "[C]", "Product C", "C) Brass mirror"."""
    valid, out = set(LABELS[:n]), []
    for x in items if isinstance(items, list) else [items]:
        x = str(x).strip()
        m = re.match(r"^\W*(?:product|option|item|label)?\s*\W*([A-Z])\b", x, re.I)
        lab = m.group(1).upper() if m else None
        if lab in valid and lab not in out:
            out.append(lab)
    return out


async def evaluate(our_fields: dict, card: FactCard, frozen: dict, split: str = "dev",
                   models: Optional[list[str]] = None, max_questions: int = 6, shuffles: Optional[int] = None,
                   on_progress=None) -> dict:
    """Runs the simulation. Returns per-model rates, the raw trials and the not-chosen reasons for us."""
    if split == "final":
        models = models or (config.SHOPPER_DEV_MODELS + [config.SHOPPER_HOLDOUT_MODEL])
    else:
        models = [m for m in (models or config.SHOPPER_DEV_MODELS) if m != config.SHOPPER_HOLDOUT_MODEL]
        if not models:
            raise ValueError("The held-out model can only be used with split='final'.")
    if config.MODE == "demo":
        models = ["demo-lexical-shopper" + ("-holdout" if split == "final" else "")]
    shuffles = shuffles or config.SHOPPER_SHUFFLES
    questions = frozen["questions"][split][:max_questions]
    brand = usable_facts(card).get("brand")
    ours = _candidate_text(listing_text(our_fields), brand)
    pool = [("OURS", ours)] + [(c["asin"], _candidate_text(c["text"], c.get("brand"))) for c in frozen["candidates"]]
    trials, errors = [], []
    failed: dict[str, str] = {}          # model -> first error, for models that never answered
    total, done = len(models) * len(questions) * shuffles, 0
    for model in models:
        for q in questions:
            for s in range(shuffles):
                if model in failed:
                    break                        # this model is not installed: skip its remaining calls
                done += 1
                if on_progress:
                    on_progress(done, total)
                seed = _h(f"{q['question']}|{s}")          # same order for every model and every listing version
                order = list(range(len(pool)))
                random.Random(seed).shuffle(order)
                texts = [pool[i][1] for i in order]
                try:
                    out = await ask(model, q["question"], texts, seed)
                except ModelNotInstalled as e:
                    errors.append(str(e))
                    failed.setdefault(model, str(e))
                    break                        # every call to this model would fail the same way
                except LLMError as e:
                    errors.append(str(e))
                    continue
                ids = [pool[order[LABELS.index(lbl)]][0] for lbl in out.get("top3", [])]
                our_label = LABELS[order.index(0)]
                trials.append({
                    "model": model, "question": q["question"], "shuffle": s, "our_position": order.index(0),
                    "top3": ids, "in_top3": "OURS" in ids, "top1": bool(ids) and ids[0] == "OURS",
                    "raw_top3": out.get("raw_top3"),
                    "first_position_chosen": bool(out.get("top3")) and out["top3"][0] == LABELS[0],
                    "not_chosen_reason": next((r.get("reason") for r in out.get("not_chosen", [])
                                               if isinstance(r, dict) and
                                               parse_labels([r.get("label", "")], len(texts)) == [our_label]), None),
                    "chosen_reasons": [r.get("reason", "") for r in out.get("reasons", []) if isinstance(r, dict)],
                    "chosen_texts": [dict(pool)[i] for i in ids if i != "OURS"],
                })
    per_model = {}
    for m in models:
        t = [x for x in trials if x["model"] == m]
        if t:
            per_model[m] = {"top3_rate": round(np.mean([x["in_top3"] for x in t]), 3),
                            "top1_rate": round(np.mean([x["top1"] for x in t]), 3), "trials": len(t),
                            "first_position_rate": round(np.mean([x["first_position_chosen"] for x in t]), 3),
                            "role": "held-out" if m == config.SHOPPER_HOLDOUT_MODEL else "development"}
    failed_models = [m for m in models if m not in per_model]
    missing_models = [m for m in failed_models if m in failed]
    if not trials:
        status = "unavailable"
        message = ("AI shopper could not run: models not installed: " + ", ".join(missing_models)
                   + ". Run: " + "; ".join(f"ollama pull {m}" for m in missing_models)) if missing_models else \
                  ("AI shopper could not run: " + (errors[0] if errors else "no answers from the shopper models."))
    elif failed_models:
        status = "partial"
        message = ("Some shopper models did not run: " + ", ".join(failed_models)
                   + (". Run: " + "; ".join(f"ollama pull {m}" for m in missing_models) if missing_models else "")
                   + ". Results below use the other models only.")
    else:
        status, message = "ok", ""
    all_t = trials or [{"in_top3": False, "top1": False}]
    return {"split": split, "models": models, "questions": [q["question"] for q in questions],
            "shuffles": shuffles, "candidates": len(pool),
            "top3_rate": round(float(np.mean([x["in_top3"] for x in all_t])), 3),
            "top1_rate": round(float(np.mean([x["top1"] for x in all_t])), 3),
            "per_model": per_model, "trials": trials, "errors": errors[:5],
            "status": status, "message": message, "failed_models": failed_models, "missing_models": missing_models,
            "chance_top3": round(3 / len(pool), 3), "mode": config.MODE,
            "note": "Simulated shopper; not a real assistant." + (" Demo mode: lexical stand-in, not an LLM."
                                                                    if config.MODE == "demo" else "")}


def diagnose(our_fields: dict, card: FactCard, evaluation: dict) -> dict:
    """Missing information: confirmed facts the questions/chosen products care about that our copy does not state."""
    facts = usable_facts(card)
    ours = listing_text(our_fields)
    evidence: dict[str, list[str]] = {}

    def note(key, why):
        evidence.setdefault(key, [])
        if why not in evidence[key]:
            evidence[key].append(why)

    for t in evaluation["trials"]:
        signals = [("question", t["question"])] + [("chosen product", x) for x in t["chosen_texts"][:2]]
        if t["not_chosen_reason"]:
            signals.append(("reason we were not chosen", t["not_chosen_reason"]))
        for kind, text in signals:
            for key, words in ASPECTS.items():
                if key in SKIP_FACTS:
                    continue
                if any(contains_phrase(text, w) for w in words):
                    note(key, kind)
    missing, ask_seller = [], []
    for key, why in evidence.items():
        value = facts.get(key)
        if value and not contains_phrase(ours, value):
            missing.append({"fact": key, "label": FACT_LABELS.get(key, key), "value": value, "evidence": why})
        elif not value and key not in ("brand", "origin"):
            ask_seller.append({"fact": key, "label": FACT_LABELS.get(key, key), "evidence": why,
                               "message": "Shoppers ask about this, but it is not a confirmed fact. "
                                          "Add it to the fact card if it is true."})
    for feat in feature_texts(card):
        if not contains_phrase(ours, feat) and any(
                contains_phrase(t["question"], w) for t in evaluation["trials"] for w in tokens(feat) if len(w) > 3):
            missing.append({"fact": "key_feature", "label": "Key feature", "value": feat, "evidence": ["question"]})
    missing.sort(key=lambda m: -len(m["evidence"]))
    return {"missing": missing, "ask_seller": ask_seller,
            "not_chosen_reasons": [t["not_chosen_reason"] for t in evaluation["trials"] if t["not_chosen_reason"]][:10]}


REWRITE_SCHEMA_NOTE = ("Add the listed facts to the copy where they fit naturally. Keep everything else. "
                       "Do not add any other information.")


QUESTION_REWRITE_NOTE = (
    "Shoppers ask questions like the ones above. Make the copy answer such needs directly with the facts on the card: "
    "put the facts shoppers ask about first, say them in the words shoppers use (unit conversions such as "
    "24 x 36 inches = about 2 x 3 feet are fine), and name the rooms and uses the product suits. Keep every fact the "
    "current text states (size, weight, material, color). Each bullet covers a different need; do not repeat the "
    "same fact or phrase across bullets. Do not add any fact, number, material, feature, accessory, hardware or "
    "claim that is not on the fact card (do not say it comes with hardware or is ready to hang unless the card "
    "says so).")


async def rewrite(card: FactCard, profile: PlatformProfile, fields: dict, missing: list[dict],
                  questions: Optional[list[str]] = None, not_chosen: Optional[list[str]] = None) -> dict:
    """Adds missing confirmed facts. When none is missing, rewrites the copy around the development questions
    (same facts, said the way shoppers ask; rule v4 allows use scenarios and conversions). Local mode only;
    the result is checked and repaired by the caller like any other rewrite."""
    if not missing and not questions:
        return dict(fields)
    statements = [f"{m['label']}: {m['value']}" if m["fact"] != "key_feature" else m["value"] for m in missing]
    if config.MODE == "demo":
        return _demo_add(profile, fields, statements) if statements else dict(fields)
    from .generate import regenerate_fields
    targets = [f.key for f in profile.fields if f.key != "title" and (f.is_list or (f.max_chars or 9999) > 300)]
    if statements:
        problems = {k: [f"Add these confirmed facts where they fit: {'; '.join(statements)}"] for k in targets[:2]}
        return await regenerate_fields(card, profile, fields, problems, attempt=50,
                                       extra_instructions=REWRITE_SCHEMA_NOTE)
    asks = "\n".join(f"  - {q}" for q in (questions or [])[:6])
    why = "\n".join(f"  - {r}" for r in dict.fromkeys(not_chosen or []) if r)
    note = (f"Shopper questions:\n{asks}\n" + (f"Why an assistant did not pick this product:\n{why}\n" if why else "")
            + QUESTION_REWRITE_NOTE)
    problems = {k: ["Answer shopper needs more directly (see below)."] for k in targets[:2]}
    return await regenerate_fields(card, profile, fields, problems, attempt=60, extra_instructions=note)


def _demo_add(profile: PlatformProfile, fields: dict, statements: list[str]) -> dict:
    out = dict(fields)
    sentence = " ".join(s.rstrip(".") + "." for s in statements)
    for f in profile.fields:
        if f.key == "title":
            continue
        if f.is_list:
            items = list(out.get(f.key) or [])
            limit = f.max_count or f.count or len(items) + len(statements)
            for s in statements:
                if len(items) < limit:
                    items.append(s)
                elif items:
                    items[-1] = s       # replace the last (least important) item
            out[f.key] = items
            break
    for f in profile.fields:
        if not f.is_list and (f.max_chars or 99999) > 300 and f.key != "search_terms":
            text = out.get(f.key) or ""
            if f.max_chars and len(text) + len(sentence) + 1 > f.max_chars:
                continue
            out[f.key] = f"{text} {sentence}".strip()
            break
    return out


# ---------- 11/21 improvement round (eval/exp_shopper_v2.py) ----------
# Lean evaluation: only the ranking is needed to measure the top-3 rate; asking for a reason per candidate made
# each call ~3x slower. Same system instruction otherwise, temperature 0, fixed seeds.
LEAN_SCHEMA = {"type": "object", "properties": {"top3": {"type": "array", "items": {"type": "string"}}},
               "required": ["top3"]}
LEAN_SYSTEM = ("You are an AI shopping assistant. A customer asks a question. Choose the 3 products that best answer "
               "it, using only what each listing says. Return only their labels, best first.")
VISIBLE_CHARS = 700          # what the simulated shopper reads of each listing (_candidate_text limit)


async def ask_lean(model: str, question: str, texts: list[str], seed: int) -> dict:
    if config.MODE == "demo":
        return _demo_choice(question, texts, random.Random(seed))
    lines = [f"Customer question: {question}", "", "Products:"] + [f"[{LABELS[i]}] {t}" for i, t in enumerate(texts)]
    raw = await chat_json(model, LEAN_SYSTEM, "\n".join(lines), LEAN_SCHEMA, temperature=0, seed=seed)
    return {"raw_top3": raw.get("top3", []), "top3": parse_labels(raw.get("top3", []), len(texts))[:3]}


async def evaluate_lean(our_fields: dict, card: FactCard, frozen: dict, split: str, models: list[str],
                        max_questions: int = 4, shuffles: int = 2, seed_salt: str = "") -> dict:
    """Top-3 rate with the lean prompt. Candidate orders come from fixed seeds (the same for every listing version,
    so versions are compared on identical orders); seed_salt gives a second, independent set of orders for a
    test-retest check of the measurement itself."""
    questions = frozen["questions"][split][:max_questions]
    brand = usable_facts(card).get("brand")
    pool = [("OURS", _candidate_text(listing_text(our_fields), brand, VISIBLE_CHARS))] + \
           [(c["asin"], _candidate_text(c["text"], c.get("brand"), VISIBLE_CHARS)) for c in frozen["candidates"]]
    trials, errors = [], []
    for model in models:
        for q in questions:
            for s in range(shuffles):
                seed = _h(f"{q['question']}|{s}{seed_salt}")
                order = list(range(len(pool)))
                random.Random(seed).shuffle(order)
                try:
                    out = await ask_lean(model, q["question"], [pool[i][1] for i in order], seed)
                except LLMError as e:
                    errors.append(str(e)[:200])
                    continue
                ids = [pool[order[LABELS.index(lbl)]][0] for lbl in out["top3"]]
                trials.append({"model": model, "question": q["question"], "shuffle": s, "our_position": order.index(0),
                               "in_top3": "OURS" in ids, "top1": bool(ids) and ids[0] == "OURS"})
    rate = lambda t: round(float(np.mean([x["in_top3"] for x in t])), 4) if t else None
    return {"top3_rate": rate(trials), "per_model": {m: rate([x for x in trials if x["model"] == m]) for m in models},
            "trials": len(trials), "errors": errors[:3]}


def visible_facts(fields: dict, card: FactCard, limit: int = VISIBLE_CHARS) -> dict:
    """Which confirmed facts a shopper that reads only the first `limit` characters actually sees."""
    text = " ".join(listing_text(fields).split())[:limit]
    facts = {k: v for k, v in usable_facts(card).items() if k not in SKIP_FACTS}
    seen = [k for k, v in facts.items() if contains_phrase(text, v)]
    return {"seen": seen, "facts": len(facts), "share": round(len(seen) / len(facts), 3) if facts else None}


SPEC_FACTS = [("dimensions", "Size"), ("weight", "Weight"), ("material", "Material"), ("capacity", "Capacity"),
              ("color", "Color")]


def frontload(fields: dict, card: FactCard, profile: PlatformProfile, questions: list[str]) -> dict:
    """Deterministic, no model: (1) bullets ordered by how much of the shoppers' wording they answer; (2) if the size,
    material or weight is not inside what a shopper reads first, one spec bullet built only from the fact card goes
    to the top (replacing the least relevant bullet when the list is full). Nothing is reworded, so nothing new can
    be invented. The inverted pyramid of GEO advice: the facts people ask about, first and scannable."""
    out = dict(fields)
    list_field = next((f for f in profile.fields if f.is_list), None)
    if not list_field or not out.get(list_field.key):
        return out
    items = list(out[list_field.key])
    q_words = [set(w for w in tokens(q) if len(w) > 2) for q in questions]
    score = lambda b: sum(len(set(tokens(b)) & qw) / max(1, len(qw)) for qw in q_words)
    items.sort(key=score, reverse=True)
    facts = usable_facts(card)
    head = " ".join(" ".join([out.get("title", ""), *[str(v) for k, v in out.items() if k not in (list_field.key,
                                                                                              "title", "description",
                                                                                              "search_terms")],
                               *items[:2]]).split())
    missing = [(label, facts[k]) for k, label in SPEC_FACTS if facts.get(k) and not contains_phrase(head, facts[k])]
    if missing:
        spec = "; ".join(f"{label}: {v}" for label, v in missing[:4])
        if list_field.max_chars_each:
            spec = spec[:list_field.max_chars_each]
        limit = list_field.max_count if list_field.max_count is not None else list_field.count
        items = [spec] + items
        if limit is not None and len(items) > limit:
            items = items[:limit]
    out[list_field.key] = items
    return out


EGEO_NOTE = (
    "Rewrite for an AI shopping assistant that compares this product with similar ones and must pick the best 3 for a "
    "customer's need. What such assistants reward (E-GEO, 2025): copy aligned with the customer's intent, the product's "
    "own selling points stated plainly, concrete specifications with numbers and units, easy scanning (one need per "
    "bullet, most important first), and a confident, factual tone. Put the facts that answer the shoppers' needs in "
    "the title and the first two bullets. Use the shoppers' own words where the facts allow (for example 'counter "
    "height', 'small space', 'easy to clean' only if the card supports it). No urgency, no comparisons with other "
    "brands, no superlatives, no reviews or ratings.")
FACT_LOCK = (
    "Hard rule: do not add any fact, number, material, feature, accessory, certification or claim that is not on the "
    "fact card. Keep every size, weight, material and color the current text states.")


async def rewrite_with_instruction(card: FactCard, profile: PlatformProfile, fields: dict, instruction: str,
                                   questions: list[str], attempt: int = 70) -> dict:
    """Rewrite the list field and the description following `instruction` (the E-GEO note or an instruction found
    by the meta-optimizer). FACT_LOCK is always appended and cannot be changed by the optimizer."""
    if config.MODE == "demo":
        return frontload(fields, card, profile, questions)
    from .generate import regenerate_fields
    targets = [f.key for f in profile.fields if f.key != "title" and (f.is_list or (f.max_chars or 9999) > 300)]
    asks = "\n".join(f"  - {q}" for q in questions[:6])
    note = f"Shopper needs:\n{asks}\n{instruction}\n{FACT_LOCK}"
    problems = {k: ["Make this answer the shopper needs (see below)."] for k in targets[:2]}
    problems["title"] = ["Lead with what the product is and the fact shoppers ask about most (see below)."]
    return await regenerate_fields(card, profile, fields, problems, attempt=attempt, extra_instructions=note)


META_SYSTEM = ("You improve instructions for a copywriting model. The copy is judged by AI shopping assistants that pick "
               "the 3 best of 10 products for a customer question. Propose a better instruction. It must keep the "
               "copy truthful: the writer may only use facts from the seller's fact card. Return JSON.")
META_SCHEMA = {"type": "object", "properties": {"analysis": {"type": "string"}, "instruction": {"type": "string"}},
               "required": ["analysis", "instruction"]}


async def propose_instruction(current: str, history: list[dict], examples: list[dict]) -> str:
    """One reflective step (GEPA / E-GEO style): the current instruction, the scores of earlier instructions and a few
    products with what changed and whether the assistant picked them -> a revised instruction (<= 150 words)."""
    if config.MODE == "demo":
        return current + " Put the size first."
    hist = "\n".join(f"- score {h['score']:.3f}: {h['instruction'][:400]}" for h in history[-4:])
    ex = "\n\n".join(f"Product {i + 1} ({e['leaf']}): top-3 rate before {e['before']:.2f}, after {e['after']:.2f}\n"
                     f"Shopper questions: {'; '.join(e['questions'][:3])}\nRewritten copy (start): {e['copy'][:500]}"
                     for i, e in enumerate(examples[:5]))
    user = (f"Current instruction:\n{current}\n\nEarlier instructions and their average top-3 rate:\n{hist}\n\n"
            f"Products rewritten with the current instruction:\n{ex}\n\nWrite an improved instruction (at most 150 "
            "words) that would make the assistants pick these products more often for such questions, using only "
            "facts the seller confirmed. Say what to put first, how to phrase it and what to avoid.")
    raw = await chat_json(config.TEXT_MODEL, META_SYSTEM, user, META_SCHEMA, temperature=0.7, seed=len(history))
    return " ".join(str(raw.get("instruction", "")).split())[:1200] or current


# ---------- 11/25 supplementary methods (new functions only; nothing above is changed) ----------
# Pointwise scoring: a second way to measure, used next to the top-3 rate, not instead of it.
SCORE_SCHEMA = {"type": "object", "properties": {"score": {"type": "integer"}, "reason": {"type": "string"}},
                "required": ["score"]}
SCORE_SYSTEM = (
    "You are an AI shopping assistant. Rate how well ONE product listing answers the customer's question, "
    "using only what the listing says. Rubric: "
    "0-2 = wrong kind of product or irrelevant; "
    "3-4 = right kind of product but says nothing about what the question asks; "
    "5-6 = touches part of the question, vaguely or without concrete facts; "
    "7-8 = addresses every part of the question, at least one part with a concrete fact; "
    "9-10 = answers every part with concrete facts (size, material, use, care) and nothing contradicts the question. "
    "Return JSON with an integer score and a reason of at most 15 words.")


def _demo_score(question: str, text: str, seed: int) -> int:
    """Demo stand-in: share of the question's words the listing uses, plus a little seeded noise."""
    q = set(w for w in tokens(question) if len(w) > 2)
    share = len(q & set(tokens(text))) / max(1, len(q))
    return max(0, min(10, round(3 + 6 * share + random.Random(seed).uniform(-1, 1))))


async def ask_score(model: str, question: str, text: str, seed: int, temperature: float = 0.0) -> int:
    if config.MODE == "demo":
        return _demo_score(question, text, seed)
    raw = await chat_json(model, SCORE_SYSTEM, f"Customer question: {question}\n\nListing:\n{text}", SCORE_SCHEMA,
                          temperature=temperature, seed=seed)
    try:
        return max(0, min(10, int(raw.get("score") or 0)))
    except (TypeError, ValueError):
        return 0


async def evaluate_pointwise(our_fields: dict, card: FactCard, frozen: dict, split: str, models: list[str],
                             max_questions: int = 3, samples: int = 3, temperature: float = 0.7,
                             limit: int = VISIBLE_CHARS, seed_salt: str = "") -> dict:
    """Each listing is rated alone on a 0-10 rubric; `samples` draws are averaged. A candidate's score does not
    depend on our listing, so it comes from the cache after the first listing version.
    percentile: share of the 9 candidates our listing beats (ties count half; chance 0.5).
    p_top3: expected top-3 rate with ties split evenly (comparable to the top-3 rate; chance 0.3)."""
    questions = frozen["questions"][split][:max_questions]
    brand = usable_facts(card).get("brand")
    pool = [("OURS", _candidate_text(listing_text(our_fields), brand, limit))] + \
           [(c["asin"], _candidate_text(c["text"], c.get("brand"), limit)) for c in frozen["candidates"]]
    trials, errors, draws_by_model = [], [], {m: [] for m in models}
    for model in models:
        for q in questions:
            scores = {}
            try:
                for cid, text in pool:
                    draws = [await ask_score(model, q["question"], text, _h(f"{q['question']}|{cid}|{s}{seed_salt}"),
                                             temperature) for s in range(samples)]
                    draws_by_model[model] += draws
                    scores[cid] = sum(draws) / len(draws)
            except LLMError as e:
                errors.append(str(e)[:200])
                continue
            ours, others = scores["OURS"], [v for k, v in scores.items() if k != "OURS"]
            if not others:
                continue
            better, ties = sum(o > ours for o in others), sum(o == ours for o in others)
            pct = (sum(o < ours for o in others) + 0.5 * ties) / len(others)
            p_top3 = 0.0 if better >= 3 else min(1.0, (3 - better) / (ties + 1))
            trials.append({"model": model, "question": q["question"], "score": round(ours, 3),
                           "percentile": round(pct, 4), "p_top3": round(p_top3, 4)})
    mean = lambda t, k: round(float(np.mean([x[k] for x in t])), 4) if t else None
    top_share = {m: (round(max(d.count(v) for v in set(d)) / len(d), 3) if d else None)
                 for m, d in draws_by_model.items()}
    return {"percentile": mean(trials, "percentile"), "p_top3": mean(trials, "p_top3"), "score": mean(trials, "score"),
            "per_model": {m: mean([x for x in trials if x["model"] == m], "percentile") for m in models},
            "most_common_score_share": top_share, "trials": len(trials), "errors": errors[:3]}


def visible_facts_v2(fields: dict, card: FactCard, limit: int = VISIBLE_CHARS) -> dict:
    """visible_facts, but a size, weight or capacity also counts as seen when the text states it in another unit
    or spelling (50 x 150 x 178 cm for "50.0 x 150.0 x 178.0 centimeters"; 47 kg for "47000.00 grams")."""
    from .factcheck import VOLUME, WEIGHT, _close, quantities
    text = " ".join(listing_text(fields).split())[:limit]
    facts = {k: v for k, v in usable_facts(card).items() if k not in SKIP_FACTS}
    in_text = quantities(text)
    kinds = {"dimensions": ("length",), "weight": ("weight", "oz"), "capacity": ("volume", "oz")}
    oz = {"weight": WEIGHT["oz"], "capacity": VOLUME["oz"]}

    def si(q, key):
        return q["value"] * oz[key] if q["kind"] == "oz" else q["value"]

    seen = []
    for k, v in facts.items():
        if contains_phrase(text, v):
            seen.append(k)
        elif k in kinds:
            want = [si(q, k) for q in quantities(v) if q["kind"] in kinds[k]]
            have = [si(q, k) for q in in_text if q["kind"] in kinds[k]]
            if want and all(any(_close(w, h) for h in have) for w in want):
                seen.append(k)
    return {"seen": seen, "facts": len(facts), "share": round(len(seen) / len(facts), 3) if facts else None}


# Front-loading, corrected version: order by meaning, never drop a bullet, readable units.
_NUM = r"\d+(?:\.\d+)?"
_DIMS_RE = re.compile(rf"^\s*({_NUM}(?:\s*[x×*]\s*{_NUM}){{0,2}})\s*([A-Za-z\"]+)\.?\s*$")
_LENGTH_MM = {"mm": 1, "millimeter": 1, "millimeters": 1, "cm": 10, "centimeter": 10, "centimeters": 10,
              "in": 25.4, "inch": 25.4, "inches": 25.4, '"': 25.4}
_WEIGHT_G = {"g": 1, "gram": 1, "grams": 1, "kg": 1000, "kilogram": 1000, "kilograms": 1000, "oz": 28.3495,
             "ounce": 28.3495, "ounces": 28.3495, "lb": 453.592, "lbs": 453.592, "pound": 453.592, "pounds": 453.592}


def _fmt(x: float) -> str:
    return f"{round(x, 2 if abs(x) < 10 else 1):g}"


def humanize_quantity(value: str) -> str:
    """A size or weight in both unit systems, conversion only: "47000.00 grams" -> "103.6 lb (47 kg)";
    "50.0 x 150.0 x 178.0 centimeters" -> "50 x 150 x 178 cm (19.7 x 59.1 x 70.1 in)". Anything this cannot
    parse, and package sizes, are returned unchanged."""
    if not value or "package" in value.lower():
        return value
    m = _DIMS_RE.match(value)
    if not m:
        return value
    nums, unit = [float(n) for n in re.findall(_NUM, m.group(1))], m.group(2).lower()
    if unit in _LENGTH_MM:
        mm = [n * _LENGTH_MM[unit] for n in nums]
        cm, inch = " x ".join(_fmt(v / 10) for v in mm), " x ".join(_fmt(v / 25.4) for v in mm)
        return f"{inch} in ({cm} cm)" if _LENGTH_MM[unit] == 25.4 else f"{cm} cm ({inch} in)"
    if unit in _WEIGHT_G and len(nums) == 1:
        g = nums[0] * _WEIGHT_G[unit]
        imperial = f"{_fmt(g / 453.592)} lb" if g >= 453.592 else f"{_fmt(g / 28.3495)} oz"
        metric = f"{_fmt(g / 1000)} kg" if g >= 1000 else f"{_fmt(g)} g"
        return f"{imperial} ({metric})"
    return value


async def _meaning_scores(items: list[str], questions: list[str]) -> tuple[list[float], str]:
    """For each bullet, the highest similarity to any shopper question (embeddings; TF-IDF in demo mode or when
    the embedding model is missing)."""
    if not items or not questions:
        return [0.0] * len(items), "none"
    backend = "TF-IDF (demo / fallback; not semantic embeddings)"
    m = None
    if config.MODE != "demo":
        try:
            from .llm import embed
            m = np.array(await embed(items + questions))
            backend = f"embeddings ({config.EMBED_MODEL})"
        except LLMError:
            m = None
    if m is None:
        vec = TfIdf(items + questions)
        m = vec.transform(items + questions)
    sims = cosine_matrix(m[: len(items)], m[len(items):])
    return [float(row.max()) for row in sims], backend


async def frontload_semantic(fields: dict, card: FactCard, profile: PlatformProfile, questions: list[str],
                             info: Optional[dict] = None) -> dict:
    """Corrected front-loading (11/25). Against frontload(): (1) bullets are ordered by meaning, not by shared
    words; (2) no bullet is ever removed: the specs a shopper does not see early go into Item Highlights, else
    onto the end of the first bullet, else nowhere (recorded in info); (3) sizes and weights are written in both
    unit systems. Nothing else is reworded. info (optional dict) receives what was done."""
    out = dict(fields)
    note = {"order_backend": None, "spec": None, "spec_placed": None}
    list_field = next((f for f in profile.fields if f.is_list), None)
    if not list_field or not out.get(list_field.key):
        if info is not None:
            info.update(note)
        return out
    items = list(out[list_field.key])
    scores, note["order_backend"] = await _meaning_scores(items, questions)
    order = sorted(range(len(items)), key=lambda i: -scores[i])          # stable: ties keep the original order
    items = [items[i] for i in order]
    facts = usable_facts(card)
    skip = (list_field.key, "title", "description", "search_terms")
    head = " ".join(" ".join([str(out.get("title", "")), *[str(v) for k, v in out.items() if k not in skip],
                              *items[:2]]).split())
    shown = visible_facts_v2({"head": head}, card, limit=10**6)["seen"]
    missing = [(label, humanize_quantity(facts[k]) if k in ("dimensions", "weight") else facts[k])
               for k, label in SPEC_FACTS if facts.get(k) and k not in shown and "package" not in facts[k].lower()]
    hl = next((f for f in profile.fields if f.key == "item_highlights" and not f.is_list), None)
    for n in range(min(4, len(missing)), 0, -1):                         # as many specs as fit, fewer if needed
        spec = "; ".join(f"{label}: {v}" for label, v in missing[:n])
        if hl is not None:
            cur = str(out.get(hl.key) or "").strip()
            new = spec if not cur else f"{cur.rstrip('.')}. {spec}"
            if not hl.max_chars or len(new) <= hl.max_chars:
                out[hl.key] = new
                note.update(spec=spec, spec_placed=hl.key)
                break
        new = f"{items[0].rstrip('. ')}. {spec}"
        if not list_field.max_chars_each or len(new) <= list_field.max_chars_each:
            items[0] = new
            note.update(spec=spec, spec_placed=f"{list_field.key}[1]")
            break
    else:
        if missing:
            note.update(spec="; ".join(f"{label}: {v}" for label, v in missing[:4]), spec_placed="not added")
    out[list_field.key] = items
    if info is not None:
        info.update(note)
    return out
