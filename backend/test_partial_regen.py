"""Second round after the seller ticks what to keep: only unapproved items are rewritten; approved text never
changes. Fake model; no real calls."""
import asyncio

from backend import config, generate
from backend.generate import merge_kept, regenerate_unapproved
from backend.test_week3 import P, client, full_card, new_product

CURRENT = {"title": "Old title", "bullets": ["Keep me A", "Reject me B", "Keep me C", "Reject me D"],
           "description": "Old description"}


def test_merge_keeps_approved_items_in_place_and_skips_repeats():
    new = {"bullets": ["Keep me A", "Fresh one", "Reject me D", "Fresh two", "Fresh three"], "description": "New"}
    out = merge_kept(CURRENT, new, {"bullets": {0, 2}, "description": False})
    assert out["bullets"] == ["Keep me A", "Fresh one", "Keep me C", "Fresh two"]
    assert out["description"] == "New" and out["title"] == "Old title"


def test_a_rejected_item_without_a_fresh_replacement_keeps_its_old_text():
    out = merge_kept(CURRENT, {"bullets": ["Fresh one"]}, {"bullets": {0, 2}})
    assert out["bullets"] == ["Keep me A", "Fresh one", "Keep me C", "Reject me D"]


def test_only_unapproved_items_go_to_the_model(monkeypatch):
    seen = {}

    async def fake(model, system, user, schema, **kw):
        seen["user"], seen["schema"] = user, schema
        return {"bullets": ["Keep me A", "New bullet one", "Keep me C", "New bullet two"]}
    monkeypatch.setattr(config, "MODE", "local")
    monkeypatch.setattr(generate, "chat_json", fake)
    out = asyncio.run(regenerate_unapproved(full_card(), P["amazon"], CURRENT,
                                            {"bullets": [0, 2], "title": True}))
    assert out["bullets"] == ["Keep me A", "New bullet one", "Keep me C", "New bullet two"]
    assert out["title"] == "Old title" and out["description"] == "Old description"
    assert "x Reject me B" in seen["user"] and "- Keep me A" in seen["user"]
    assert set(seen["schema"]["properties"]) == {"bullets"}              # approved title is not even asked for


def test_nothing_to_do_when_everything_is_approved(monkeypatch):
    async def boom(*a, **k):
        raise AssertionError("no model call expected")
    monkeypatch.setattr(config, "MODE", "local")
    monkeypatch.setattr(generate, "chat_json", boom)
    out = asyncio.run(regenerate_unapproved(full_card(), P["amazon"], CURRENT, {"bullets": [0, 1, 2, 3]}))
    assert out == CURRENT


def test_endpoint_saves_a_new_version_and_never_changes_approved_items():
    pid = new_product()
    first = client.post("/listing", json={"product_id": pid, "platforms": ["amazon"]}).json()["amazon"]
    bullets = first["fields"]["bullets"]
    r = client.post(f"/listings/{pid}/amazon/regenerate-unapproved", json={"keep": {"bullets": [0, 1]}})
    assert r.status_code == 200
    view = r.json()
    assert view["version"] == first["version"] + 1 and view["source"] == "regenerate_partial"
    assert view["fields"]["bullets"][:2] == bullets[:2] and view["partial"]["kept"] == 2
    bad = client.post(f"/listings/{pid}/amazon/regenerate-unapproved", json={"keep": {"nope": [0]}})
    assert bad.status_code == 422


def test_auto_repair_never_changes_approved_items(monkeypatch):
    from backend import repair as repair_mod
    from backend.repair import repair_listing, restore_kept
    assert restore_kept(CURRENT, {**CURRENT, "bullets": ["X", "Y", "Z", "W"], "title": "New"},
                        {"bullets": [0, 2], "title": True}) == {**CURRENT, "bullets": ["Keep me A", "Y", "Keep me C", "W"]}

    async def rewrite_everything(card, profile, fields, problems, attempt, stats=None):
        return {**fields, "bullets": [f"rewritten {i}" for i, _ in enumerate(fields["bullets"])]}
    monkeypatch.setattr(repair_mod, "regenerate_fields", rewrite_everything)
    fields = {"bullets": ["Keep me A", "has a problem", "Keep me C", "fine"]}
    issue = {"field": "bullets", "item": 2, "where": "bullets[2]", "level": "hard", "rule": "banned_word",
             "category": "compliance", "message": "bad word", "evidence": None}
    report = {"issues": [issue], "must_fix": 1, "score": 90, "status": "red"}
    out = asyncio.run(repair_listing(full_card(), P["amazon"], fields, report, max_repairs=1, use_judge=False,
                                     keep={"bullets": [0, 2]}))
    last = out["rounds"][-1]["fields"]["bullets"]
    assert last[0] == "Keep me A" and last[2] == "Keep me C" and last[1] == "rewritten 1"


