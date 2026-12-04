"""LLM judge plumbing with fake models: skipping sentences the facts already cover, matching verdicts by number,
verifying quoted words, majority vote, and how findings are reported. No real model calls."""
import asyncio

import pytest

from backend import config, factcheck
from backend.factcheck import fully_backed, judge, judge_sentences, verified_words
from backend.test_week3 import full_card

FACTS = "product name: Acme Oak Side Table\nmaterial: solid oak\ncolor: natural\ndimensions: 18 x 18 x 22 in"


def fake_models(answers: dict):
    """answers: model -> list of rows the model returns."""
    calls = []

    async def chat_json(model, system, user, schema, **kw):
        calls.append((model, user))
        return {"sentences": answers[model]}
    return chat_json, calls


def test_sentences_fully_backed_by_the_facts_are_not_sent():
    assert fully_backed("Solid oak side table in natural.", FACTS)
    assert fully_backed("Beautiful solid oak table.", FACTS)               # opinion words do not need checking
    assert not fully_backed("Solid oak table with a lifetime warranty.", FACTS)
    assert not fully_backed("Not solid oak.", FACTS)                        # negation
    assert not fully_backed("Oak table, 18 x 18 x 30 in.", FACTS)          # a number that is not on the card


def test_quoted_words_must_be_in_the_sentence_and_not_backed_or_opinion_only():
    s = "Durable solid oak table with a waterproof finish."
    assert verified_words(["waterproof finish", "made in Italy", "durable", "solid oak"], s, FACTS) == ["waterproof finish"]
    assert verified_words([], s, FACTS) == []


def test_verdicts_are_matched_by_number_not_by_order(monkeypatch):
    fake, calls = fake_models({"m": [
        {"n": 2, "label": "unsupported", "unsupported_words": ["lifetime warranty"], "fact_keys": []},
        {"n": 1, "label": "subjective", "unsupported_words": [], "fact_keys": []}]})
    monkeypatch.setattr(factcheck, "chat_json", fake)
    sents = ["A warm accent for any room.", "Backed by a lifetime warranty.", "Solid oak table."]
    v = asyncio.run(judge_sentences(FACTS, FACTS, sents, ["m"]))
    assert [x["label"] for x in v] == ["subjective", "unsupported", "supported"]
    assert v[1]["words"] == ["lifetime warranty"] and v[2]["skipped"]
    assert "3. Solid oak table." not in calls[0][1]            # the fully backed sentence was not sent


def test_unsupported_without_a_verifiable_quote_is_dropped(monkeypatch):
    fake, _ = fake_models({"m": [{"n": 1, "label": "unsupported", "unsupported_words": ["made in Italy"], "fact_keys": []}]})
    monkeypatch.setattr(factcheck, "chat_json", fake)
    v = asyncio.run(judge_sentences(FACTS, FACTS, ["A warm accent table for any room."], ["m"]))
    assert v[0]["label"] == "unverified"


def test_majority_vote_across_models(monkeypatch):
    unsup = {"n": 1, "label": "unsupported", "unsupported_words": ["hand-rubbed oil"], "fact_keys": []}
    sup = {"n": 1, "label": "supported", "unsupported_words": [], "fact_keys": []}
    s = ["Oak table with a hand-rubbed oil top."]
    fake, _ = fake_models({"a": [unsup], "b": [unsup], "c": [sup]})
    monkeypatch.setattr(factcheck, "chat_json", fake)
    assert asyncio.run(judge_sentences(FACTS, FACTS, s, ["a", "b", "c"]))[0]["label"] == "unsupported"
    fake, _ = fake_models({"a": [unsup], "b": [sup], "c": [sup]})
    monkeypatch.setattr(factcheck, "chat_json", fake)
    assert asyncio.run(judge_sentences(FACTS, FACTS, s, ["a", "b", "c"]))[0]["label"] == "supported"


