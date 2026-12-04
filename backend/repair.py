"""Automatic repair: first generation + at most MAX_REPAIRS (3) repair attempts.

- Triggered by must-fix problems (hard rule violations and fact errors), not by a score threshold:
  a 95-point listing with an unsupported claim is still repaired.
- Only the failing fields are rewritten; fields that passed are locked.
- Every round is kept (input, output, problems, time). The best candidate is chosen by rank_key:
  fewer fact errors first, then fewer hard problems, then fewer suggestions, then score. A high-scoring
  version with a hard problem never beats a clean one.
- Early stop: if a round does not reduce the number of problems being fixed (must-fix problems, plus
  suggestions when include_soft), the loop stops; more rounds rarely help and each one costs a model call.
- If problems remain after the last attempt the listing goes to manual review with the reasons listed.
- JSON format retries are counted separately (inside llm.chat_json) from these content repairs.
"""
import time
from typing import Optional

from . import config
from .facts import FactCard
from .generate import expand_short_fields, regenerate_fields
from .platforms import PlatformProfile
from .review import JUDGE_RULES, must_fix, rank_key, review_listing


def problems_by_field(report: dict, profile: PlatformProfile, include_soft: bool = False) -> dict[str, list[str]]:
    keys = {f.key for f in profile.fields}
    out: dict[str, list[str]] = {}
    for i in report["issues"]:
        if i["field"] not in keys:
            continue                       # e.g. cross-platform attributes: fix the fact card instead
        if i.get("cause") == "too_few_facts":
            continue                       # only the seller can fix this (more facts); a rewrite could only pad
        if must_fix(i) or (include_soft and i.get("rule") != "subjective" and i.get("rule") not in JUDGE_RULES):
            out.setdefault(i["field"], []).append(i["message"])
    return out


def restore_kept(original: dict, new: dict, keep: dict) -> dict:
    out = dict(new)
    for key, kept in keep.items():
        orig = original.get(key)
        if isinstance(orig, list) and isinstance(out.get(key), list) and kept not in (True, False, None):
            items = list(out[key])
            for i in kept:
                if isinstance(i, int) and 0 <= i < len(orig):
                    if i < len(items):
                        items[i] = orig[i]
                    else:
                        items.append(orig[i])
            out[key] = items
        elif kept is True and key in original:
            out[key] = orig
    return out


async def repair_listing(card: FactCard, profile: PlatformProfile, fields: dict, report: dict,
                         max_repairs: Optional[int] = None, include_soft: bool = False,
                         use_judge: bool = True, keep: Optional[dict] = None) -> dict:
    """keep: the seller's approved text (list field -> item indexes, text field -> True). Approved text is put back
    after every rewrite, so repair never changes it; a problem inside approved text is left for the seller."""
    max_repairs = config.MAX_REPAIRS if max_repairs is None else max_repairs
    rounds = [{"attempt": 0, "fields": fields, "report": report, "changed": [], "seconds": 0.0, "format_retries": 0}]
    best = rounds[0]
    current = rounds[0]
    stopped_early = False

    def target_count(rep: dict) -> int:
        return sum(1 for i in rep["issues"]
                   if must_fix(i) or (include_soft and i["level"] == "soft" and i.get("rule") not in JUDGE_RULES))

    for attempt in range(1, max_repairs + 1):
        problems = problems_by_field(current["report"], profile, include_soft)
        if not problems:
            break
        t0 = time.time()
        stats: dict = {}
        new_fields = await regenerate_fields(card, profile, current["fields"], problems, attempt, stats)
        await expand_short_fields(card, profile, new_fields, seed=attempt)     # a rewrite must not undo the length
        if keep:
            new_fields = restore_kept(fields, new_fields, keep)
        new_report = await review_listing(new_fields, profile, card, use_judge=use_judge)
        before = target_count(current["report"])
        current = {"attempt": attempt, "fields": new_fields, "report": new_report, "changed": sorted(problems),
                   "problems": problems, "seconds": round(time.time() - t0, 2),
                   "format_retries": stats.get("format_retries", 0)}
        rounds.append(current)
        if rank_key(new_report) < rank_key(best["report"]):
            best = current
        if target_count(new_report) >= before and attempt < max_repairs:
            stopped_early = True        # no improvement this round: stop instead of trying again
            break
    remaining = [i for i in best["report"]["issues"] if must_fix(i)]
    return {
        "fields": best["fields"],
        "report": best["report"],
        "status": "passed" if not remaining else "needs_review",
        "chosen_attempt": best["attempt"],
        "attempts": len(rounds) - 1,
        "stopped_early": stopped_early,
        "remaining": [i["message"] for i in remaining],
        "rounds": [{k: v for k, v in r.items() if k != "fields"} | {"fields": r["fields"]} for r in rounds],
    }
