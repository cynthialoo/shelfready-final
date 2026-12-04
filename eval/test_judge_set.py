"""Checks for the fact reviewer test set and its scripts (no model calls)."""
import csv
import json

from eval import judge_agreement as ja
from eval.exp_judge import SET_PATH, judge_input, load, score


def test_set_is_consistent():
    rows = load(split="all")
    assert len(rows) >= 80 and len({r["id"] for r in rows}) == len(rows)
    dev = {r["product_id"] for r in rows if r["split"] == "dev"}
    holdout = {r["product_id"] for r in rows if r["split"] in ("holdout", "category_holdout")}
    assert dev and holdout and not dev & holdout                    # split by product
    for r in rows:
        for lab, spans in ((r["label"], r["unsupported_spans"]), (r["draft_label"], r["draft_unsupported_spans"])):
            assert lab in ("supported", "unsupported", "subjective")
            assert (lab == "unsupported") == bool(spans)
            assert all(s in r["sentence"] for s in spans)
        assert r["label_status"] in ("human_majority_v3", "human_revote_v3", "draft", "ai_annotated", "ai_annotated_disputed", "human_checked",
                                     "human_three_agree", "human_majority", "human_team_decision")


def test_generated_sentences_come_from_the_raw_copy():
    from pathlib import Path
    raw_dir = Path(SET_PATH).parent / "raw"
    for r in load(split="all"):
        if r["source"] == "generated":
            text = json.dumps(json.loads((raw_dir / f"{r['product_id']}.json").read_text()), ensure_ascii=False)
            assert json.dumps(r["sentence"], ensure_ascii=False)[1:-1] in text


def test_annotation_sheets_hide_the_draft_labels():
    for name in ("annotate_A.csv", "annotate_B.csv"):
        with open(SET_PATH.parent / name, newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        assert len(rows) == len([r for r in load(split="all") if r.get("set_version") == "v1"])   # v1 AI passes
        assert "draft_label" not in rows[0] and "label" in rows[0]      # annotators fill "label" themselves


def test_cohen_kappa_known_values():
    assert ja.cohen_kappa(["a", "b", "a", "b"], ["a", "b", "a", "b"]) == 1.0
    k = ja.cohen_kappa(["s", "s", "u", "u", "s", "u"], ["s", "u", "u", "u", "s", "s"])
    assert abs(k - (4 / 6 - 0.5) / 0.5) < 1e-9
    c = ja.compare({"1": "supported", "2": "unsupported"}, {"1": "supported", "2": "subjective"})
    assert c["n"] == 2 and c["agreement"] == 0.5 and c["disagreements"] == ["2"]


def test_score_counts_unsupported_as_positive():
    rows = [{"id": "1", "label": "unsupported", "case_type": "x"},
            {"id": "2", "label": "supported", "case_type": "y"},
            {"id": "3", "label": "supported", "case_type": "y"},
            {"id": "4", "label": "subjective", "case_type": "z"}]
    s = score(rows, {"1": "unsupported", "2": "unsupported", "3": "supported", "4": "subjective"})
    assert s["unsupported"]["precision"] == 0.5 and s["unsupported"]["recall"] == 1.0
    assert s["false_positive_rate_on_supported"]["rate"] == 0.5
    assert s["subjective_predicted_as"]["subjective"] == 1


def test_judge_input_lists_facts_and_numbered_sentences():
    text = judge_input({"color": "Red", "key_features": ["Hand-tufted"]}, ["A red rug.", "Hand-tufted."])
    assert "- color: Red" in text and "- key_feature: Hand-tufted" in text and "2. Hand-tufted." in text


def test_spot_check_applies_corrections(tmp_path):
    sheet = tmp_path / "spot.csv"
    sheet.write_text("id,proposed_label,agree,correct_label,correct_words\n"
                     "J1,supported,y,,\nJ2,supported,n,unsupported,BPA-free\nJ3,subjective,,,\n")
    final = tmp_path / "final.json"
    out = ja.spot_check(sheet, final_path=final, apply=True)
    assert out["checked"] == 2 and out["agreed"] == 1
    saved = json.loads(final.read_text())
    assert saved["J2"] == {"label": "unsupported", "unsupported_spans": ["BPA-free"], "label_status": "human_checked"}
    assert "J3" not in saved                                            # unanswered rows are not counted


def test_v2_labels_follow_the_three_human_annotators():
    import collections
    from pathlib import Path
    v2 = Path(SET_PATH).parent / "v2"
    final = json.loads((v2 / "final_labels_v2.json").read_text(encoding="utf-8"))
    with open(v2 / "human_labels_v2.csv", encoding="utf-8") as f:
        humans = {r["id"]: [r[f"label_{n}"] for n in (1, 2, 3)] for r in csv.DictReader(f)}
    assert len(final) == len(humans) == 99
    for i, lab in final.items():
        votes = collections.Counter(v for v in humans[i] if v)
        top, n = votes.most_common(1)[0]
        if lab["label_status"] == "human_three_agree":
            assert n == 3 and lab["label"] == top
        elif lab["label_status"] == "human_majority":
            assert n >= 2 and lab["label"] == top
        else:
            assert lab["label_status"] == "human_team_decision" and lab["note"]
    rows = [r for r in load(split="all") if r.get("set_version") == "v2"]
    assert {r["split"] for r in rows} == {"dev", "holdout", "category_holdout"}
    lighting_jewelry = {r["product_id"] for r in rows if r["case_type"] in ("Lighting", "Jewelry")}
    assert lighting_jewelry == {r["product_id"] for r in rows if r["split"] == "category_holdout"}


def test_v3_v1_sentences_follow_the_three_human_majority():
    import collections
    from pathlib import Path
    maj = json.loads((Path(SET_PATH).parent / "v3" / "B_majority.json").read_text(encoding="utf-8"))
    rows = {r["id"]: r for r in load(split="all")}
    assert len(maj) == 96
    for i, m in maj.items():
        votes = collections.Counter(v for v in m["votes"].values() if v)
        assert votes.most_common(1)[0][1] >= 2
        if rows[i]["label_status"] != "human_team_decision":
            assert rows[i]["label"] == m["label"]
    assert all(rows[i]["label"] == "unsupported" for i in ("K062", "K089", "K059", "K024"))
    assert rows["K094"]["label"] == "supported"
