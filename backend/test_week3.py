"""Week 2-3 features: persistence and versions, fact checks, context rules, repair, images, the two
optimization features, export. Demo mode; no real model calls."""
import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient

from backend import config, jobs
from backend.checks import check_compliance
from backend.factcheck import check_fields, consistency, fact_refs, quantities
from backend.facts import FactCard, clean_value, identity_problems, parse_specs_detailed, usable_facts
from backend.main import app
from backend.platforms import load_profiles
from backend.review import rank_key, review_sync

client = TestClient(app)
P = load_profiles()


def full_card(**changes) -> FactCard:
    d = json.load(open("backend/demo_data/demo_fact_card.json"))
    for v in d.values():
        if isinstance(v, dict) and v.get("value"):
            v["confirmed"] = True
    for f in d["key_features"]:
        f["confirmed"] = True
    d.update(changes)
    return FactCard(**d)


def new_product(confirm_all=True):
    r = client.post("/products", data={"description": "40 oz, 4 x 4 x 12 in, 1.2 lb", "brand": "DemoBrand"})
    assert r.status_code == 200
    pid, facts = r.json()["product_id"], r.json()["facts"]
    if confirm_all:
        facts = full_card().model_dump()
        assert client.put(f"/products/{pid}/facts", json=facts).status_code == 200
    return pid


# ---------- facts ----------

@pytest.mark.parametrize("raw,expected", [("Unknown", None), (" n/a ", None), ("TBD", None), ("XTBD7", "XTBD7"),
                                          ("in/around", "in/around"), ("", None)])
def test_placeholders_become_empty(raw, expected):
    assert clean_value(raw) == expected


@pytest.mark.parametrize("text,specs", [
    ("12 oz capacity", {"capacity": "12 oz"}),
    ("holds 12 oz", {"capacity": "12 oz"}),
    ("net weight 12 oz", {"weight": "12 oz"}),
    ("12 fl. oz", {"capacity": "12 fl. oz"}),
    ("12 fl oz", {"capacity": "12 fl oz"}),
])
def test_ounce_context(text, specs):
    assert parse_specs_detailed(text)[0] == specs


def test_bare_ounce_is_flagged_as_ambiguous():
    specs, notes = parse_specs_detailed("12 oz")
    assert specs == {"weight": "12 oz"} and "weight" in notes


def test_only_confirmed_facts_are_usable():
    card = FactCard(**json.load(open("backend/demo_data/demo_fact_card.json")))
    assert "material" not in usable_facts(card)          # read from the photo, not confirmed
    assert "capacity" not in usable_facts(card)
    assert "Fits most car cup holders" not in [f.text for f in card.key_features if f.confirmed]


def test_brand_alone_is_not_enough_to_write():
    card = FactCard(brand={"value": "Acme", "source": "seller", "confirmed": True},
                    key_features=[{"text": "wooden frame", "source": "photo", "confirmed": False}])
    assert len(identity_problems(card)) == 2


# ---------- fact checks ----------

def test_numbers_are_compared_with_unit_conversion():
    card = full_card()
    ok = check_fields({"description": "Holds 40 oz (1.18 l). Measures 10.2 x 10.2 x 30.5 cm."}, card)
    assert [i for i in ok if i["rule"] in ("fact_conflict", "unsupported_number")] == []
    bad = check_fields({"description": "Holds 30 oz."}, card)
    assert bad[0]["rule"] == "fact_conflict"


def test_unsupported_claims_and_conflicts():
    card = full_card()
    issues = check_fields({"bullets": ["BPA-free lid", "Keeps drinks cold for 24 hours", "Made of glass",
                                       "Comes in navy blue", "Durable build", "2 pack"]}, card)
    rules = [i["rule"] for i in issues]
    assert rules.count("unsupported_claim") == 2 and "fact_conflict" in rules and "subjective" in rules
    assert "unsupported_number" in rules           # "2 pack"