def test_short_walmart_description_gets_a_dedicated_expansion(monkeypatch):
    from backend.generate import expand_short_fields
    long_text = " ".join(["Plain honest sentence about the confirmed tumbler facts."] * 22)
    calls = []

    async def fake(model, system, user, schema, **kw):
        calls.append(user)
        return {"text": long_text}
    monkeypatch.setattr(config, "MODE", "local")
    monkeypatch.setattr(generate, "chat_json", fake)
    fields = {"description": "Short text."}
    assert asyncio.run(expand_short_fields(full_card(), P["walmart"], fields)) == ["description"]
    assert fields["description"] == long_text and len(calls) == 1
    assert "at least 150" in calls[0] and "no new numbers" in calls[0]
    fields = {"description": long_text}
    assert asyncio.run(expand_short_fields(full_card(), P["walmart"], fields)) == []      # already long enough


def test_expansion_falls_back_to_one_paragraph_per_section(monkeypatch):
    from backend.generate import expand_short_fields
    para = " ".join(["word"] * 45)

    async def fake(model, system, user, schema, **kw):
        return {"text": "Still short." if "ONE flowing paragraph" in user else para}
    monkeypatch.setattr(config, "MODE", "local")
    monkeypatch.setattr(generate, "chat_json", fake)
    fields = {"description": "Short text."}
    assert asyncio.run(expand_short_fields(full_card(), P["walmart"], fields)) == ["description"]
    assert "\n" not in fields["description"] and len(fields["description"].split()) >= 150


def test_a_broken_model_answer_during_expansion_keeps_the_listing(monkeypatch):
    from backend.generate import expand_short_fields
    from backend.llm import LLMError

    async def broken(*a, **k):
        raise LLMError("did not return valid JSON")
    monkeypatch.setattr(config, "MODE", "local")
    monkeypatch.setattr(generate, "chat_json", broken)
    fields = {"description": "Short text."}
    assert asyncio.run(expand_short_fields(full_card(), P["walmart"], fields)) == []
    assert fields["description"] == "Short text."


def test_a_description_just_under_the_minimum_is_topped_up(monkeypatch):
    from backend.generate import expand_short_fields, _words
    calls = []

    async def fake(model, system, user, schema, **k):
        calls.append(user)
        if "more sentences" in user:
            return {"text": f"Use {len(calls)} suits everyday life at home. " * 6}
        if "Facts for this paragraph" in user:
            return {"text": "part " * 20}         # the section fallback stays short too
        return {"text": "word " * 130}           # every rewrite stays about 20 words short
    monkeypatch.setattr(config, "MODE", "local")
    monkeypatch.setattr(generate, "chat_json", fake)
    fields = {"description": "Short text."}
    assert asyncio.run(expand_short_fields(full_card(), P["walmart"], fields)) == ["description"]
    assert _words(fields["description"]) >= 150 and "\n" not in fields["description"]
    assert any("more sentences" in u for u in calls)


def test_a_field_cut_at_an_inch_mark_keeps_the_old_text():
    from backend.generate import cut_at_quote
    old = ['81" wide, perfect for large living spaces.', "Dark grey fabric.", "Weight: 173 pounds."]
    assert cut_at_quote(["81"], old)
    assert cut_at_quote("The Rivet Red Mosaic Multi-Print Wool Rug, 7'10",
                        """The Rivet Red Mosaic Multi-Print Wool Rug, 7'10" x 11', handcrafted from wool. """ * 3)
    assert not cut_at_quote(["Measures 81 in wide.", "Dark grey fabric."], old)
    assert not cut_at_quote("Fits a 12 inch pan.", "Fits a 12 inch pan.")


def test_list_items_lose_copied_bullet_markers():
    from backend.generate import postprocess
    from backend.platforms import load_profiles
    prof = load_profiles()["amazon"]
    out = postprocess({"bullets": ["- Ideal for commuters.", "x Fits cup holders.", "2. Easy to clean.", "• Wide base",
                                   "10-inch pan for eggs"]}, prof, {"bullets"})
    assert out["bullets"][:4] == ["Ideal for commuters.", "Fits cup holders.", "Easy to clean.", "Wide base"]
    assert out["bullets"][4] == "10-inch pan for eggs"
