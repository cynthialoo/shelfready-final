"""Deterministic checks of configured rules, not a guarantee of platform acceptance.

Context rules use the brand and model from the fact card (passed in `context`) so that a brand such as
"Yahoo!" or a model number such as "Style #1042" is not reported as a violation.
Fact checks live in factcheck.py and image checks in images.py.
"""
import re
from collections import Counter
from typing import Optional

from .platforms import PlatformProfile
from .textutil import FUNCTION_WORDS

EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B50\u2B55\uFE0F\u200D]")
YEAR_RE = re.compile(r"(?<![\w\-#/.])((?:19|20)\d{2})(?![\w\-])(?!\s*(?:ml|mm|cm|w|watts?|mah|lumens?|rpm|pcs|pieces|"
                     r"count|ct|sq|gb|mb|tb|psi|btu|v|volts?|g|kg|lbs?|oz|x)\b)", re.I)
RANKING_RE = re.compile(r"(?<![\w#])#\s?1(?![\d\w])|\bnumber\s+one\b|\bno\.\s?1\b(?!\d)|\bbest[\s\-]?sell(?:ing|er)\b|"
                        r"\btop[\s\-]?rated\b|\b(?:america|world)['’]?s\s+(?:#\s?1|best|favorite)\b", re.I)
ACRONYM_OK = 3          # upper-case words up to this length are treated as acronyms (USB, LED, BPA)
PENALTY = {"hard": 15, "soft": 5}
WORD_RE = re.compile(r"[A-Za-z0-9]+(?:['’\-][A-Za-z0-9]+)*")
LIST_RE = re.compile(r"(?m)^\s*(?:[•*\-]\s+|\d+[.)]\s+)")
URL_RE = re.compile(r"(?:https?://|www\.)[^\s<>]+|(?<![\w@])[a-z0-9][a-z0-9.-]*\.(?:com|net|org|io|edu|gov|co)\b(?:/[^\s<>]*)?", re.I)


def word_count(text: str) -> int:
    """English profile convention: an apostrophe/hyphenated word counts as one."""
    return len(WORD_RE.findall(text))


def phrase_pattern(phrase: str) -> re.Pattern:
    parts = re.split(r"[\s\-]+", phrase.strip())
    return re.compile(r"(?<!\w)" + r"[\s\-]+".join(re.escape(p) for p in parts) + r"(?!\w)", re.I)


def _brand_spans(text: str, context: dict) -> list[tuple[int, int]]:
    spans = []
    for key in ("brand", "model"):
        value = (context or {}).get(key)
        if value:
            for m in re.finditer(re.escape(value), text, re.I):
                spans.append(m.span())
    return spans


def _in_spans(pos: int, spans) -> bool:
    return any(a <= pos < b for a, b in spans)


def context_issues(text: str, f, context: dict, label: str, add) -> None:
    """W2-01B context rules for one text value."""
    spans = _brand_spans(text, context)
    brand_words = {w.lower() for k in ("brand", "model") for w in re.findall(r"\w+", (context or {}).get(k) or "")}
    words = [(m.group(0), m.start()) for m in re.finditer(r"[A-Za-z][A-Za-z0-9'’]*", text)]

    if f.max_word_repeats:
        counts = Counter(w.lower() for w, _ in words if w.lower() not in FUNCTION_WORDS)
        for w, n in counts.items():
            if n > f.max_word_repeats:
                add("word_repeats", f'{label} repeats "{w}" {n} times; at most {f.max_word_repeats} allowed '
                                    "(prepositions, articles and conjunctions are exempt)")
    if f.no_repeated_keywords:
        counts = Counter(w.lower() for w, pos in words
                         if len(w) > 2 and w.lower() not in FUNCTION_WORDS and w.lower() not in brand_words
                         and not _in_spans(pos, spans))
        repeated = [w for w, n in counts.items() if n > 1]
        if repeated:
            add("repeated_keywords", f'{label} repeats the keyword(s): {", ".join(repeated)}')
    if f.no_all_caps:
        considered = [w for w, pos in words if len(w) > ACRONYM_OK and not _in_spans(pos, spans)
                      and w.lower() not in brand_words]
        caps = [w for w in considered if w.isupper()]
        if len(considered) >= 2 and len(caps) / len(considered) > 0.5:
            add("all_caps", f"{label} is mostly in capital letters; use normal capitalization")
    if f.banned_chars:
        bad = sorted({c for i, c in enumerate(text) if c in f.banned_chars and not _in_spans(i, spans)})
        if bad:
            add("banned_chars", f'{label} contains character(s) {" ".join(bad)} that are not allowed '
                                "here (allowed only as part of the brand name)")
    if f.no_emoji and EMOJI_RE.search(text):
        add("emoji", f"{label} contains an emoji or pictographic symbol")
    if f.check_years:
        for m in YEAR_RE.finditer(text):
            if not _in_spans(m.start(), spans):
                add("year", f'{label} mentions the year "{m.group(1)}". Years are only allowed for some categories; '
                            "please check this one (sizes such as 2000 ml are not affected)")
                break