def test_unconfirmed_facts_do_not_count_as_evidence():
    card = FactCard(product_name={"value": "Tumbler", "confirmed": True},
                    material={"value": "Stainless Steel", "source": "photo", "confirmed": False})
    issues = check_fields({"title": "Stainless steel tumbler"}, card)
    assert any(i["rule"] == "unsupported_attribute" for i in issues)


def test_fact_refs_are_computed_not_claimed():
    refs = fact_refs({"bullets": ["Sage green finish", "Holds 40 oz"]}, full_card())
    assert refs["bullets[1]"] == ["color"] and "capacity" in refs["bullets[2]"]


def test_platforms_that_agree_on_a_wrong_value_are_still_wrong():
    card = full_card()
    listings = {"amazon": {"title": "Tumbler 30 oz"}, "walmart": {"title": "Tumbler 30 oz"}}
    assert consistency(listings) == []                                   # they agree with each other...
    assert check_fields(listings["amazon"], card)[0]["rule"] == "fact_conflict"    # ...but not with the facts
    assert consistency({"amazon": {"t": "Tumbler 40 oz"}, "walmart": {"t": "Tumbler 30 oz"}})


def test_word_in_is_not_a_unit():
    assert quantities("Fits in the car. 12 in tall") == [q for q in quantities("12 in tall")]


# ---------- context rules ----------

def test_brand_with_special_characters_and_model_numbers_are_not_flagged():
    ctx = {"brand": "Yahoo!", "model": "Style #1042"}
    r = check_compliance({"title": "Yahoo! Style #1042 Mug, Blue"}, P["amazon"], ctx)
    assert not [i for i in r["issues"] if i["field"] == "title"]
    r = check_compliance({"title": "Mug! #1 Mug"}, P["amazon"], ctx)
    assert {"banned_chars", "ranking_claim"} <= {i["rule"] for i in r["issues"]}


@pytest.mark.parametrize("title,flag", [("Paper Cup, White Paper Cup", True), ("Rivet Red Rug", False),
                                        ("ACME BIG STRONG STEEL MUG", True), ("Bottle 2000 ml", False),
                                        ("Planner 2025 Edition", True)])
def test_walmart_title_context_rules(title, flag):
    r = check_compliance({"title": title}, P["walmart"], {"brand": "Rivet"})
    assert bool([i for i in r["issues"] if i["field"] == "title"]) is flag


# ---------- repair ----------

def test_rank_prefers_clean_candidate_over_high_score():
    hard = {"issues": [{"level": "hard", "rule": "max_chars"}], "score": 85}
    soft = {"issues": [{"level": "soft", "rule": "min_words"}] * 4, "score": 80}
    assert rank_key(soft) < rank_key(hard)


def test_repair_triggered_by_must_fix_even_with_high_score():
    pid = new_product()
    r = client.post("/listing", json={"product_id": pid, "platforms": ["amazon"]})
    assert r.status_code == 200
    bad = dict(r.json()["amazon"]["fields"])
    bad["bullets"] = bad["bullets"][:4] + ["BPA-free and dishwasher safe"]
    saved = client.put(f"/listings/{pid}/amazon", json={"fields": bad}).json()
    assert saved["check"]["must_fix"] >= 1
    fixed = client.post("/repair", json={"product_id": pid, "platform": "amazon"}).json()
    assert fixed["repair"]["status"] == "passed" and fixed["check"]["must_fix"] == 0
    assert 1 <= fixed["repair"]["attempts"] <= config.MAX_REPAIRS
    assert fixed["version"] == saved["version"] + 1


# ---------- persistence and versions ----------

