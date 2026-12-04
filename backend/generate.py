"""Copy generation: fact card + platform profile -> the text fields for that platform.

1. The model outputs JSON, and the platform profile decides which fields exist and which limits apply.
2. Code enforces length limits; we do not rely on the model to count characters.
3. Only CONFIRMED facts are given to the model, so it has nothing unconfirmed to repeat.
4. RAG: a few real bestseller listings from the same category are shown as style examples (not as facts),
   excluding the product itself and near-duplicate variants.
5. Repair (repair.py) rewrites only the fields that failed, with the reasons written into the prompt.
"""
import re
from typing import Optional

from . import config, reference
from .facts import FACT_LABELS, FactCard, feature_texts, usable_facts
from .llm import LLMError, chat_json
from .platforms import FieldRule, PlatformProfile
from .textutil import norm, tokens

PROMPT_VERSION = "gen-v5.1"   # 2026-11-21: inches as "in" (an unescaped 81" cut answers); rule v4 claim types


def facts_as_text(card: FactCard) -> str:
    """Only confirmed, non-empty facts are written; the model has nothing unconfirmed to invent from."""
    facts = usable_facts(card)
    lines = [f"- {label}: {facts[key]}" for key, label in FACT_LABELS.items() if key in facts]
    feats = feature_texts(card)
    if feats:
        lines.append("- Key features: " + "; ".join(feats))
    return "\n".join(lines)


def trim_to_limit(text: str, max_chars: int) -> str:
    """Cut at a word boundary when too long (fallback; week 2 replaces this with a rewrite that explains the failure)."""
    text = " ".join(text.split())
    if len(text) <= max_chars:
        return text
    cut = text[:max_chars]
    if " " in cut:
        cut = cut[: cut.rfind(" ")]
    words = cut.rstrip(" ,;-").split()
    while words and words[-1].lower() in {"and", "with", "of", "for", "the", "a", "in", "&"}:
        words.pop()                      # do not end on a dangling word such as "with Lid and"
    return " ".join(words).rstrip(" ,;-")


def join_phrases(phrases: list[str], max_chars: int, strict_repeats: bool = False) -> str:
    """Title: the model gives phrases ordered by importance; code joins them and stops when the next one does not fit.
    A phrase whose words are all already in the title is skipped (avoids repeated keywords)."""
    title = ""
    for p in phrases:
        p = " ".join(p.split())
        if not p:
            continue
        words = {w for w in tokens(p) if len(w) > 2}
        if title and words and words <= set(tokens(title)):
            continue
        if strict_repeats and title and words & set(tokens(title)):
            continue           # platform forbids repeated keywords: drop phrases that would repeat one
        candidate = p if not title else f"{title}, {p}"
        if len(candidate) > max_chars:
            break
        title = candidate
    return title or trim_to_limit(" ".join(phrases), max_chars)


def build_schema(profile: PlatformProfile, only: Optional[set] = None) -> dict:
    props = {}
    for f in profile.fields:
        if only is not None and f.key not in only:
            continue
        if f.key == "title":
            props["title_phrases"] = {"type": "array", "items": {"type": "string"}}
        elif f.is_list:
            props[f.key] = {"type": "array", "items": {"type": "string"}}
        else:
            props[f.key] = {"type": "string"}
    return {"type": "object", "properties": props, "required": list(props)}


