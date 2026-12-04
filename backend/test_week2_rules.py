"""Week 1 regressions and Week 2 rule boundaries; no real model calls."""
import asyncio

import pytest
from pydantic import ValidationError

from backend.checks import check_compliance, word_count
from backend.facts import FactCard
from backend import generate
from backend.generate import build_schema, field_instruction, postprocess
from backend.platforms import FieldRule, MainImageRule, PlatformProfile, load_profiles

PROFILES = load_profiles()


def single(field, **kwargs):
    return PlatformProfile(id="test", name="Test", fields=[field], main_image=MainImageRule(), **kwargs)


def rules(result):
    return {i["rule"] for i in result["issues"]}


def walmart(**changes):
    return {"title": "Acme Cup", "key_features": ["Paper body", "White finish", "Round opening"],
            "description": " ".join(["word"] * 150), **changes}


@pytest.mark.parametrize("value", [None, "", "  ", "\n\t"])
def test_blank_required_text(value):
    p = single(FieldRule(key="title", label="Title", required=True))
    assert rules(check_compliance({"title": value}, p)) == {"required"}


@pytest.mark.parametrize("value", [[], ["", " ", "\n", "", ""]])
def test_empty_items_cannot_satisfy_required(value):
    p = single(FieldRule(key="bullets", label="Bullets", count=5, required=True, level="soft"))
    result = check_compliance({"bullets": value}, p)
    assert result["status"] == "red"
    assert rules(result) == {"required"}


def test_effective_count_and_original_item_position():
    p = single(FieldRule(key="features", label="Features", kind="list", target_count=3,
                         min_count=3, max_chars_each=5))
    result = check_compliance({"features": ["", "abc", "", "long item"]}, p)
    assert rules(result) == {"min_count", "max_chars_each"}
    assert "item 4" in result["issues"][1]["message"]


@pytest.mark.parametrize("count,valid", [(2, False), (3, True), (5, True), (10, True), (11, False)])
def test_walmart_count_is_range_not_generation_target(count, valid):
    r = check_compliance(walmart(key_features=[f"Feature {i}" for i in range(count)]), PROFILES["walmart"])
    assert (not r["issues"]) is valid


@pytest.mark.parametrize("length,valid", [(79, True), (80, True), (81, False)])
def test_walmart_feature_character_boundary(length, valid):
    r = check_compliance(walmart(key_features=["a"*length, "Paper body", "Round rim"]), PROFILES["walmart"])
    assert (r["status"] == "green") is valid
    if not valid:
        assert r["issues"][0]["level"] == "hard"


@pytest.mark.parametrize("n,valid", [(149, False), (150, True), (151, True)])
def test_word_count_boundary(n, valid):
    r = check_compliance(walmart(description=" ".join(["x"]*n)), PROFILES["walmart"])
    assert ("min_words" not in rules(r)) is valid


def test_character_count_does_not_substitute_for_words():
    r = check_compliance(walmart(description="longword "*110), PROFILES["walmart"])
    assert "min_words" in rules(r)  # 989 characters, still only 110 words
    assert word_count("double-wall seller's cup") == 3


@pytest.mark.parametrize("text,is_list", [("double-wall cup", False), ("- Paper body", True),
                                           ("1. Paper body", True), ("• Paper body", True),
                                           ("Details\n* White finish", True)])
def test_list_detection_does_not_ban_hyphenated_words(text, is_list):
    p = single(FieldRule(key="description", label="Description", no_lists=True))
    assert ("no_lists" in rules(check_compliance({"description":text}, p))) is is_list


def test_paragraphs_are_distinct_from_wrapped_lines():
    p = single(FieldRule(key="description", label="Description", one_paragraph=True))
    assert not check_compliance({"description":"one\nwrapped line"}, p)["issues"]
    assert "one_paragraph" in rules(check_compliance({"description":"one\n\nsecond"}, p))


def test_constraint_levels_do_not_weaken_required():
    p = single(FieldRule(key="features", label="Features", kind="list", required=True,
                         target_count=3, min_count=3, max_chars_each=5, level="soft",
                         rule_levels={"max_chars_each":"hard"}))
    assert check_compliance({"features":[]}, p)["status"] == "red"
    r = check_compliance({"features":["too long"]}, p)
    assert {x["rule"]:x["level"] for x in r["issues"]} == {"min_count":"soft", "max_chars_each":"hard"}


def test_required_can_be_explicitly_soft():
    p = single(FieldRule(key="title", label="Title", required=True, required_level="soft"))
    assert check_compliance({}, p)["status"] == "yellow"