def test_edit_save_check_export_use_one_version():
    pid = new_product()
    out = client.post("/listing", json={"product_id": pid, "platforms": ["amazon", "walmart"]}).json()
    fields = dict(out["amazon"]["fields"])
    fields["title"] = "DemoBrand Tumbler, Sage Green, 40 oz"
    saved = client.put(f"/listings/{pid}/amazon", json={"fields": fields}).json()
    assert saved["source"] == "edit" and not saved["stale"]
    text = client.get(f"/export/{pid}").text
    assert "DemoBrand Tumbler, Sage Green, 40 oz" in text
    hist = client.get(f"/listings/{pid}/amazon/history").json()
    assert [h["source"] for h in hist][-1] == "edit"
    # changing the fact card makes the saved version stale
    card = client.get(f"/products/{pid}").json()["facts"]
    card["color"]["value"] = "Navy"
    assert client.put(f"/products/{pid}/facts", json=card).json()["stale_listings"]
    assert client.get(f"/products/{pid}").json()["listings"]["amazon"]["stale"]
    assert "stale" in client.get(f"/export/{pid}").text


def test_restart_keeps_products(monkeypatch):
    pid = new_product()
    from backend import store
    monkeypatch.setattr(store, "_CONN", None)          # simulate a new process
    assert client.get(f"/products/{pid}").status_code == 200


def test_export_route_keeps_product_and_format_separate():
    pid = new_product()
    client.post("/listing", json={"product_id": pid, "platforms": ["amazon", "custom_shop"]})
    assert client.get(f"/export/{pid}?format=csv").text.startswith("platform,field")
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/export/{pid}?format=zip").content))
    names = z.namelist()
    assert {"listings.txt", "listings.csv", "check_report.md", "manifest.json"} <= set(names)
    assert "custom_shop/product.jsonld" in names and "custom_shop/product.html" in names
    ld = client.get(f"/export/{pid}?format=jsonld").json()
    assert "offers" not in ld["jsonld"] and ld["validation"]["rich_result_eligible"] is False
    assert client.get("/export/nope?format=zip").status_code == 404


def test_listing_refuses_without_enough_confirmed_facts():
    r = client.post("/products", data={"brand": "Acme"})
    pid = r.json()["product_id"]
    card = FactCard()
    card.brand = FactCard(**r.json()["facts"]).brand
    client.put(f"/products/{pid}/facts", json=card.model_dump())
    assert client.post("/listing", json={"product_id": pid, "platforms": ["amazon"]}).status_code == 422


# ---------- custom platforms ----------

def test_custom_platform_round_trip():
    body = {"id": "my_etsy", "name": "My Etsy", "fields": [
        {"key": "title", "label": "Title", "required": True, "max_chars": 140, "level": "hard"},
        {"key": "tags", "label": "Tags", "kind": "list", "target_count": 13, "max_count": 13, "max_chars_each": 20}],
        "main_image": {"background": "#FFFFFF", "min_long_edge": 635}, "tone": "Handmade, warm"}
    assert client.post("/platforms/custom", json=body).status_code == 200
    assert "my_etsy" in [p["id"] for p in client.get("/platforms").json()]
    pid = new_product()
    out = client.post("/listing", json={"product_id": pid, "platforms": ["my_etsy"]}).json()
    assert len(out["my_etsy"]["fields"]["title"]) <= 140
    assert client.post("/platforms/custom", json={**body, "id": "amazon"}).status_code == 400
    bad = {**body, "fields": [{"key": "x", "label": "X", "min_count": 5, "max_count": 2, "kind": "list"}]}
    assert client.post("/platforms/custom", json=bad).status_code == 422
    assert client.delete("/platforms/custom/my_etsy").status_code == 200


# ---------- images ----------

def test_main_images_meet_platform_rules():
    pid = new_product()
    out = client.post("/main-image", json={"product_id": pid, "platforms": ["amazon", "walmart"]}).json()
    by = {i["platform"]: i for i in out}
    assert by["amazon"]["meta"]["check"]["metrics"]["background_match"] == 1.0
    assert by["amazon"]["meta"]["check"]["metrics"]["fill_ratio"] >= 0.85
    assert by["walmart"]["meta"]["check"]["metrics"]["width"] == by["walmart"]["meta"]["check"]["metrics"]["height"]
    assert client.get(by["amazon"]["url"]).status_code == 200