def field_instruction(f: FieldRule) -> str:
    parts = [f"- {f.key}:"]
    if f.key == "title":
        parts = ["- title_phrases: 4-8 short phrases, ordered by importance (brand and product type first)."]
    elif f.is_list:
        parts.append(f"Aim for {f.generation_count} items.")
        if f.min_count is not None:
            parts.append(f"At least {f.min_count} items.")
        if f.max_count is not None:
            parts.append(f"At most {f.max_count} items.")
        if f.min_chars_each is not None:
            parts.append(f"Each item at least {f.min_chars_each} characters.")
        if f.max_chars_each is not None:
            parts.append(f"Each item at most {f.max_chars_each} characters.")
    for name, unit, bound in (("min_chars", "characters", "at least"),
                              ("max_chars", "characters", "at most"),
                              ("min_words", "English words", "at least"),
                              ("max_bytes", "UTF-8 bytes", "at most")):
        value = getattr(f, name)
        if value is not None:
            parts.append(f"{bound} {value} {unit}.")
            if name == "min_words":
                parts.append("Reach the length by giving each confirmed fact its own full sentence (what it is and "
                             "what it means for the buyer); never add facts, filler or repeated sentences.")
    if f.duplicate_items:
        parts.append("Do not repeat items.")
    if f.no_lists:
        parts.append("No bullet or numbered lists inside this field.")
    if f.one_paragraph:
        parts.append("Write one paragraph.")
    if f.no_urls:
        parts.append("No URLs.")
    if f.banned_phrases:
        parts.append("Do not use: " + ", ".join(f.banned_phrases) + ".")
    if f.placeholder_values:
        parts.append("Do not output placeholders: " + ", ".join(f.placeholder_values) + ".")
    if f.note:
        parts.append(f.note)
    return " ".join(parts)


def trim_to_bytes(text: str, max_bytes: int) -> str:
    """Do not split a UTF-8 code point; prefer a whole-word boundary."""
    if len(text.encode("utf-8")) <= max_bytes:
        return text
    cut = text.encode("utf-8")[:max_bytes].decode("utf-8", errors="ignore")
    if " " in cut:
        cut = cut[:cut.rfind(" ")]
    return cut.rstrip()


ITEM_MARKER = re.compile(r"^\s*(?:[-*\u2022\u2013x]\s+|\d{1,2}[.)]\s+)")


def postprocess(raw: dict, profile: PlatformProfile, only: Optional[set] = None) -> dict:
    out = {}
    for f in profile.fields:
        if only is not None and f.key not in only:
            continue
        if f.key == "title":
            out["title"] = join_phrases(raw.get("title_phrases", []), f.max_chars or 200, f.no_repeated_keywords)
        elif f.is_list:
            # the partial-regenerate prompt lists items as "  - ..." / "  x ...", and the model sometimes copies the
            # marker into the new items: list items never start with a bullet or number marker
            items = [ITEM_MARKER.sub("", i).strip() for i in raw.get(f.key, []) if i.strip()]
            items = [i for i in items if i]
            limit = f.max_count if f.max_count is not None else f.count
            if limit is not None:
                items = items[:limit]
            out[f.key] = [trim_to_limit(i, f.max_chars_each or 500) for i in items]
        else:
            out[f.key] = trim_to_limit(raw.get(f.key, ""), f.max_chars or 5000)
            if f.max_bytes is not None:
                out[f.key] = trim_to_bytes(out[f.key], f.max_bytes)
    return out


# ---------- demo mode: a template that uses only confirmed facts ----------

def _fact_sentences(card: FactCard) -> list[str]:
    """One plain sentence per confirmed fact. Used by demo mode, which must not invent anything."""
    f = usable_facts(card)
    name = f.get("product_name", f.get("category", "product"))
    brand = f.get("brand", "")
    full = f"{brand} {name}".strip()
    out = [f"The {full} is described here using only the facts the seller confirmed on the fact card."]
    templates = [
        ("model", "Its model number is {}, which helps you order the same item again or find matching parts."),
        ("color", "It comes in {}, as shown in the product photos."),
        ("pattern", "The surface has a {} look."),
        ("shape", "Its shape is a {}, which is easy to recognize on a shelf or a desk."),
        ("material", "It is made of {}."),
        ("capacity", "It holds {}."),
        ("dimensions", "It measures {}, so check the space where you plan to use or store it."),
        ("weight", "It weighs {}."),
        ("origin", "It is made in {}."),
        ("use_scenarios", "It is suited to these uses: {}."),
        ("target_audience", "It is intended for {}."),
        ("category", "It belongs to the {} category."),
    ]
    for key, t in templates:
        if key in f:
            out.append(t.format(f[key].lower() if key in ("color", "pattern", "shape") else f[key]))
    for feat in feature_texts(card):
        out.append(f"Feature: {feat.rstrip('.')}.")
    return out


