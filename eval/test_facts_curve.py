"""Fact-card levels of the fact-count curve (eval/exp_facts_curve.py). No models needed."""
from backend.facts import feature_texts, usable_facts
from eval.common import card_at_level, card_from_item
from eval.exp_facts_curve import n_useful_facts, summarize

ITEM = {"item_id": "X1",
        "answer_key": {"product_name": "Steel Bottle", "brand": "Acme", "model": "B-1", "color": "Blue",
                       "material": "Stainless steel", "dimensions": "7 x 7 x 25 cm", "weight": "300 g",
                       "category": "Water Bottle"},
        "real_listing": {"title": "Steel Bottle", "bullets": [f"Selling point {i}" for i in range(1, 9)]}}


def test_features_are_feature_items_that_the_backend_can_read():
    card = card_from_item(ITEM, features=True)
    assert feature_texts(card) == [f"Selling point {i}" for i in range(1, 6)]      # crashed with dicts before 11/25


def test_level_1_is_the_current_evaluation_card():
    assert card_at_level(ITEM, "L1") == card_from_item(ITEM)


def test_levels_add_bullets_in_the_original_order():
    assert feature_texts(card_at_level(ITEM, "L2")) == ["Selling point 1", "Selling point 2"]
    assert len(feature_texts(card_at_level(ITEM, "L3"))) == 5
    assert usable_facts(card_at_level(ITEM, "L3")) == usable_facts(card_from_item(ITEM))


def test_level_0_keeps_name_category_and_one_spec():
    card = card_at_level(ITEM, "L0")
    assert usable_facts(card) == {"product_name": "Steel Bottle", "category": "Water Bottle", "dimensions": "7 x 7 x 25 cm"}
    no_dims = {**ITEM, "answer_key": {k: v for k, v in ITEM["answer_key"].items() if k != "dimensions"}}
    assert "material" in usable_facts(card_at_level(no_dims, "L0"))


def test_useful_fact_count_grows_with_the_level():
    assert [n_useful_facts(card_at_level(ITEM, lv)) for lv in ("L0", "L1", "L2", "L3")] == [2, 5, 7, 10]


def test_summary_compares_each_level_with_level_1():
    def cell(top3, errs=0):
        return {"n_facts": 5, "top3": top3, "per_model": {"mistral:7b": top3}, "must_fix": errs, "fact_errors": errs,
                "score": 90, "visible": {"share": 0.5}}
    rows = [{"item": f"i{k}", "levels": {"L1": cell(0.2), "L3": cell(0.5, 1)}} for k in range(4)]
    s = summarize(rows, ["L1", "L3"])
    assert s["L3"]["change_vs_L1"]["estimate"] == 0.3 and s["L3"]["fact_errors_vs_L1"] == 4
    assert "change_vs_L1" not in s["L1"]


def test_must_fix_listing_is_repaired_before_the_shoppers_see_it(monkeypatch):
    import asyncio
    from eval import exp_facts_curve as fc
    bad = {"must_fix": 2, "score": 5, "issues": [{"rule": "unsupported_number"}] * 2}
    good = {"must_fix": 0, "score": 100, "issues": []}

    async def gen(card, profile, seed=None):
        return {"title": "as generated"}

    async def review(fields, profile, card):
        return bad

    async def repair(card, profile, fields, report):
        return {"fields": {"title": "repaired"}, "report": good, "status": "fixed", "attempts": 1, "chosen_attempt": 1}

    monkeypatch.setattr(fc, "generate_listing", gen)
    monkeypatch.setattr(fc, "review_listing", review)
    monkeypatch.setattr(fc, "repair_listing", repair)
    monkeypatch.setattr(fc.optimize, "_fact_errors", lambda r: len(r["issues"]))
    card = card_at_level(ITEM, "L3")
    fields, report, as_generated, did = asyncio.run(fc.checked_listing(card, None, repair=True))
    assert fields == {"title": "repaired"} and report["must_fix"] == 0
    assert as_generated == {"must_fix": 2, "fact_errors": 2, "score": 5} and did["attempts"] == 1
    fields, report, _, did = asyncio.run(fc.checked_listing(card, None, repair=False))
    assert fields == {"title": "as generated"} and did is None


def _cell(top3, errs=0, mistral=None):
    return {"n_facts": 5, "n_facts_ui": 8, "top3": top3, "per_model": {"mistral:7b": top3 if mistral is None else mistral},
            "must_fix": errs, "fact_errors": errs, "score": 90, "visible": {"share": 0.5}}


def test_missing_top3_is_left_out_not_counted_as_zero():
    rows = [{"item": f"i{k}", "levels": {"L1": _cell(0.2), "L3": _cell(0.4)}} for k in range(3)]
    rows.append({"item": "bad", "levels": {"L1": _cell(0.2), "L3": _cell(None)}})
    s = summarize(rows, ["L1", "L3"])
    assert s["L3"]["top3_missing"] == 1 and s["L3"]["products_compared"] == 3
    assert abs(s["L3"]["change_vs_L1"]["estimate"] - 0.2) < 1e-9 and s["L3"]["n_facts_ui_mean"] == 8


def test_decision_uses_the_aggregate_retest_noise():
    rows = []
    for k in range(10):
        l1 = {**_cell(0.2), "retest_top3": 0.2 + (0.1 if k % 2 else -0.1)}     # noisy per product, 0 on average
        l3 = {**_cell(0.35), "retest_top3": 0.35}
        rows.append({"item": f"i{k}", "levels": {"L1": l1, "L3": l3}})
    d = summarize(rows, ["L1", "L3"])["decision"]
    assert d["criteria"]["larger_than_noise"] and d["verdict"] == "more facts help"
    assert d["per_product_reading"]["mean_abs_product_difference"] == 0.1
    rows[0]["levels"]["L3"]["fact_errors"] = 3
    assert summarize(rows, ["L1", "L3"])["decision"]["verdict"].startswith("adding facts did not")