def test_scene_job_and_fidelity():
    pid = new_product()
    job = client.post("/scene-image", json={"product_id": pid, "methods": ["paste", "img2img"], "count": 1}).json()
    done = jobs.wait(job["job_id"], 60)
    assert done["status"] == "done", done["error"]
    imgs = {i["method"]: i for i in done["result"]["images"]}
    assert imgs["paste"]["meta"]["fidelity"]["passed"] and imgs["paste"]["meta"]["placeholder"]
    assert not imgs["img2img"]["meta"]["fidelity"]["passed"]
    again = client.post("/check/fidelity", json={"product_id": pid, "image_id": imgs["paste"]["id"]}).json()
    assert again["passed"]


# ---------- optimization ----------

def test_shopper_holdout_model_is_reserved_for_final():
    from backend import shopper
    import asyncio
    card = full_card()
    frozen = shopper.setup(card)
    assert frozen["questions"]["final"] and frozen["questions"]["dev"]
    assert not set(q["question"] for q in frozen["questions"]["final"]) & set(q["question"] for q in frozen["questions"]["dev"])
    with pytest.raises(ValueError):
        asyncio.run(shopper.evaluate({"title": "x"}, card, frozen, models=[config.SHOPPER_HOLDOUT_MODEL]))


def test_shopper_adds_only_confirmed_missing_facts():
    pid = new_product()
    client.post("/listing", json={"product_id": pid, "platforms": ["amazon"]})
    thin = {"title": "DemoBrand Tumbler", "item_highlights": "", "description": "A tumbler.",
            "bullets": ["Sage green", "Tapered cylinder with handle", "Solid matte finish", "DB-40", "Comfort-grip handle"]}
    client.put(f"/listings/{pid}/amazon", json={"fields": thin})
    r = client.post("/optimize", json={"product_id": pid, "platform": "amazon", "mode": "shopper", "apply": True,
                                       "quick": False}).json()
    stage = r["stages"][0]
    assert stage["diagnosis"]["missing"] and stage["new_unsupported"] == 0 and stage["synthetic"]
    assert stage["before"]["shuffles"] == 3 and stage["before"]["candidates"] == 10 and not r["quick"]
    assert r["check"]["must_fix"] == 0


def test_uniqueness_measures_mean_similarity_and_keeps_basic_facts():
    pid = new_product()
    client.post("/listing", json={"product_id": pid, "platforms": ["amazon"]})
    r = client.post("/optimize", json={"product_id": pid, "platform": "amazon", "mode": "uniqueness"}).json()
    st = r["stages"][0]
    assert st["before"]["competitors"] == 20 and st["before"]["similarity"]["mean"] is not None
    assert st["retention"]["lost"] == []
    assert all(a["wording"] in ("less often mentioned by similar listings", "common among similar listings")
               for a in st["before"]["attributes"]["attributes"])


def test_both_runs_shopper_then_uniqueness_and_background_job():
    pid = new_product()
    client.post("/listing", json={"product_id": pid, "platforms": ["walmart"]})
    j = client.post("/optimize", json={"product_id": pid, "platform": "walmart", "mode": "both",
                                       "background": True}).json()
    done = jobs.wait(j["job_id"], 60)
    assert done["status"] == "done", done["error"]
    assert [s["stage"] for s in done["result"]["stages"]] == ["ai_shopper", "uniqueness"]


def test_pipeline_end_to_end():
    pid = new_product()
    out = client.post("/pipeline", json={"product_id": pid, "platforms": ["amazon", "walmart", "custom_shop"]}).json()
    assert set(out["listings"]) == {"amazon", "walmart", "custom_shop"}
    assert len(out["main_images"]) == 3
    for item in out["listings"].values():
        assert item["check"]["must_fix"] == 0, item["check"]["issues"]


# ---------- repair: early stop ----------