def demo_listing(card: FactCard, profile: PlatformProfile, only: Optional[set] = None) -> dict:
    """Demo mode: no model call. A template turns the confirmed facts into copy. If the confirmed facts are
    too few for a rule (e.g. Walmart's 150 words), the check reports it instead of padding with filler."""
    f = usable_facts(card)
    feats = feature_texts(card)
    sentences = _fact_sentences(card)
    phrases = [f"{f.get('brand', '')} {f.get('product_name', f.get('category', ''))}".strip(),
               f.get("capacity", ""), f.get("color", ""), f.get("material", ""), *feats]
    specs = " ".join(f"{label}: {f[k]}." for k, label in
                     [("dimensions", "Dimensions"), ("weight", "Weight"), ("capacity", "Capacity")] if k in f)

    def fit(limit: int) -> str:
        """Whole sentences that fit within the limit (never cut a sentence in the middle)."""
        out = ""
        for s in sentences[1:] or sentences:
            cand = f"{out} {s}".strip()
            if len(cand) > limit:
                break
            out = cand
        return out
    raw = {"title_phrases": [p for p in phrases if p]}
    items = feats + ([specs] if specs else []) + sentences[1:]
    for fr in profile.fields:
        if fr.key == "title":
            continue
        if fr.is_list:
            raw[fr.key] = items[: fr.generation_count]
        elif fr.key == "search_terms":
            words = " ".join(f.get(k, "") for k in ("product_name", "color", "material", "category")).lower()
            raw[fr.key] = " ".join(dict.fromkeys(w for w in words.replace(">", " ").replace("&", " ").split()))
        elif (fr.max_chars or 9999) <= 200:
            raw[fr.key] = fit(fr.max_chars)
        else:
            raw[fr.key] = " ".join(sentences)
    return postprocess(raw, profile, only)


SYSTEM = (
    "You write e-commerce product listings in English. Use ONLY the facts provided. "
    "Do not invent sizes, weights, materials, certifications, awards, guarantees, performance numbers "
    "or compatibility. If a fact is missing, leave it out. Do not use any banned word. "
    "Every number must come from the facts or be a unit conversion of one; you may say a product was tested, "
    "but never give test figures. No country of origin, warranty, return policy or authenticity claim unless "
    "the facts state it, and no installation or service advice that the facts do not give. "
    "Unless the facts state it, never write: eco claims (recycled, eco-friendly, sustainable), health or safety "
    "claims (non-toxic, BPA-free, child-safe, shatterproof), care claims (dishwasher safe, machine washable), "
    "-resistant or -proof claims the material does not typically have, accessories or parts included, or "
    "compatibility with other products. "
    "Write inches as in (81 in, 7 ft 10 in), never with a double-quote mark, which breaks the JSON answer. "
    "Do not mention any other marketplace or platform, and avoid absolute claims (best, highest, guaranteed, "
    "the best you will ever own). "
    "Warm, descriptive wording about style, mood and everyday use is welcome. "
    "Reference listings, if shown, are style examples from other products: never copy their facts."
)

ZERO_SHOT_SYSTEM = "You write e-commerce product listings in English."


def bestseller_info(card: FactCard, exclude_title: str = "") -> dict:
    f = usable_facts(card)
    query = " ".join([f.get("category", ""), f.get("category", ""), f.get("product_name", ""), *feature_texts(card)])
    query = reference.strip_identity(re.sub(r"amazon\s+brand", " ", query, flags=re.I), f.get("brand"))
    facts_text = "\n".join(list(f.values()) + feature_texts(card))
    return reference.bestseller_reference(query, facts_text, k=3,
                                          exclude_title=exclude_title or f.get("product_name", ""))


