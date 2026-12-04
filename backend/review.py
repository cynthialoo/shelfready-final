"""One check report per listing version: platform rules + fact checks (+ LLM judge in local mode).

Severity decides what must be fixed before a clean export:
  must-fix  = hard platform-rule violations, fact conflicts, unsupported numbers/attributes/claims,
              cross-platform inconsistencies
  review    = soft rules (recommendations), subjective wording, judge findings
Judge findings together cost at most JUDGE_PENALTY_CAP points and are never sent to automatic repair.
The total score is shown for orientation only; it never outranks a must-fix problem.
"""
import re
from typing import Optional

from . import config
from .checks import PENALTY, check_compliance
from .facts import FactCard, feature_texts, usable_facts
from .factcheck import check_fields, consistency, fact_refs, judge
from .platforms import PlatformProfile

JUDGE_RULES = {"judge_unsupported"}       # LLM judge findings: review only, capped penalty, never auto-repaired
MUST_FIX_FACT_RULES = {"fact_conflict", "unsupported_number", "unsupported_attribute", "unsupported_claim",
                       "cross_platform_inconsistent"}


def context_of(card: FactCard) -> dict:
    f = usable_facts(card)
    return {"brand": f.get("brand") or card.brand.value, "model": f.get("model") or card.model.value,
            "category": f.get("category")}


def facts_needed(min_words: int) -> int:
    return -(-min_words // max(1, config.WORDS_PER_FACT))


def completeness(card: FactCard, profiles: dict[str, PlatformProfile]) -> dict:
    """How full the fact card is, counted the same way as the word-minimum check: confirmed fields plus confirmed
    key features. `recommended` lists the platforms that need a number of facts to reach a word minimum without
    filler. A hint for the seller, never a gate."""
    return {"confirmed": len(usable_facts(card)) + len(feature_texts(card)),
            "recommended": {pid: p.facts_recommended() for pid, p in profiles.items() if p.facts_recommended()}}


def explain_word_minimums(issues: list[dict], card: FactCard) -> None:
    """A text below its word minimum has two possible causes. With too few confirmed facts the model can only pad,
    so the seller is asked for more facts and automatic repair skips the field. With enough facts, repair is told
    to expand each fact instead of adding filler. (In place.)"""
    n_facts = len(usable_facts(card)) + len(feature_texts(card))
    for i in issues:
        if i.get("rule") != "min_words":
            continue
        m = re.search(r"at least (\d+)", i["message"])
        need = facts_needed(int(m.group(1))) if m else 0
        if n_facts < need:
            i["cause"] = "too_few_facts"
            i["message"] += (f". The fact card has {n_facts} confirmed facts; about {need} are needed to reach this "
                             f"length without filler. Add and confirm more facts (materials, dimensions, features, "
                             f"care, what is included), then regenerate.")
        else:
            i["cause"] = "short_copy"
            i["message"] += (". Expand: give each confirmed fact its own full sentence (what it is and what it means "
                             "for the buyer). Do not add facts, filler or repeated sentences.")


def must_fix(issue: dict) -> bool:
    return issue["level"] == "hard" or issue.get("rule") in MUST_FIX_FACT_RULES


def summarize(compliance: dict, fact_issues: list[dict], scope: dict, refs: Optional[dict] = None) -> dict:
    issues = compliance["issues"] + fact_issues
    for i in compliance["issues"]:
        i.setdefault("category", "compliance")
    rule_penalty = sum(PENALTY.get(i["level"], 0) for i in issues
                       if i.get("rule") != "subjective" and i.get("rule") not in JUDGE_RULES)
    judge_penalty = min(config.JUDGE_PENALTY_CAP,
                        sum(PENALTY.get(i["level"], 0) for i in issues if i.get("rule") in JUDGE_RULES))
    score = max(0, 100 - rule_penalty - judge_penalty)
    blocking = [i for i in issues if must_fix(i)]
    status = "red" if blocking else "yellow" if issues else "green"
    return {"score": score, "status": status, "issues": issues, "must_fix": len(blocking),
            "counts": {"compliance": len(compliance["issues"]), "fact": len(fact_issues)},
            "scope": {"rules": "configured_rules_only", **scope}, "profile_version": compliance["profile_version"],
            "fact_refs": refs or {}}


async def review_listing(fields: dict, profile: PlatformProfile, card: FactCard, use_judge: bool = True) -> dict:
    compliance = check_compliance(fields, profile, context_of(card))
    explain_word_minimums(compliance["issues"], card)
    fact_issues = check_fields(fields, card)
    scope = {"fact_check": "deterministic (numbers, colors, materials, specific claims)"}
    if use_judge:
        extra, info = await judge(fields, card)
        fact_issues += extra
        scope.update(info)
    else:
        scope["llm_judge"] = "not run"
    return summarize(compliance, fact_issues, scope, fact_refs(fields, card))


def review_sync(fields: dict, profile: PlatformProfile, card: FactCard) -> dict:
    """Deterministic layers only (no model call)."""
    compliance = check_compliance(fields, profile, context_of(card))
    explain_word_minimums(compliance["issues"], card)
    return summarize(compliance, check_fields(fields, card),
                     {"fact_check": "deterministic", "llm_judge": "not run"}, fact_refs(fields, card))


def add_consistency(reports: dict[str, dict], listings: dict[str, dict]) -> list[dict]:
    """Adds cross-platform issues to each affected platform's report (in place). Returns the issues."""
    issues = consistency(listings)
    for issue in issues:
        for p in issue["platforms"]:
            if p in reports:
                reports[p]["issues"].append(issue)
                reports[p]["must_fix"] += 1
                reports[p]["status"] = "red"
    return issues


def rank_key(report: dict) -> tuple:
    """Candidate order: no fact errors first, then no hard rule problems, then fewer suggestions, then score."""
    fact_errors = sum(1 for i in report["issues"] if i.get("rule") in MUST_FIX_FACT_RULES)
    hard = sum(1 for i in report["issues"] if i["level"] == "hard")
    soft = sum(1 for i in report["issues"] if i["level"] == "soft")
    return (fact_errors, hard, soft, -report["score"])
