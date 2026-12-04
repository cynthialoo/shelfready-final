"""A listing must not say which number is the height, width or depth unless the confirmed facts say so."""
from backend.factcheck import check_axis_labels, check_fields
from backend.review import MUST_FIX_FACT_RULES
from backend.test_week3 import full_card

PLAIN = "dimensions: 50.0 x 150.0 x 178.0 centimeters"


def found(text, facts=PLAIN):
    return [i["evidence"]["found"] for i in check_axis_labels(text, facts, "bullets", 1)]


def test_guessed_axis_order_is_flagged():
    assert found("Dimensions: 50.0 x 150.0 x 178.0 cm (H x W x D).") == ["H x W x D"]
    assert found("Size 50 x 150 cm (WxH)") == ["WxH"]
    assert found("Measures 50 x 150 x 178 cm, height x width x depth.") == ["height x width x depth"]


def test_plain_sizes_and_prose_are_not_flagged():
    assert found("Dimensions: 50.0 x 150.0 x 178.0 cm.") == []
    assert found("A wardrobe with depth and height to spare, 2 x doors.") == []
    assert found("pack d x w") == []


def test_label_given_in_the_facts_is_allowed():
    facts = "dimensions: 178 x 150 x 50 cm (H x W x D)"
    assert found("178 x 150 x 50 cm (H x W x D)", facts) == []
    assert found("178 x 150 x 50 cm (Height x Width x Depth)", facts) == []
    assert found("178 x 150 x 50 cm (D x W x H)", facts) == ["D x W x H"]


def test_it_is_a_must_fix_issue_in_the_listing_check():
    card = full_card()
    issues = check_fields({"bullets": ["Size: (L x W x H) as listed."]}, card)
    axis = [i for i in issues if i["evidence"] and i["evidence"].get("found") == "L x W x H"]
    assert axis and axis[0]["level"] == "hard" and axis[0]["rule"] in MUST_FIX_FACT_RULES
