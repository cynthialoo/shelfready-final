"""11/25 supplementary methods: corrected front-loading, pointwise scoring, unit-aware visible facts,
restating bullets, human calibration helpers. No models needed (demo mode)."""
import asyncio

from backend.factcheck import check_fields
from backend.facts import FactCard, FactValue
from backend.platforms import load_profiles
from backend.shopper import evaluate_pointwise, frontload_semantic, humanize_quantity, visible_facts, visible_facts_v2
from eval.common import restating_bullets


def _card(**facts):
    card = FactCard()
    for k, v in facts.items():
        setattr(card, k, FactValue(value=v, source="seller", confirmed=True))
    return card


CLOCK = _card(product_name="Wall Clock", category="Wall Clock", dimensions="50.0 x 150.0 x 178.0 centimeters",
              weight="47000.00 grams", material="wood")
BULLETS = ["Silent sweep movement keeps the room quiet.", "Ideal for living rooms, kitchens, and offices.",
           "Runs on one AA battery.", "Wood frame with a matte finish.", "Easy to hang with the keyhole slot."]


def test_humanize_quantity_converts_and_leaves_the_rest_alone():
    assert humanize_quantity("47000.00 grams") == "103.6 lb (47 kg)"
    assert humanize_quantity("50.0 x 150.0 x 178.0 centimeters") == "50 x 150 x 178 cm (19.7 x 59.1 x 70.1 in)"
    assert humanize_quantity("24.0 x 24.0 x 32.0 inches") == "24 x 24 x 32 in (61 x 61 x 81.3 cm)"
    for same in ("Package: 10 x 10 cm", "about 3 feet", "", "Blue"):
        assert humanize_quantity(same) == same


def test_semantic_frontload_keeps_every_bullet_and_adds_specs_that_pass_the_fact_check():
    prof = load_profiles()["amazon"]
    fields = {"title": "Wall Clock", "item_highlights": "", "bullets": list(BULLETS), "description": "A wall clock."}
    info = {}
    out = asyncio.run(frontload_semantic(fields, CLOCK, prof, ["Which clock runs on a regular AA battery?"], info))
    assert len(out["bullets"]) == len(BULLETS)
    assert any(b.startswith("Ideal for living rooms, kitchens, and offices") for b in out["bullets"])   # not dropped
    assert out["bullets"][0].startswith("Runs on one AA battery")                 # closest to the question first
    placed = out["item_highlights"] + " " + out["bullets"][0]
    assert info["spec_placed"] in ("item_highlights", "bullets[1]") and "cm (" in placed
    assert len(out["item_highlights"]) <= 125 and all(len(b) <= 200 for b in out["bullets"])
    assert fields["bullets"] == BULLETS                                           # the input is not changed
    assert [i for i in check_fields(out, CLOCK) if i["level"] == "hard"] == [i for i in check_fields(fields, CLOCK)
                                                                             if i["level"] == "hard"]


def test_visible_facts_v2_accepts_other_units_and_spellings():
    fields = {"title": "Wall Clock, wood, 50 x 150 x 178 cm, 47 kg"}
    assert set(visible_facts(fields, CLOCK)["seen"]) == {"product_name", "material"}
    assert set(visible_facts_v2(fields, CLOCK)["seen"]) == {"product_name", "material", "dimensions", "weight"}
    assert "dimensions" not in visible_facts_v2({"title": "Wall Clock, 50 x 150 x 178 in"}, CLOCK)["seen"]


def test_pointwise_scores_are_in_range_and_repeat_with_the_same_seeds():
    frozen = {"questions": {"final": [{"question": "Which clock runs on a regular AA battery?"}]},
              "candidates": [{"asin": f"A{i}", "brand": None, "text": t} for i, t in enumerate(
                  ["A quiet wall clock that runs on one AA battery.", "A steel skillet for induction hobs.",
                   "Round kitchen clock, battery not included."])]}
    fields = {"title": "Wall Clock", "bullets": BULLETS}
    run = lambda **kw: asyncio.run(evaluate_pointwise(fields, CLOCK, frozen, "final", ["m1"], **kw))
    a, b, c = run(), run(), run(seed_salt="retest")
    assert a == b and 0 <= a["percentile"] <= 1 and 0 <= a["p_top3"] <= 1 and a["trials"] == 1
    assert c["trials"] == 1 and a["per_model"]["m1"] == a["percentile"]


def test_restating_bullets_are_recorded_not_removed():
    item = {"answer_key": {"dimensions": "50.0 x 150.0 x 178.0 centimeters", "color": "Black"},
            "real_listing": {"bullets": ["Product Colour: Pine", "Product Size: H 178 x W 150 x D 50 cm Approx.",
                                         "Wipe with a dry cloth", "Three doors with metal handles"]}}
    assert restating_bullets(item, "L1") == [] and len(restating_bullets(item, "L2")) == 2
    assert restating_bullets(item, "L3") == item["real_listing"]["bullets"][:2]
    from eval.common import card_at_level
    from backend.facts import feature_texts
    item["answer_key"]["product_name"] = "Wardrobe"
    assert feature_texts(card_at_level(item, "L3")) == item["real_listing"]["bullets"]


def test_calibration_majority_and_overlap():
    from eval.human.shopper_calibration import majority, overlap
    picks = {"rater1": ["A", "B", "C"], "rater2": ["A", "B", "D"], "rater3": ["B", "C", "E"]}
    assert majority(picks) == ["B", "A", "C"]
    assert overlap(["A", "B", "C"], ["B", "C", "E"]) == 2 / 3


def test_compare_runs_pairs_products_and_flags_the_rare_fact_share():
    from eval.compare_runs import compare
    def row(item, sim, rare):
        v = {"mean_sim": sim, "centered_sim": sim - 0.7, "jaccard3_mean": 0, "jaccard3_max": 0, "shared_3gram_share": 0,
             "generic_share": 0, "rare_visible_share": rare, "new_unsupported": 0}
        return {"item": item, "variants": {"base": v, "u0": v}}
    a = [row(f"i{k}", 0.75 + k / 100, 0.4) for k in range(5)]
    b = [row(f"i{k}", 0.74 + k / 100, 0.6) for k in range(5)] + [row("extra", 0.9, 0.9)]
    out = compare(a, b)
    assert out["products"] == 5 and out["only_in_b"] == ["extra"]
    assert abs(out["base"]["mean_sim"]["estimate"] + 0.01) < 1e-9
    assert "rare_visible_share" not in out["base"] and out["base"]["not_comparable"]["rare_visible_share"]["b_mean"] == 0.6