def _report(n_hard: int) -> dict:
    issues = [{"field": "title", "level": "hard", "rule": "max_chars", "message": f"problem {i}"} for i in range(n_hard)]
    return {"issues": issues, "score": 100 - 15 * n_hard, "must_fix": n_hard}


def _run_repair(monkeypatch, reports: list[int]):
    import asyncio

    from backend import repair

    calls = []

    async def fake_regenerate(card, profile, current, problems, attempt, stats=None, extra_instructions=""):
        calls.append(attempt)
        return dict(current)

    async def fake_review(fields, profile, card, use_judge=True):
        return _report(reports[len(calls) - 1])

    monkeypatch.setattr(repair, "regenerate_fields", fake_regenerate)
    monkeypatch.setattr(repair, "review_listing", fake_review)
    profile = load_profiles()["amazon"]
    out = asyncio.run(repair.repair_listing(FactCard(), profile, {"title": "x"}, _report(2), max_repairs=3))
    return out, calls


def test_repair_stops_early_when_problems_do_not_drop(monkeypatch):
    out, calls = _run_repair(monkeypatch, [2, 2, 2])      # round 1 fixes nothing
    assert calls == [1] and out["attempts"] == 1
    assert out["stopped_early"] is True and out["status"] == "needs_review"


def test_repair_keeps_going_while_problems_drop(monkeypatch):
    out, calls = _run_repair(monkeypatch, [1, 0, 0])      # 2 -> 1 -> 0
    assert calls == [1, 2] and out["stopped_early"] is False
    assert out["status"] == "passed" and out["chosen_attempt"] == 2


# ---------- fact card: retry once when the photo gave nothing ----------

def _extract_with(monkeypatch, answers: list[dict]):
    import asyncio

    from backend import facts

    systems = []

    async def fake_chat_json(model, system, user, schema, images=None, **kw):
        systems.append(system)
        return answers[len(systems) - 1]

    monkeypatch.setattr(config, "MODE", "local")
    monkeypatch.setattr(facts, "chat_json", fake_chat_json)
    card = asyncio.run(facts.extract_fact_card([b"photo"], "", "Acme", ""))
    return card, systems


def test_empty_photo_answer_is_retried_once_with_a_short_prompt(monkeypatch):
    from backend.facts import VISION_RETRY_SYSTEM
    empty = {"product_name": "", "color": "Unknown", "material": "N/A", "key_features": []}
    card, systems = _extract_with(monkeypatch, [empty, {"product_name": "Wall mirror", "color": "Brass", "material": ""}])
    assert len(systems) == 2 and systems[1] == VISION_RETRY_SYSTEM
    assert card.product_name.value == "Wall mirror" and card.color.value == "Brass"
    assert card.color.confirmed is False                  # read by the model: still needs the seller's confirmation


def test_no_retry_when_the_first_answer_has_photo_facts(monkeypatch):
    card, systems = _extract_with(monkeypatch, [{"product_name": "Paper cup", "color": "White", "key_features": []}])
    assert len(systems) == 1 and card.product_name.value == "Paper cup"


@pytest.mark.parametrize("text", ["Holds 40 ounces of coffee.", "Holds 40 ounce of coffee.", "Holds 40 oz of coffee."])
def test_spelled_out_ounces_match_a_confirmed_capacity(text):
    # "ounce(s)" is as ambiguous as "oz": it may be the capacity, so a matching capacity is not an issue
    assert check_fields({"description": text}, full_card()) == []


def test_spelled_out_ounces_that_match_nothing_are_still_flagged():
    issues = check_fields({"description": "Holds 30 ounces of coffee."}, full_card())
    assert [i["rule"] for i in issues] == ["fact_conflict"]


def _judge_issue(n):
    return {"field": "bullets", "item": n, "where": f"bullets[{n}]", "level": "soft", "rule": "judge_unsupported",
            "category": "fact", "message": f"judge finding {n}", "evidence": None}


