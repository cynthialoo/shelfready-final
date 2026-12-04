"""Bestseller references for generation: category match, similarity threshold, term filtering, and which terms
go into the prompt versus to the seller. Synthetic bestseller file; no model calls."""
import json

import pytest

from backend import config, reference
from backend.generate import build_prompt
from backend.platforms import load_profiles
from backend.test_week3 import full_card

FILE = {
    "Travel Mugs & Tumblers": {
        "common_terms": [
            {"term": "leak proof", "bestseller_share": 0.4, "n_brands": 5},
            {"term": "stainless steel", "bestseller_share": 0.6, "n_brands": 6},
            {"term": "wpw10339442", "bestseller_share": 0.3, "n_brands": 4},       # part number
            {"term": "40 oz", "bestseller_share": 0.3, "n_brands": 4},             # size
            {"term": "please check", "bestseller_share": 0.2, "n_brands": 1},      # one seller's boilerplate
            {"term": "hydroflux", "bestseller_share": 0.2, "n_brands": 3},         # a brand
            {"term": "helps", "bestseller_share": 0.3, "n_brands": 5},             # generic
            {"term": "dishwasher safe", "bestseller_share": 0.3, "n_brands": 4}],
        "examples": [
            {"asin": "B1", "brand": "HydroFlux", "title": "HydroFlux 40 oz Stainless Steel Tumbler with Handle and Straw",
             "features": ["Double wall vacuum insulation", "Leak proof lid"], "rating_number": 9000},
            {"asin": "B2", "brand": "CupCo", "title": "CupCo Insulated Tumbler with Handle, Stainless Steel, 30 oz",
             "features": ["Keeps drinks cold", "Fits most cup holders"], "rating_number": 8000}]},
    "Water Filters": {
        "common_terms": [{"term": "nsf certified", "bestseller_share": 0.5, "n_brands": 5}],
        "examples": [{"asin": "B9", "brand": "PureX", "title": "PureX Refrigerator Water Filter Replacement",
                      "features": ["NSF certified"], "rating_number": 7000}]},
}


@pytest.fixture
def bestsellers(tmp_path, monkeypatch):
    (tmp_path / "bestsellers_Test.json").write_text(json.dumps(FILE))
    monkeypatch.setattr(config, "REFERENCE_DIR", str(tmp_path))
    return tmp_path


def test_terms_drop_part_numbers_sizes_brands_boilerplate_and_generic_words():
    info = FILE["Travel Mugs & Tumblers"]
    assert reference.useful_terms(info["common_terms"], info["examples"]) == [
        "leak proof", "stainless steel", "dishwasher safe"]


def test_reference_comes_from_the_matching_category_and_splits_terms(bestsellers):
    ref = reference.bestseller_reference("Travel Mugs & Tumblers insulated tumbler with handle",
                                         "material: stainless steel", k=3)
    assert ref["leaf_category"] == "Travel Mugs & Tumblers" and ref["examples"]
    assert all(e["leaf_category"] == "Travel Mugs & Tumblers" for e in ref["examples"])
    assert ref["terms_on_card"] == ["stainless steel"]
    assert ref["ask_seller"] == ["leak proof", "dishwasher safe"]


def test_no_reference_when_nothing_is_similar(bestsellers):
    ref = reference.bestseller_reference("Earrings gold plated sterling silver zirconia", "", k=3)
    assert ref["examples"] == [] and ref["note"] == reference.NO_REFERENCE_NOTE


def test_prompt_states_card_terms_but_never_the_seller_questions(bestsellers):
    user, meta = build_prompt(full_card(), load_profiles()["amazon"])     # demo tumbler: stainless steel
    info = meta["bestsellers"]
    assert info["leaf_category"] == "Travel Mugs & Tumblers" and len(meta["rag_examples"]) == 2
    assert "state them clearly: stainless steel." in user
    assert info["ask_seller"] == ["leak proof", "dishwasher safe"]
    assert "dishwasher safe" not in user.lower()          # not a confirmed fact: only suggested to the seller


def test_reference_lines_may_contain_unicode_line_separators(tmp_path):
    import json as _json
    from backend.reference import _read_jsonl
    p = tmp_path / "products.jsonl"
    p.write_text(_json.dumps({"title": "Mirror Brass"}, ensure_ascii=False) + "\n", encoding="utf-8")
    assert _read_jsonl(p) == [{"title": "Mirror Brass"}]


def test_shopper_labels_are_read_whatever_the_wrapping():
    from backend.shopper import parse_labels
    assert parse_labels(["C", "[D]", "Product E", "F) Brass mirror", "C", "Z"], 10) == ["C", "D", "E", "F"]


def test_colour_variant_of_the_product_is_not_a_competitor():
    from backend.reference import _exclude
    ours = 'Amazon Basics Rectangular Wall Mirror 24" x 36" - Standard Trim, Brass'
    assert _exclude({"title": 'Amazon Basics Rectangular Wall Mirror 24" x 36" - Decorative Trim, Nickel'}, set(), ours)
    assert not _exclude({"title": 'BEAUTYPEAK Wall Mirror 24" x 36" Rectangle Bathroom Mirror'}, set(), ours)


def test_evaluation_products_are_not_in_the_reference_pool():
    from backend.reference import evaluation_asins
    ids = evaluation_asins()
    assert "B07FFQMLK9" in ids and "B07RQMRZH6" in ids


def test_terms_drop_weak_words_and_phrases_that_start_or_end_on_a_function_word():
    terms = [{"term": t} for t in ["free", "easily", "bpa-free", "turn when", "inches but", "easily swap",
                                   "magnetic lid"]]
    assert reference.useful_terms(terms, []) == ["bpa-free", "magnetic lid"]