def test_judge_reports_quoted_words_as_review_findings(monkeypatch):
    fake, _ = fake_models({"llama3.1:8b": [
        {"n": 1, "label": "unsupported", "unsupported_words": ["lifetime warranty"], "fact_keys": []}]})
    monkeypatch.setattr(factcheck, "chat_json", fake)
    monkeypatch.setattr(config, "MODE", "local")
    monkeypatch.setattr(config, "USE_LLM_JUDGE", True)
    monkeypatch.setattr(config, "JUDGE_MODELS", [])
    issues, info = asyncio.run(judge({"bullets": ["Every unit includes a lifetime warranty."]}, full_card()))
    assert [i["rule"] for i in issues] == ["judge_unsupported"] and issues[0]["level"] == "soft"
    assert issues[0]["evidence"]["words"] == ["lifetime warranty"]
    assert info["judge_prompt"] == factcheck.judge_prompt_version() and info["judge_sentences"]["sent"] == 1


def test_quoted_numbers_are_kept_unless_the_card_has_them_verbatim():
    assert verified_words(['22"'], 'Stands 22" tall.', 'height: 22"') == []
    assert verified_words(['30 in'], 'Stands 30 in tall.', FACTS) == ['30 in']


def test_converted_numbers_are_backed_but_invented_ones_are_not():
    from backend.factcheck import numbers_backed
    facts = "dimensions: 36 x 24 in\ncapacity: 10 oz"
    assert numbers_backed("about 91 x 61 cm", facts) and numbers_backed("about 296 ml", facts)
    assert not numbers_backed("8-gauge", facts) and not numbers_backed("21,000 cycles", facts)
    assert not numbers_backed("40 x 24 in", facts)
    assert verified_words(["91 x 61 cm"], "Measures 36 x 24 inches, about 91 x 61 cm.", facts) == []


def test_a_quote_with_a_fixed_typo_still_matches_the_sentence():
    from backend.factcheck import locate_quote
    s = "Solid-wood frame with 8-guage sinuous spring support."
    assert locate_quote(s, "8-gauge") == "8-guage"
    assert locate_quote(s, "made in Italy") is None
    assert verified_words(["8-gauge"], s, "material: solid wood") == ["8-guage"]


def test_backed_numbers_do_not_excuse_new_words_around_them():
    facts = "capacity: 7 gallon\nproduct name: Waste Basket"
    s = "Compatible with standard 7-gallon trash bags."
    assert verified_words(["standard 7-gallon trash bags"], s, facts) == ["standard 7-gallon trash bags"]
    assert verified_words(["7-gallon"], "Holds 7-gallon of waste.", facts) == []


def test_plain_measuring_words_around_backed_numbers_are_fine():
    facts = "capacity: 10 oz\nproduct name: Fry Pan Set, 12 Inch and 10 Inch"
    assert verified_words(["holds about 296 ml"], "Each cup holds about 296 ml.", facts) == []
    assert verified_words(["about 25 cm and 30 cm across"], "A 10-inch and a 12-inch pan, about 25 cm and 30 cm across.",
                          "product name: Fry Pan Set, 12 Inch and 10 Inch") == []


def test_clear_reflection_is_not_a_color_and_compostable_backs_sustainable():
    from backend.factcheck import _claim_backed, _not_a_color
    assert _not_a_color("Wipe with a soft cloth for a clear reflection.", "clear")
    assert not _not_a_color("A clear acrylic frame.", "clear")
    assert _claim_backed("sustainable", "Material: 100% compostable PLA")
    assert not _claim_backed("sustainable", "Material: plastic")