def _rag_block(card: FactCard, exclude_title: str = "") -> tuple[str, list[dict], dict]:
    info = bestseller_info(card, exclude_title)
    examples = info["examples"]
    if not examples:
        return "", [], info
    lines = ["Reference listings from the same category (style only, other products, do not copy facts):"]
    for e in examples:
        lines.append(f"* {e['title']}")
        lines += [f"    - {x}" for x in e["features"][:3]]
    if info["terms_on_card"]:
        lines.append("Bestsellers in this category often mention these points, which this product's confirmed facts "
                     "include; state them clearly: " + ", ".join(info["terms_on_card"]) + ".")
    return "\n".join(lines), examples, info


def build_prompt(card: FactCard, profile: PlatformProfile, use_rag: bool = True,
                 exclude_title: str = "") -> tuple[str, dict]:
    rag, examples, info = _rag_block(card, exclude_title) if use_rag else ("", [], {})
    user = "\n".join([
        f"Platform: {profile.name}",
        f"Tone: {profile.tone}",
        f"Banned words: {', '.join(profile.banned_words) or '(none)'}",
        "",
        "Product facts (confirmed by the seller):",
        facts_as_text(card),
        "",
        *([rag, ""] if rag else []),
        "Write these fields:",
        *[field_instruction(f) for f in profile.fields],
    ])
    bestsellers = {k: info.get(k) for k in ("leaf_category", "terms_on_card", "ask_seller", "note")} if info else {}
    return user, {"prompt_version": PROMPT_VERSION, "rag_examples": examples, "bestsellers": bestsellers,
                  "model": config.TEXT_MODEL}


def zero_shot_prompt(seller_text: str, profile: PlatformProfile) -> str:
    """Baseline ① in the copy experiment: a generic request, no fact card, rules or examples."""
    return (f"Write a {profile.name} product listing for this product. Fields: "
            f"{', '.join(f.key for f in profile.fields)} (title as title_phrases).\n\nProduct: {seller_text}")


async def generate_listing(card: FactCard, profile: PlatformProfile, force: bool = False,
                           use_rag: bool = True, meta: Optional[dict] = None, seed: Optional[int] = None) -> dict:
    """force=True: write a new version (Regenerate button) instead of returning the cached one.
    meta (optional dict) receives the prompt version, model and RAG examples used."""
    if config.MODE == "demo":
        if meta is not None:
            meta.update({"prompt_version": "demo-template", "rag_examples": [], "model": "none (demo template)"})
        return demo_listing(card, profile)
    user, info = build_prompt(card, profile, use_rag)
    stats: dict = {}
    raw = await chat_json(config.TEXT_MODEL, SYSTEM, user, build_schema(profile), force=force, seed=seed, stats=stats)
    if meta is not None:
        meta.update({**info, **stats})
    fields = postprocess(raw, profile)
    expanded = await expand_short_fields(card, profile, fields, seed=seed)
    if meta is not None and expanded:
        meta["expanded_fields"] = expanded
    return fields


EXPAND_SCHEMA = {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}


def _words(text: str) -> int:
    return len(re.findall(r"[A-Za-z0-9][A-Za-z0-9'’-]*", text or ""))