def test_judge_findings_cost_at_most_the_cap_and_are_not_must_fix():
    from backend.review import summarize
    compliance = {"issues": [], "profile_version": "test"}
    rep = summarize(compliance, [_judge_issue(n) for n in range(1, 5)], {})
    assert rep["score"] == 100 - config.JUDGE_PENALTY_CAP     # 4 findings x 5 points, capped at 10
    assert rep["must_fix"] == 0 and rep["status"] == "yellow"
    rule_issue = {"field": "bullets", "item": 1, "level": "soft", "rule": "soft_rule", "message": "m"}
    rep2 = summarize({"issues": [rule_issue], "profile_version": "test"}, [_judge_issue(1), _judge_issue(2)], {})
    assert rep2["score"] == 100 - 5 - 10                       # rule issues are not part of the cap


def test_judge_findings_are_never_sent_to_repair():
    from backend.repair import problems_by_field
    report = {"issues": [_judge_issue(1)]}
    assert problems_by_field(report, P["amazon"], include_soft=True) == {}


def test_web_optimize_defaults_to_a_quick_estimate_with_progress():
    pid = new_product()
    client.post("/listing", json={"product_id": pid, "platforms": ["amazon"]})
    job = client.post("/optimize", json={"product_id": pid, "platform": "amazon", "mode": "shopper",
                                         "background": True}).json()
    done = jobs.wait(job["job_id"])
    assert done["status"] == "done"
    r = done["result"]
    before = r["stages"][0]["before"]
    assert r["quick"] and r["stages"][0]["quick"]
    assert before["shuffles"] == config.QUICK_SHOPPER_SHUFFLES
    assert len(before["questions"]) <= config.QUICK_SHOPPER_QUESTIONS
    assert "questions" in client.get(f"/jobs/{job['job_id']}").json()["progress"]


def test_final_split_always_runs_the_full_simulation():
    pid = new_product()
    client.post("/listing", json={"product_id": pid, "platforms": ["amazon"]})
    r = client.post("/optimize", json={"product_id": pid, "platform": "amazon", "mode": "shopper",
                                       "split": "final", "quick": True}).json()
    assert not r["quick"] and r["stages"][0]["before"]["shuffles"] == config.SHOPPER_SHUFFLES


def _walmart_short_description_issue(card):
    rep = review_sync({"description": "A sage green tumbler with a handle."}, P["walmart"], card)
    return next(i for i in rep["issues"] if i["rule"] == "min_words")


def test_short_walmart_description_with_enough_facts_asks_to_expand_each_fact():
    issue = _walmart_short_description_issue(full_card())          # 17 confirmed facts
    assert issue["cause"] == "short_copy" and "Expand" in issue["message"]
    from backend.repair import problems_by_field
    assert "description" in problems_by_field({"issues": [issue]}, P["walmart"])


def test_short_walmart_description_with_too_few_facts_asks_the_seller_and_skips_repair():
    card = full_card()
    keep = {"product_name", "brand", "color"}
    for key, fact in usable_facts(card).items():
        if key not in keep:
            getattr(card, key).confirmed = False
    for f in card.key_features:
        f.confirmed = False
    issue = _walmart_short_description_issue(card)
    assert issue["cause"] == "too_few_facts" and "Add and confirm more facts" in issue["message"]
    from backend.repair import problems_by_field
    assert problems_by_field({"issues": [issue]}, P["walmart"]) == {}


def test_image_count_note_updates_after_scene_images():
    from backend.images import with_image_count
    from backend.platforms import load_profiles
    rule = load_profiles()["walmart"].main_image
    check = {"status": "yellow", "issues": [{"field": "main_image", "level": "soft", "rule": "image_count",
                                             "message": "1 image(s); 4 or more are recommended"}]}
    if rule.recommended_images:
        assert with_image_count(check, rule, rule.recommended_images)["status"] == "green"
        assert "3 image(s)" in with_image_count(check, rule, 3)["issues"][0]["message"] or rule.recommended_images <= 3


