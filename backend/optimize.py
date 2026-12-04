"""The optimization panel: AI shopper (5.1), anti-homogenization (5.2), or both in order (5.3).

Each stage: diagnose -> rewrite with confirmed facts only -> check (rules + facts) -> repair if a must-fix
problem appeared -> measure again on the SAME frozen candidates/questions/competitors.
New unsupported statements introduced by a rewrite are counted separately from the overall rate.
"""
from typing import Optional

from .llm import LLMError
from . import config, shopper, uniqueness
from .facts import FactCard
from .platforms import PlatformProfile
from .repair import repair_listing
from .review import MUST_FIX_FACT_RULES, review_listing


def _fact_errors(report: dict) -> int:
    return sum(1 for i in report["issues"] if i.get("rule") in MUST_FIX_FACT_RULES)


async def _check_and_repair(card, profile, before_report, fields, use_judge):
    report = await review_listing(fields, profile, card, use_judge=use_judge)
    repaired = None
    if report["must_fix"]:
        repaired = await repair_listing(card, profile, fields, report, use_judge=use_judge)
        fields, report = repaired["fields"], repaired["report"]
    return fields, report, {
        "new_unsupported": max(0, _fact_errors(report) - _fact_errors(before_report)),
        "repair": None if repaired is None else {"status": repaired["status"], "attempts": repaired["attempts"]},
    }


async def run_shopper(card: FactCard, profile: PlatformProfile, fields: dict, report: dict,
                      frozen: Optional[dict] = None, split: str = "dev", use_judge: bool = True,
                      max_questions: int = 6, quick: bool = False, progress=None) -> dict:
    frozen = frozen or shopper.setup(card)
    say = progress or (lambda text: None)
    sim = {"max_questions": max_questions}
    if quick and split != "final":     # quick estimate for the web page; the full run is eval/exp_shopper.py
        sim = {"max_questions": config.QUICK_SHOPPER_QUESTIONS, "shuffles": config.QUICK_SHOPPER_SHUFFLES,
               "models": [m for m in config.SHOPPER_DEV_MODELS
                          if m != config.SHOPPER_HOLDOUT_MODEL][:config.QUICK_SHOPPER_MODELS] or None}
    before = await shopper.evaluate(fields, card, frozen, split=split, **sim,
                                    on_progress=lambda d, t: say(f"AI shopper, current copy: {d}/{t} questions"))
    strip = lambda e: {k: v for k, v in e.items() if k != "trials"} | {"trials": len(e["trials"])}
    if before["status"] == "unavailable":
        # Nothing to learn from: keep the listing unchanged and tell the user why
        return {"stage": "ai_shopper", "status": "unavailable", "message": before["message"], "frozen": frozen,
                "before": strip(before), "after": strip(before), "delta_top3": None,
                "diagnosis": {"missing": [], "ask_seller": [], "not_chosen_reasons": []},
                "fields": fields, "report": report, "new_unsupported": 0, "repair": None,
                "data_source": frozen["data_source"], "synthetic": frozen["synthetic"],
                "warning": _synthetic_warning(frozen["synthetic"])}
    diag = shopper.diagnose(fields, card, before)
    say("AI shopper: rewriting and checking")
    try:
        new_fields = await shopper.rewrite(card, profile, fields, diag["missing"], questions=before["questions"],
                                           not_chosen=diag["not_chosen_reasons"][:5])
    except LLMError:                    # a broken model answer: keep the copy as it is rather than fail the run
        new_fields = dict(fields)
        diag["rewrite_failed"] = True
    new_fields, new_report, extra = await _check_and_repair(card, profile, report, new_fields, use_judge)
    after = await shopper.evaluate(new_fields, card, frozen, split=split, **sim,
                                   on_progress=lambda d, t: say(f"AI shopper, new copy: {d}/{t} questions"))
    return {"stage": "ai_shopper", "status": before["status"], "quick": quick and split != "final", "message": before["message"], "frozen": frozen, "before": strip(before), "after": strip(after),
            "delta_top3": round(after["top3_rate"] - before["top3_rate"], 3), "diagnosis": diag,
            "fields": new_fields, "report": new_report, **extra,
            "data_source": frozen["data_source"], "synthetic": frozen["synthetic"],
            "warning": _synthetic_warning(frozen["synthetic"])}


def _synthetic_warning(synthetic: bool) -> str:
    """Local mode without real reference data falls back to the small synthetic demo set: say so plainly."""
    if synthetic and config.MODE != "demo":
        return ("Using synthetic demo reference data (not matched to this product's category). "
                "Results are for illustration only.")
    return ""


async def run_uniqueness(card: FactCard, profile: PlatformProfile, fields: dict, report: dict,
                         frozen: Optional[dict] = None, use_judge: bool = True) -> dict:
    before = await uniqueness.analyze(fields, card, profile, frozen)
    new_fields = await uniqueness.rewrite(card, profile, fields, before)
    new_fields, new_report, extra = await _check_and_repair(card, profile, report, new_fields, use_judge)
    after = await uniqueness.analyze(new_fields, card, profile, before["frozen"])
    b, a = before["similarity"]["mean"], after["similarity"]["mean"]
    drop = None if not b else round((b - a) / b, 3)
    return {"stage": "uniqueness", "frozen": before["frozen"] | {"competitors": before["frozen"]["competitors"]},
            "before": _slim(before), "after": _slim(after), "relative_similarity_drop": drop,
            "retention": uniqueness.retained(fields, new_fields, card), "fields": new_fields, "report": new_report,
            **extra, "data_source": before["data_source"], "synthetic": before["synthetic"],
            "warning": _synthetic_warning(before["synthetic"])}


def _slim(a: dict) -> dict:
    out = {k: v for k, v in a.items() if k not in ("frozen",)}
    out["similarity"] = {k: v for k, v in a["similarity"].items() if k != "per_competitor"} | {
        "top": sorted(a["similarity"]["per_competitor"], key=lambda x: -x["similarity"])[:5]}
    return out


async def optimize(card: FactCard, profile: PlatformProfile, fields: dict, report: dict, mode: str = "both",
                   split: str = "dev", frozen: Optional[dict] = None, use_judge: bool = True,
                   quick: bool = False, progress=None) -> dict:
    frozen = frozen or {}
    stages = []
    cur_fields, cur_report = fields, report
    if mode in ("shopper", "both"):
        s = await run_shopper(card, profile, cur_fields, cur_report, frozen.get("shopper"), split, use_judge,
                              quick=quick, progress=progress)
        stages.append(s)
        cur_fields, cur_report = s["fields"], s["report"]
    if mode in ("uniqueness", "both"):
        if progress:
            progress("Uniqueness: comparing with similar listings")
        u = await run_uniqueness(card, profile, cur_fields, cur_report, frozen.get("uniqueness"), use_judge)
        stages.append(u)
        cur_fields, cur_report = u["fields"], u["report"]
    return {"mode": mode, "split": split, "quick": quick and split != "final", "stages": stages, "fields": cur_fields, "report": cur_report,
            "frozen": {s["stage"].replace("ai_", ""): s["frozen"] for s in stages}}