async def expand_short_fields(card: FactCard, profile: PlatformProfile, fields: dict, seed: Optional[int] = None,
                              tries: int = 2) -> list[str]:
    """A text field under its word minimum (Walmart's 150-word description) gets a dedicated expansion call:
    one short paragraph per group of confirmed facts, no new facts, no filler. Skipped when the card has too few
    facts to reach the minimum honestly (the checker then asks the seller for facts). Changes fields in place;
    returns the keys it expanded."""
    if config.MODE == "demo":
        return []
    facts = usable_facts(card)
    n_facts = len(facts) + len(feature_texts(card))
    done = []
    for f in profile.fields:
        if f.is_list or not f.min_words or not isinstance(fields.get(f.key), str):
            continue
        if _words(fields[f.key]) >= f.min_words or n_facts * config.WORDS_PER_FACT < f.min_words:
            continue
        target = f.min_words + 30
        fact_lines = "\n".join(f"- {k}: {v}" for k, v in facts.items())
        fact_lines += "".join(f"\n- feature: {x}" for x in feature_texts(card))
        user = (f"Confirmed facts:\n{fact_lines}\n\nCurrent {f.label} ({_words(fields[f.key])} words):\n{fields[f.key]}\n\n"
                f"Rewrite it to about {target} words (at least {f.min_words}) as ONE flowing paragraph that covers, in "
                f"order: what the product is and who it is for; materials and construction; size, weight and other "
                f"specifications; everyday use. Give each confirmed fact its own sentence and say what it means for "
                f"the buyer. Name the product once, then say 'it'. Use only the confirmed facts: no new numbers, "
                f"materials, certifications, warranties or claims, and no repeated sentences. Plain text, no line "
                f"breaks.")
        best = fields[f.key]
        for k in range(tries):
            try:
                raw = await chat_json(config.TEXT_MODEL, SYSTEM, user, EXPAND_SCHEMA, temperature=0.4,
                                      seed=(seed or 7) + k)
            except LLMError:
                continue              # e.g. the model ran on until its token limit: keep the text we have
            text = (raw.get("text") or "").strip()
            if f.max_chars and len(text) > f.max_chars:
                continue
            if _words(text) > _words(best):
                best = text
            if _words(best) >= f.min_words:
                break
        if _words(best) < f.min_words:
            best = await _write_by_sections(f, facts, feature_texts(card), best, seed) or best
        if f.min_words - 40 <= _words(best) < f.min_words:
            topped = await _top_up(f, facts, feature_texts(card), best, seed)
            if not (f.max_chars and len(topped) > f.max_chars):
                best = topped
        if f.one_paragraph:
            best = " ".join(best.split())
        if best != fields[f.key]:
            fields[f.key] = best
            done.append(f.key)
    return done


SECTIONS = [
    ("what the product is", ("product_name", "brand", "category")),
    ("who it is for and where it fits in the home or office", ("target_audience", "use_scenarios", "category")),
    ("its materials, color and finish", ("material", "color", "pattern", "shape")),
    ("its size, weight and other specifications", ("dimensions", "weight", "capacity", "model", "included")),
    ("everyday use and care", ("care", "use_scenarios", "category")),
]


async def _write_by_sections(f, facts: dict, features: list[str], current: str, seed: Optional[int]) -> Optional[str]:
    """Fallback when one call stays short: one short paragraph per section, each from its own facts, joined.
    Small models keep each paragraph near the asked length, so the total reliably clears the minimum."""
    plan = []
    for k, (topic, keys) in enumerate(SECTIONS):
        sub = {key: facts[key] for key in keys if key in facts}
        lines = "\n".join(f"- {a}: {b}" for a, b in sub.items())
        if k == 1 and features:
            lines += "".join(f"\n- feature: {x}" for x in features)
        if lines:
            plan.append((k, topic, lines))
    # small models write about two thirds of the length they are asked for, so ask for half again as much
    per = max(45, round(1.5 * f.min_words / max(1, len(plan))))
    paras = []
    for k, topic, lines in plan:
        user = (f"Product: {facts.get('product_name', '')}\nFacts for this paragraph:\n{lines}\n\n"
                f"Write three sentences, about {per} words in total, about {topic}, for part of a {f.label}. Use only "
                f"these facts and say what each means for the buyer. No new numbers, materials or claims. "
                + ("Name the product once." if k == 0 else "Do not name the product; say 'it'.")
                + " Plain text, no line breaks.")
        try:
            raw = await chat_json(config.TEXT_MODEL, SYSTEM, user, EXPAND_SCHEMA, temperature=0.4,
                                  seed=(seed or 7) + 10 + k)
        except LLMError:
            continue
        text = (raw.get("text") or "").strip()
        if text:
            paras.append(text)
    joined = " ".join(" ".join(p.split()) for p in paras)      # one paragraph: Walmart wants a flowing paragraph
    if _words(joined) < f.min_words:
        joined = await _top_up(f, facts, features, joined, seed)
    if _words(joined) <= _words(current) or (f.max_chars and len(joined) > f.max_chars):
        return None
    return joined