def test_frontload_only_reorders_and_adds_a_spec_bullet_from_the_card():
    from backend.facts import FactCard, FactValue
    from backend.platforms import load_profiles
    from backend.shopper import frontload
    card = FactCard()
    for k, v in {"product_name": "Wall Mirror", "dimensions": "24 x 36 in", "material": "glass", "color": "brass"}.items():
        setattr(card, k, FactValue(value=v, source="seller", confirmed=True))
    prof = load_profiles()["amazon"]
    fields = {"title": "Wall Mirror, Brass", "bullets": ["Brass frame looks warm.", "Hang it in a hallway or bedroom.",
                                                         "Easy to wipe clean."]}
    out = frontload(fields, card, prof, ["Which mirror suits a small bedroom?"])
    assert out["bullets"][0].startswith("Size: 24 x 36 in") and "Material: glass" in out["bullets"][0]
    assert set(out["bullets"][1:]) == set(fields["bullets"])          # nothing reworded
    assert out["bullets"][1] == "Hang it in a hallway or bedroom."    # most relevant to the question first


def test_confirm_endpoint_confirms_filled_facts_and_demo_walmart_then_passes():
    pid = client.post("/products", data={"brand": "DemoBrand"}).json()["product_id"]
    partial = client.post(f"/products/{pid}/facts/confirm", params={"keys": ["material"]}).json()
    assert "material" not in partial["unconfirmed"] and "capacity" in partial["unconfirmed"]
    full = client.post(f"/products/{pid}/facts/confirm").json()
    assert full["unconfirmed"] == [] and all(f["confirmed"] for f in full["facts"]["key_features"])
    out = client.post("/pipeline", json={"product_id": pid, "platforms": ["walmart"]}).json()
    assert out["listings"]["walmart"]["check"]["score"] == 100


# ---------- 2026-11-25: sample source in demo mode, fact-card completeness hint ----------

def test_demo_card_tags_sample_values_not_seller():
    """Demo mode: values of the built-in sample product are tagged "sample"; only what was typed is "seller"."""
    import asyncio
    from backend.facts import extract_fact_card
    card = asyncio.run(extract_fact_card([], "Wall mirror, 24 x 36 in", "Acme", ""))
    assert card.brand.source == "seller" and card.brand.value == "Acme"
    assert card.dimensions.source == "seller" and "24" in card.dimensions.value
    assert card.model.source == "sample" and card.capacity.source == "sample" and card.weight.source == "sample"


def test_completeness_counts_confirmed_facts_and_platform_needs():
    from backend.facts import FactCard, FactValue, FeatureItem
    from backend.platforms import load_profiles
    from backend.review import completeness
    profiles = load_profiles()
    assert profiles["walmart"].facts_recommended() == 8 and profiles["amazon"].facts_recommended() is None
    assert profiles["walmart"].summary()["facts_recommended"] == 8
    card = FactCard(product_name=FactValue(value="Mirror", source="seller", confirmed=True),
                    color=FactValue(value="Gold", source="photo", confirmed=False),
                    key_features=[FeatureItem(text="Brass trim"), FeatureItem(text="Hangs both ways", confirmed=False)])
    c = completeness(card, profiles)
    assert c["confirmed"] == 2                       # unconfirmed color and feature do not count
    assert c["recommended"] == {"walmart": 8}


def test_pipeline_keeps_the_copy_when_the_main_image_fails(monkeypatch):
    import backend.main as m
    pid = client.post("/products", data={"brand": "DemoBrand"}).json()["product_id"]
    client.post(f"/products/{pid}/facts/confirm")
    def boom(req):
        raise m.HTTPException(422, "No product found in the photo (the segmentation mask is empty).")
    monkeypatch.setattr(m, "main_image", boom)
    r = client.post("/pipeline", json={"product_id": pid, "platforms": ["amazon"]})
    assert r.status_code == 200 and r.json()["listings"]["amazon"]["check"]["score"] == 100
    assert "segmentation mask is empty" in r.json()["main_images_error"]