def test_claim_lexicon_pairs():
    """Rule v4: each claim type has a case that must be reported and one that must not."""
    from backend.claims import claim_findings as c
    pairs = [  # (sentence, facts, reported?)
        ("Made of recycled plastic.", "material: plastic", True),
        ("Made of recycled plastic.", "material: 100% recycled plastic", False),
        ("Eco-friendly paper cups.", "material: compostable paper", False),
        ("Ready to hang with hardware included.", "key_features: ready to hang", True),
        ("Ready to hang with hardware included.", "key_features: mounting hardware included", False),
        ("Mounting hardware not included.", "key_features: ready to hang", False),
        ("Comes ready to hang with standard hardware.", "material: glass", True),
        ("Ready to hang with the included hardware.", "key_features: mounting hardware included", False),
        ("Fade-resistant inks keep colors vivid.", "material: canvas print", True),
        ("Stain-resistant polyester fabric.", "material: polyester fabric", False),
        ("A slip-resistant mat for busy entries.", "material: rubber", False),
        ("A slip-resistant rug for busy entries.", "material: wool", True),
        ("Compatible with induction cooktops.", "material: aluminum", True),
        ("Compatible with standard 7-gallon trash bags.", "capacity: 7 gallons", False),
        ("Safe around kids and pets.", "material: tempered glass", True),
        ("Designed to safely hold hot liquids.", "material: paper", False),
        ("Hand wash only; not dishwasher safe.", "care: hand wash", False),
        ("Dishwasher safe for easy cleanup.", "care: hand wash", True),
        ("The sleekest case you will ever own.", "material: polycarbonate", True),
        ("A lever you will be proud to show off.", "material: zinc alloy", False),
        ("This item is made to order just for you.", "material: oak", True),
        ("Backed by a 2-year warranty.", "material: oak", True),
    ]
    for sentence, facts, reported in pairs:
        assert bool(c(sentence, facts)) == reported, sentence


def test_feet_and_inches_and_unit_errors():
    from backend.factcheck import numbers_backed, unbacked_quantities
    card = "dimensions: 7 ft 10 in x 11 ft"
    assert numbers_backed("roughly 2.4 x 3.4 meters", card)
    assert unbacked_quantities('Measures 7\'10" x 11\'.', card) == []
    assert unbacked_quantities('Measures 7\'10" x 11".', card) == ['11"']       # 11 ft written as 11 inches
    assert unbacked_quantities("Rug, 7'10 x 11 ft.", card) == []
    assert unbacked_quantities("Weighs 30 lb.", "weight: 12.5 lb") == ["30 lb"]


def test_reviewer_reports_lexicon_claims_even_when_the_model_says_supported(monkeypatch):
    fake, _ = fake_models({"m": [{"n": 1, "label": "supported", "unsupported_words": [], "fact_keys": []}]})
    monkeypatch.setattr(factcheck, "chat_json", fake)
    v = asyncio.run(judge_sentences(FACTS, FACTS, ["Oak table backed by a 5-year warranty."], ["m"]))
    assert v[0]["label"] == "unsupported" and v[0]["rule_words"] == ["warranty"]


def test_postprocessing_keeps_claims_and_drops_scenarios_units_and_converted_numbers():
    from backend.factcheck import unbacked_quantities
    card = "dimensions: 7 ft 10 in x 11 ft"
    assert verified_words(["2.4", "3.4", "meters"], "Measures roughly 2.4 x 3.4 meters.", card) == []
    assert verified_words(["birthdays", "weddings"], "Perfect for birthdays, weddings, or a quiet night in.", FACTS) == []
    assert verified_words(["cozy atmosphere"], "Adds a cozy atmosphere to the den.", FACTS) == []
    assert verified_words(["hand-rubbed oil"], "Perfect for dining rooms, with a hand-rubbed oil top.", FACTS) == \
        ["hand-rubbed oil"]                     # outside the "perfect for" clause: still checked
    assert unbacked_quantities("Easy assembly in less than 15 minutes.", FACTS) == ["15 minutes"]
    assert unbacked_quantities("Burns for 2.5 hours.", "burn time: 2.5 hours") == []



def test_pack_counts_match_in_any_wording():
    from backend.factcheck import check_fields
    card = full_card(product_name={"value": "Plastic 2 Pocket Folder for Letter Size Paper, Pack of 12",
                                   "confirmed": True})
    assert not [i for i in check_fields({"title": "Folder, Assorted Color Pack, 12 Piece Set"}, card)
                if i["rule"] == "unsupported_number"]
    assert [i for i in check_fields({"title": "Folder, 24 Piece Set"}, card) if i["rule"] == "unsupported_number"]