async def _top_up(f, facts: dict, features: list[str], text: str, seed: Optional[int], tries: int = 3) -> str:
    """Last step for a description a little under its minimum: ask for a few more sentences about the same
    confirmed facts (everyday use, who it suits, what each fact means for the buyer) and append them."""
    fact_lines = "\n".join(f"- {a}: {b}" for a, b in facts.items()) + "".join(f"\n- feature: {x}" for x in features)
    for k in range(tries):
        need = f.min_words - _words(text)
        if need <= 0:
            break
        user = (f"Confirmed facts:\n{fact_lines}\n\nDescription so far:\n{text}\n\n"
                f"Write {max(2, need // 15 + 2)} more sentences, about {need + 25} words, that continue this "
                f"description: how the buyer will use it day to day, who it suits, and what the confirmed facts mean "
                f"for them. Do not repeat sentences already written and do not name the product. No new numbers, "
                f"materials, certifications, warranties or claims. Plain text, no line breaks.")
        try:
            raw = await chat_json(config.TEXT_MODEL, SYSTEM, user, EXPAND_SCHEMA, temperature=0.4,
                                  seed=(seed or 7) + 30 + k)
        except LLMError:
            continue
        more = " ".join((raw.get("text") or "").split())
        if more and norm(more) not in norm(text):
            text = f"{text} {more}".strip()
    return text


async def generate_zero_shot(seller_text: str, profile: PlatformProfile, seed: Optional[int] = None) -> dict:
    raw = await chat_json(config.TEXT_MODEL, ZERO_SHOT_SYSTEM, zero_shot_prompt(seller_text, profile),
                          build_schema(profile), seed=seed)
    # only structural post-processing (joining title phrases); no limits are enforced for the baseline
    out = {}
    for f in profile.fields:
        if f.key == "title":
            out["title"] = ", ".join(raw.get("title_phrases", []))
        else:
            out[f.key] = raw.get(f.key, [] if f.is_list else "")
    return out


REPAIR_SYSTEM = SYSTEM + (" You are fixing specific problems found by a checker. Rewrite only the fields you are "
                          "given. Remove anything not supported by the facts rather than inventing support.")


async def regenerate_fields(card: FactCard, profile: PlatformProfile, current: dict,
                            problems: dict[str, list[str]], attempt: int, stats: Optional[dict] = None,
                            extra_instructions: str = "") -> dict:
    """Rewrite only the failing fields. problems: field -> list of reasons. Returns the merged listing."""
    only = set(problems)
    if config.MODE == "demo":
        fixed = demo_repair(card, profile, current, problems)
    else:
        fixes = []
        for key, reasons in problems.items():
            cur = current.get(key)
            cur_text = "\n".join(f"  - {x}" for x in cur) if isinstance(cur, list) else f"  {cur}"
            fixes.append(f"Field {key}. Current text:\n{cur_text}\nProblems:\n" +
                         "\n".join(f"  * {r}" for r in reasons))
        user, _ = build_prompt(card, profile)
        user += ("\n\nRewrite ONLY these fields and fix every problem listed:\n\n" + "\n\n".join(fixes) +
                 (f"\n\n{extra_instructions}" if extra_instructions else ""))
        raw = await chat_json(config.TEXT_MODEL, REPAIR_SYSTEM, user, build_schema(profile, only),
                              temperature=0.4, seed=1000 + attempt, stats=stats)
        fixed = postprocess(raw, profile, only)
    for k in list(fixed):
        if k in only and cut_at_quote(fixed[k], current.get(k)):
            fixed[k] = current.get(k)        # the answer stopped at an inch mark (81"): keep the old text
    return {**current, **{k: v for k, v in fixed.items() if k in only}}