def check_compliance(listing: dict, profile: PlatformProfile, context: Optional[dict] = None) -> dict:
    issues = []
    for f in profile.fields:
        def add(rule, message, level=None):
            issues.append({"field": f.key, "level": level or f.severity(rule),
                           "rule": rule, "message": message})

        value = listing.get(f.key)
        if value is None:
            items = []
        elif f.is_list:
            if not isinstance(value, list) or any(not isinstance(x, str) for x in value):
                add("type", f"{f.label} must be a list of text items", "hard")
                continue
            items = [(i, x.strip()) for i, x in enumerate(value, 1) if x.strip()]
        else:
            if not isinstance(value, str):
                add("type", f"{f.label} must be text", "hard")
                continue
            items = [(1, value.strip())] if value.strip() else []
        if not items:
            if f.required:
                add("required", f"{f.label} is required but empty")
            continue

        if f.is_list:
            n = len(items)
            # Legacy count remains exact. New target_count only guides generation.
            if f.count is not None and n != f.count:
                add("count", f"{f.label} needs {f.count} non-empty items, found {n}")
            if f.min_count is not None and n < f.min_count:
                add("min_count", f"{f.label} needs at least {f.min_count} non-empty items, found {n}")
            if f.max_count is not None and n > f.max_count:
                add("max_count", f"{f.label} allows at most {f.max_count} items, found {n}")
            seen = set()
            for i, item in items:
                if f.min_chars_each is not None and len(item) < f.min_chars_each:
                    add("min_chars_each", f"{f.label} item {i} needs at least {f.min_chars_each} characters")
                if f.max_chars_each is not None and len(item) > f.max_chars_each:
                    add("max_chars_each", f"{f.label} item {i} has {len(item)} characters; the limit is {f.max_chars_each}")
                normalized = " ".join(item.casefold().split())
                if f.duplicate_items and normalized in seen:
                    add("duplicate_items", f"{f.label} item {i} repeats an earlier item")
                seen.add(normalized)
        else:
            text = items[0][1]
            for rule, count, limit, too_many in (
                ("max_chars", len(text), f.max_chars, True),
                ("min_chars", len(text), f.min_chars, False),
                ("max_bytes", len(text.encode("utf-8")), f.max_bytes, True),
                ("min_words", word_count(text), f.min_words, False),
            ):
                if limit is not None and (count > limit if too_many else count < limit):
                    unit = "words" if rule == "min_words" else "bytes" if rule == "max_bytes" else "characters"
                    bound = "at most" if too_many else "at least"
                    add(rule, f"{f.label} has {count} {unit}; {bound} {limit} required")

        for i, text in items:
            label = f"{f.label} item {i}" if f.is_list else f.label
            if f.no_lists and LIST_RE.search(text):
                add("no_lists", f"{label} must not contain a bullet or numbered list")
            if f.one_paragraph and re.search(r"\n\s*\n", text):
                add("one_paragraph", f"{label} must be one paragraph")
            phrases = [p for p in profile.banned_words + f.banned_phrases if p.strip()]
            if f.no_urls or any(p.lower() in {"http", "https", "www."} for p in phrases):
                for _ in URL_RE.finditer(text):
                    add("no_urls", f"{label} contains a URL", f.rule_levels.get("no_urls", "hard"))
            # Merge overlapping phrase hits; URL patterns are handled only above.
            hits = []
            for phrase in phrases:
                if phrase.lower() in {"http", "https", "www."}:
                    continue
                for match in phrase_pattern(phrase).finditer(text):
                    hits.append((match.start(), match.end(), phrase))
            occupied = []
            for start, end, phrase in sorted(hits, key=lambda h: (h[0], -h[1])):
                if any(start < b and end > a for a, b in occupied):
                    continue
                occupied.append((start, end))
                add("banned_word", f'{label} contains the banned phrase "{phrase}"', f.rule_levels.get("banned_word", "hard"))
            if f.ranking_claims:
                spans = _brand_spans(text, context)
                for m in RANKING_RE.finditer(text):
                    a, b = m.span()
                    if any(a < y and b > x for x, y in occupied) or _in_spans(a, spans):
                        continue          # already reported as a banned phrase, or part of the brand/model
                    occupied.append((a, b))
                    add("ranking_claim", f'{label} contains the ranking claim "{m.group(0)}"',
                        f.rule_levels.get("ranking_claim", "hard"))
            context_issues(text, f, context or {}, label, add)
            if " ".join(text.casefold().split()) in {" ".join(p.casefold().split()) for p in f.placeholder_values}:
                add("placeholder", f"{label} is a placeholder, not product content")

    score = max(0, 100 - sum(PENALTY[i["level"]] for i in issues))
    status = "red" if any(i["level"] == "hard" for i in issues) else "yellow" if issues else "green"
    return {"score": score, "status": status, "issues": issues,
            "scope": "configured_rules_only", "profile_version": profile.version, "category": "compliance"}