@pytest.mark.parametrize("text", ["Style #1042", "Model #15", "HTTP Adapter", "XTBD7", "in/around"])
def test_safe_text_does_not_match_substrings(text):
    p = single(FieldRule(key="title", label="Title"), banned_words=["#1", "http", "www.", "TBD", "N/A"])
    assert check_compliance({"title":text}, p)["issues"] == []


@pytest.mark.parametrize("text", ["Best Seller", "BEST-SELLER", "best   seller", "#1 best seller"])
def test_promotional_variants_are_detected(text):
    p = single(FieldRule(key="title", label="Title"), banned_words=["best seller", "#1 best"])
    assert check_compliance({"title":text}, p)["status"] == "red"


def test_url_overlap_costs_once():
    p = single(FieldRule(key="title", label="Title", no_urls=True), banned_words=["http", "www."])
    r = check_compliance({"title":"https://www.acme.com"}, p)
    assert r["score"] == 85 and len(r["issues"]) == 1


def test_field_scope_and_overlapping_phrases():
    p = PlatformProfile(id="t", name="Test", main_image=MainImageRule(), fields=[
        FieldRule(key="title", label="Title", banned_phrases=["best seller", "seller"]),
        FieldRule(key="description", label="Description")])
    r = check_compliance({"title":"best seller", "description":"seller"}, p)
    assert r["score"] == 85 and len(r["issues"]) == 1


def test_duplicates_and_placeholders():
    p = single(FieldRule(key="bullets", label="Bullets", kind="list", duplicate_items=True,
                         placeholder_values=["N/A", "TBD"]))
    r = check_compliance({"bullets":["White finish", " white   FINISH ", "N/A", "XTBD7"]}, p)
    assert rules(r) == {"duplicate_items", "placeholder"}


@pytest.mark.parametrize("value", [123, True, {}, [None], ["good", 3]])
def test_malformed_input_returns_issues_instead_of_crashing(value):
    p = single(FieldRule(key="features", label="Features", kind="list"))
    assert rules(check_compliance({"features":value}, p)) == {"type"}


def test_new_list_field_reaches_schema_and_postprocessing():
    p = PROFILES["walmart"]
    assert build_schema(p)["properties"]["key_features"]["type"] == "array"
    raw = {"title_phrases":["Acme Cup"], "key_features":[f"Feature {i}" for i in range(7)]}
    assert len(postprocess(raw, p)["key_features"]) == 7  # do not truncate to target=5


def test_utf8_budget_preserves_complete_codepoints():
    p = PROFILES["amazon"]
    result = postprocess({"title_phrases":["Acme"], "search_terms":"é"*200}, p)
    assert len(result["search_terms"].encode("utf-8")) <= 249
    assert "�" not in result["search_terms"]


def test_notes_and_constraints_reach_actual_model_prompt(monkeypatch):
    captured = {}
    async def fake(model, system, user, schema, **kwargs):
        captured["user"] = user
        return {"title_phrases":["Acme"], "key_features":["Paper", "White", "Round"], "description":"facts"}
    monkeypatch.setattr(generate.config, "MODE", "local")
    monkeypatch.setattr(generate, "chat_json", fake)
    asyncio.run(generate.generate_listing(FactCard(), PROFILES["walmart"]))
    assert "150 English words" in captured["user"]
    assert "not filler or invented benefits" in captured["user"]
    assert "At least 3 items" in captured["user"]
    assert "No URLs" in captured["user"]


def test_amazon_unverified_targets_are_not_official_hard_limits():
    p = PROFILES["amazon"]
    result = check_compliance({"title":"Acme", "item_highlights":"", "bullets":["x"*300]*5,
                               "description":"x"*2001}, p)
    assert not any(x["rule"] == "required" for x in result["issues"])
    assert result["status"] == "yellow"
    assert result["scope"] == "configured_rules_only"


@pytest.mark.parametrize("kwargs", [dict(kind="text", min_count=3),
    dict(kind="list", min_count=5,max_count=3), dict(kind="list",target_count=2,min_count=3),
    dict(max_chars=-1), dict(rule_levels={"typo":"hard"}), dict(min_word=150)])
def test_bad_profiles_fail_loudly(kwargs):
    with pytest.raises(ValidationError):
        FieldRule(key="f", label="Field", **kwargs)


def test_legacy_profile_generation_still_works():
    p = single(FieldRule(key="bullets",label="Bullets",count=5))
    assert p.fields[0].is_list
    assert "5 items" in field_instruction(p.fields[0])
    assert build_schema(p)["properties"]["bullets"]["type"] == "array"