def cut_at_quote(new, old) -> bool:
    """True when a rewritten field looks cut off at a double-quote inch mark: an unescaped 81" ends the JSON string,
    so the model's answer stops right after the number (seen in the AI shopper run of 2026-11-20)."""
    last = (new[-1] if new else "") if isinstance(new, list) else (new or "")
    last = str(last).strip()
    if not re.search(r"\d['\u2032]?\d*$", last):
        return False
    old_text = " ".join(old) if isinstance(old, list) else str(old or "")
    shorter = len(str(new).split()) < 0.6 * len(old_text.split())
    return shorter or (last + '"') in old_text


def merge_kept(current: dict, new: dict, keep: dict) -> dict:
    """Put the seller's approved text back exactly where it was and fill only the rejected places with new text.
    keep: list field -> indexes of approved items; text field -> True. New items that repeat an approved or a
    rejected item are not used; a rejected place with no fresh replacement keeps its old text (and stays
    unapproved), so nothing approved is ever lost."""
    out = dict(current)
    for key, kept in keep.items():
        cur, fresh = current.get(key), new.get(key)
        if isinstance(cur, list):
            kept = {i for i in kept if 0 <= i < len(cur)}
            seen = {norm(x) for x in cur}
            pool = [x for x in (fresh or []) if isinstance(x, str) and x.strip() and norm(x) not in seen]
            merged = list(cur)
            for i in range(len(cur)):
                if i not in kept and pool:
                    merged[i] = pool.pop(0)
            out[key] = merged
        elif kept is not True and isinstance(fresh, str) and fresh.strip():
            out[key] = fresh
    return out


async def regenerate_unapproved(card: FactCard, profile: PlatformProfile, current: dict, keep: dict,
                                seed: int = 7, stats: Optional[dict] = None) -> dict:
    """Second round after the seller ticked what to keep: rewrite only the items and fields that were not
    approved. keep has an entry for every field to touch (list field -> approved indexes, text field -> True
    when approved). Approved text is never changed."""
    todo = {}
    for key, kept in keep.items():
        cur = current.get(key)
        if isinstance(cur, list):
            kept = {i for i in (kept or []) if isinstance(i, int) and 0 <= i < len(cur)}
            if len(kept) < len(cur):
                todo[key] = kept
        elif cur is not None and kept is not True:
            todo[key] = False
    if not todo:
        return dict(current)
    if config.MODE == "demo":
        return merge_kept(current, demo_listing(card, profile, set(todo)), todo)
    lines = []
    for key, kept in todo.items():
        cur = current[key]
        if isinstance(cur, list):
            approved = [cur[i] for i in sorted(kept) if 0 <= i < len(cur)]
            rejected = [x for i, x in enumerate(cur) if i not in kept]
            lines.append(f"Field {key}: keep these approved items word for word:\n" +
                         "\n".join(f"  - {x}" for x in approved or ["(none)"]) +
                         f"\nThe seller rejected these items. Write {len(rejected)} new items that say something "
                         f"different (do not repeat or reword them):\n" + "\n".join(f"  x {x}" for x in rejected) +
                         f"\nReturn the whole list: the approved items unchanged plus the {len(rejected)} new ones.")
        else:
            lines.append(f"Field {key}: the seller rejected this text. Write a different version from the same "
                         f"facts:\n  x {cur}")
    user, _ = build_prompt(card, profile)
    user += "\n\nThe seller reviewed the listing. Rewrite ONLY these fields:\n\n" + "\n\n".join(lines)
    raw = await chat_json(config.TEXT_MODEL, SYSTEM, user, build_schema(profile, set(todo)),
                          temperature=0.8, seed=seed, stats=stats)
    return merge_kept(current, postprocess(raw, profile, set(todo)), todo)


def demo_repair(card: FactCard, profile: PlatformProfile, current: dict, problems: dict[str, list[str]]) -> dict:
    """Demo stand-in for the model: rebuild the failing fields from the confirmed-facts template."""
    template = demo_listing(card, profile, set(problems))
    return {k: template.get(k, current.get(k)) for k in problems}
