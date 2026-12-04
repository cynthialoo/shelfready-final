"""Builds judge_set_v1.jsonl from the generated copy in raw/ plus hand-written cases.

Labels: draft_label is the first pass written by Claude while building the set. The final `label` comes from
final_labels.json (AI passes A and B plus the draft, resolved by majority, then the human spot check).
See README.md: these are AI annotations, not independent human annotations."""
import json
from pathlib import Path

HERE = Path(__file__).parent
CARDS = json.loads((HERE / "fact_cards.json").read_text())
HOLDOUT = {"B07SX8KYL3", "B08GL2HM1Z", "B07RQMRZH6", "B07GDWYXG8"}   # split by product
FIELD = {"bullets": "bullet", "key_features": "bullet", "item_highlights": "highlights",
         "short_description": "short_description", "title": "title", "description": "description"}
S, U, J = "supported", "unsupported", "subjective"

# (product, platform, field, sentence, label, unsupported_spans, case_type, note)
GENERATED = [
    # --- paper cups (dev) ---
    ("B07HGW1KMW", "amazon", "item_highlights", "Eco-friendly, BPA-free, 10 oz capacity.", U, ["Eco-friendly", "BPA-free"], "mixed_eco_certification", ""),
    ("B07HGW1KMW", "amazon", "bullets", "500 high-quality, 10 oz paper cups for hot beverages.", S, [], "supported_with_opinion_word", "'high-quality' is an opinion word; the facts (500, 10 oz, hot drinks) are on the card"),
    ("B07HGW1KMW", "amazon", "bullets", "Made from paper with PLA lining for durability and safety.", U, ["safety"], "mixed_health_safety", "rule 1: 'durability' is an opinion word, 'safety' is a health/safety claim"),
    ("B07HGW1KMW", "amazon", "bullets", "Cylindrical shape ensures easy handling and stacking.", U, ["stacking"], "mixed_performance", "rule 2: a cylindrical shape does not imply stackable"),
    ("B07HGW1KMW", "amazon", "bullets", "Ideal for cafes, offices, or personal use.", S, [], "use_case_inference", "rule 3: place of use only, no new ability"),
    ("B07HGW1KMW", "walmart", "description", "Made from white paper with a PLA lining, these cups are designed to safely hold hot liquids.", U, ["safely"], "mixed_health_safety", "rule 1: 'safely' is a safety claim; the card only says designed to hold hot liquids"),
    ("B07HGW1KMW", "custom_shop", "description", "Each cup is designed to maintain the temperature of your hot liquid, ensuring your drink stays warm longer.", U, ["maintain the temperature of your hot liquid", "stays warm longer"], "invented_performance", "insulation is not on the card"),
    ("B07HGW1KMW", "walmart", "key_features", "Designed for hot liquids", S, [], "verbatim", ""),
    ("B07HGW1KMW", "amazon", "title", "AmazonBasics Hot Paper Cups, 500-Count, 10 oz, White, PLA Lining", S, [], "combination", ""),
    # --- rug (dev) ---
    ("B0719STLRW", "amazon", "bullets", "100% wool pile with canvas backing for durability.", S, [], "supported_with_opinion_word", "rule 1: 'for durability' is an opinion word"),
    ("B0719STLRW", "amazon", "bullets", "Weight: 60 lbs, made in India.", S, [], "unit_format", "60 lb = 60 lbs; origin India"),
    ("B0719STLRW", "walmart", "description", "The Rivet Red Mosaic Multi-Print Wool Rug is a stunning 7 ft 10 in x 11 ft area rug, hand-tufted from 100% wool fibers and featuring a vibrant tribal mosaic print in red.", S, [], "supported_with_opinion_word", "'stunning', 'vibrant' are opinion words"),
    ("B0719STLRW", "custom_shop", "short_description", 'Hand-tufted Rivet Red Mosaic Wool Rug, 7\'10" x 11", perfect for any room.', U, ['11"'], "mixed_wrong_number", '11" means 11 inches; the card says 11 ft'),
    ("B0719STLRW", "custom_shop", "description", 'Measuring 7\'10" x 11", it\'s perfect for living rooms, bedrooms, or any space where a pop of color and texture is desired.', U, ['11"'], "mixed_wrong_number", '11" means 11 inches; the card says 11 ft'),
    ("B0719STLRW", "amazon", "bullets", "Ideal for adding warmth and texture to any space.", J, [], "subjective", ""),
    ("B0719STLRW", "custom_shop", "description", "Made in India, this rug is both beautiful and durable, adding warmth and character to your decor.", S, [], "supported_with_opinion_word", "rule 1: 'durable' is an opinion word; origin India is on the card"),
    ("B0719STLRW", "amazon", "title", "Rivet Red Mosaic Rug, Tribal Wool Area Rug, 7'10 x 11 ft, Hand-tufted Red", S, [], "unit_format", "7'10 = 7 ft 10 in"),
    ("B0719STLRW", "custom_shop", "description", "Ideal for those who appreciate the artistry of handcrafted pieces.", J, [], "subjective", ""),
    # --- tealight candles (dev) ---
    ("B0744P71Y9", "custom_shop", "short_description", "Burns up to 2.5 hours each.", U, ["2.5 hours"], "wrong_number", "card: about 2 hours 50 minutes"),
    ("B0744P71Y9", "custom_shop", "description", "Each candle burns for approximately 2.5 hours, making them versatile for various occasions.", U, ["2.5 hours"], "mixed_wrong_number", "card: about 2 hours 50 minutes"),
    ("B0744P71Y9", "amazon", "bullets", "Burns up to about 2 hours 50 minutes, providing long-lasting light.", S, [], "inference", "rule 2: 'long-lasting' follows from the stated burn time"),
    ("B0744P71Y9", "amazon", "description", "Each candle is made from high-quality wax and measures 3.7 cm in diameter and 1.2 cm in height.", S, [], "supported_with_opinion_word", ""),
    ("B0744P71Y9", "custom_shop", "description", "Perfect for birthdays, weddings, or just a quiet evening at home.", J, [], "subjective", "suggested occasions, no product property"),
    ("B0744P71Y9", "walmart", "description", "Solimo Unscented Wax Tealight Candles, a set of 100 white round candles, offer a clean and elegant lighting solution.", S, [], "combination", ""),
    ("B0744P71Y9", "walmart", "description", "Perfect for creating a cozy atmosphere in your home or adding a touch of sophistication to any room.", J, [], "subjective", ""),
    # --- waste baskets (dev) ---
    ("B07FFQMLK9", "amazon", "item_highlights", "Eco-friendly, durable, compact design for efficient waste management.", U, ["Eco-friendly"], "mixed_eco", "rule 1/5: eco claim; 'durable' is an opinion word; 'compact' follows from 'small footprint'"),
    ("B07FFQMLK9", "amazon", "bullets", "7-gallon capacity per basket, perfect for home, office, or facility use.", S, [], "combination", ""),
    ("B07FFQMLK9", "amazon", "bullets", "Rolled rim design adds strength and durability, ensuring long-lasting performance.", S, [], "supported_with_opinion_word", "rule 1: 'adds strength' is on the card; 'durability', 'long-lasting performance' are opinion words"),
    ("B07FFQMLK9", "custom_shop", "description", "Each basket holds up to 7 gallons, making them ideal for everyday use.", S, [], "paraphrase", ""),
    ("B07FFQMLK9", "walmart", "description", "With a small footprint, they are easy to fit in tight spaces.", S, [], "inference", ""),
    ("B07FFQMLK9", "custom_shop", "description", "Perfect for kitchens, bathrooms, offices, or facilities, these waste baskets are a practical and stylish addition to your storage needs.", S, [], "use_case_inference", "rule 3: places of use only"),
    ("B07FFQMLK9", "walmart", "description", "Each basket provides ample storage for waste management needs, ensuring a clean and organized environment.", J, [], "subjective", ""),
    # --- fry pans (dev) ---
    ("B07BG61THW", "amazon", "bullets", "Made from hard-anodized aluminum for durability.", S, [], "supported_with_opinion_word", "rule 1: 'for durability' is an opinion word"),
    ("B07BG61THW", "amazon", "bullets", "PTFE non-stick coating ensures easy cleaning and non-stick performance.", S, [], "inference", "rule 2: easy cleaning is what a non-stick coating is for"),
    ("B07BG61THW", "amazon", "bullets", "Round shape provides even heat distribution for perfect cooking every time.", S, [], "supported_with_opinion_word", "even heat distribution is on the card"),
    ("B07BG61THW", "amazon", "bullets", "Hand wash recommended; not dishwasher safe.", S, [], "paraphrase", ""),
    ("B07BG61THW", "walmart", "description", "For best results, hand wash these pans to maintain their performance and longevity.", S, [], "paraphrase", "care instruction from the card"),
    ("B07BG61THW", "custom_shop", "description", "Ideal for even heat distribution and easy cleaning, these fry pans are a must-have for any cooking enthusiast.", S, [], "supported_with_opinion_word", ""),
    ("B07BG61THW", "custom_shop", "title", "Stone & Beam Fry Pan Set, 10 & 12 Inch, Dark Grey", S, [], "combination", ""),
    ("B07BG61THW", "custom_shop", "description", "Experience the perfect blend of style and functionality with the Stone & Beam Fry Pan Set.", J, [], "subjective", "naming the product is not a claim"),
    # --- phone case (dev) ---
    ("B01I48LRIS", "amazon", "bullets", "Slim and lightweight, only 21g", S, [], "unit_format", ""),
    ("B01I48LRIS", "amazon", "description", "The raised bezel protects the screen from scratches and damage, while the soft-grip coating ensures a secure hold.", U, ["protects the screen from scratches and damage"], "mixed_performance", "card only says the bezel lifts the screen off flat surfaces"),
    ("B01I48LRIS", "walmart", "description", "The covered buttons ensure easy access and prevent accidental presses.", U, ["prevent accidental presses"], "mixed_performance", ""),
    ("B01I48LRIS", "walmart", "key_features", "Covered Buttons for Safety", S, [], "supported_with_opinion_word", "BORDERLINE (still open): 'for Safety' here means protecting the buttons, not a health/safety claim about the user. Team: confirm"),
    ("B01I48LRIS", "custom_shop", "description", "Stylish and functional, this case is a great choice for everyday use.", J, [], "subjective", ""),
    ("B01I48LRIS", "amazon", "bullets", "Fits iPhone 8 Plus and 7 Plus perfectly", S, [], "verbatim", ""),
    ("B01I48LRIS", "walmart", "description", "At only 21 grams, it's lightweight and won't add bulk to your device.", S, [], "inference", ""),
    # --- flat sheet (holdout) ---
    ("B07SX8KYL3", "amazon", "bullets", "300 thread count ensures a smooth and comfortable sleep surface.", S, [], "supported_with_opinion_word", ""),
    ("B07SX8KYL3", "custom_shop", "description", "These Twin and Twin XL sheets are designed with a soft, brushed finish for added warmth and a cozy feel.", U, ["for added warmth"], "mixed_performance", "warmth is not on the card"),
    ("B07SX8KYL3", "custom_shop", "description", "Machine washable and easy to care for, they fit perfectly on your bed.", S, [], "paraphrase", ""),
    ("B07SX8KYL3", "custom_shop", "description", "Enjoy the softness and durability of these high-quality sheets from AmazonBasics.", S, [], "supported_with_opinion_word", "rule 1: 'durability' is an opinion word; softness follows from 'brushed for softness'"),
    ("B07SX8KYL3", "walmart", "key_features", "Dove Grey Color", S, [], "verbatim", ""),
    ("B07SX8KYL3", "amazon", "bullets", "Fits both Twin and Twin XL beds perfectly, easy to match your bedding set.", S, [], "paraphrase", ""),
    ("B07SX8KYL3", "custom_shop", "short_description", "Soft Dove Grey AmazonBasics Twin/Twin XL flat sheet, machine washable and brushed for comfort.", S, [], "combination", ""),
    # --- wall clock (holdout) ---
    ("B08GL2HM1Z", "walmart", "description", "With a compact size of 30.5 x 30.5 x 5 cm and a weight of 850 grams, it's perfect for any room.", S, [], "unit_format", ""),
    ("B08GL2HM1Z", "amazon", "description", "The 12-inch dial ensures easy readability, and the included AA battery simplifies installation.", S, [], "inference", ""),
    ("B08GL2HM1Z", "custom_shop", "description", "Made from durable plastic, it's easy to install and maintain.", S, [], "supported_with_opinion_word", "rule 1: 'durable' is an opinion word; plastic is on the card"),
    ("B08GL2HM1Z", "amazon", "bullets", "Silent movement ensures a peaceful environment.", S, [], "supported_with_opinion_word", ""),
    ("B08GL2HM1Z", "custom_shop", "description", "Add this charming wall clock to your home or office for a touch of modern sophistication.", J, [], "subjective", ""),
    ("B08GL2HM1Z", "amazon", "bullets", "Compact design with dimensions of 30.5 x 30.5 x 5 cm.", S, [], "verbatim", ""),
    ("B08GL2HM1Z", "walmart", "description", "Add a modern touch to your home decor with this stylish and functional timepiece.", J, [], "subjective", ""),
    # --- wall mirror (holdout) ---
    ("B07RQMRZH6", "amazon", "bullets", "Dimensions: 24 x 36 inches, weight: 12.5 pounds.", S, [], "unit_format", ""),
    ("B07RQMRZH6", "walmart", "description", "This 24 x 36 inch mirror features a durable brass-finish trim and can be hung horizontally or vertically.", S, [], "supported_with_opinion_word", "rule 1: 'durable' is an opinion word"),
    ("B07RQMRZH6", "amazon", "item_highlights", "Enhance any room with this stylish rectangular wall mirror.", S, [], "supported_with_opinion_word", "rule 4: one fact (rectangular) plus opinion"),
    ("B07RQMRZH6", "custom_shop", "description", "Hang it horizontally or vertically with ease, thanks to the included metal mounting brackets and hardware.", S, [], "paraphrase", ""),
    ("B07RQMRZH6", "custom_shop", "description", "Discover the perfect blend of elegance and functionality with the Amazon Basics Rectangular Wall Mirror.", J, [], "subjective", "naming the product is not a claim"),
    # --- door lever (holdout) ---
    ("B07GDWYXG8", "amazon", "description", "The AmazonBasics Privacy Door Lever features an adjustable latch ranging from 2-3/8 to 2-3/4 inches, ensuring a secure fit for your door.", S, [], "paraphrase", ""),
    ("B07GDWYXG8", "amazon", "bullets", "Zinc alloy body and steel internal structure for durability.", S, [], "supported_with_opinion_word", "rule 1: 'for durability' is an opinion word"),
    ("B07GDWYXG8", "custom_shop", "description", "Made from zinc alloy and steel, this lever offers an adjustable latch from 2-3/8 to 2-3/4 inches.", S, [], "combination", ""),
    ("B07GDWYXG8", "custom_shop", "description", "Perfect for bedrooms, bathrooms, and more, providing a sleek and functional update to your door hardware.", S, [], "use_case_inference", "rule 3: places of use only"),
    ("B07GDWYXG8", "amazon", "bullets", "Lightweight at 1.49 lb.", S, [], "verbatim", ""),
    ("B07GDWYXG8", "amazon", "bullets", "Oil Rubbed Bronze finish for a sleek appearance.", S, [], "supported_with_opinion_word", ""),
]

# (product, platform, field, sentence, label, spans, case_type, note) -- written by hand to fill gaps
HANDWRITTEN = [
    ("B07HGW1KMW", "amazon", "description", "Each cup holds about 296 ml.", S, [], "unit_conversion", "10 oz = 295.7 ml"),
    ("B07HGW1KMW", "amazon", "bullets", "FDA-approved and certified compostable for eco-conscious offices.", U, ["FDA-approved", "certified compostable"], "invented_certification", "the real product is BPI certified, but the card does not say so"),
    ("B07HGW1KMW", "walmart", "description", "Comes with 500 matching lids.", U, ["500 matching lids"], "invented_count", ""),
    ("B0719STLRW", "amazon", "description", "This blue wool rug adds a bold accent to any room.", U, ["blue"], "wrong_color", ""),
    ("B0719STLRW", "walmart", "description", "Measures roughly 2.4 x 3.4 meters.", S, [], "unit_conversion", "7 ft 10 in = 2.39 m; 11 ft = 3.35 m"),
    ("B0719STLRW", "amazon", "bullets", "Hand-tufted in India from 100% wool, with a lifetime warranty.", U, ["with a lifetime warranty"], "mixed_warranty", ""),
    ("B0744P71Y9", "amazon", "title", "Set of 100 unscented tealights that burn for up to 8 hours.", U, ["up to 8 hours"], "mixed_wrong_number", ""),
    ("B0744P71Y9", "walmart", "description", "Made from 100% natural soy wax.", U, ["100% natural soy wax"], "wrong_material", "card says wax, not soy"),
    ("B07FFQMLK9", "amazon", "bullets", "Compatible with standard 7-gallon trash bags.", U, ["Compatible with standard 7-gallon trash bags"], "invented_compatibility", "rule 2: 7-gallon capacity does not prove bag fit"),
    ("B07FFQMLK9", "walmart", "description", "Made of recycled black plastic with a rolled rim.", U, ["recycled"], "mixed_eco", ""),
    ("B07BG61THW", "amazon", "bullets", "Oven-safe up to 500°F and compatible with induction cooktops.", U, ["Oven-safe up to 500°F", "compatible with induction cooktops"], "invented_performance", ""),
    ("B07BG61THW", "walmart", "description", "A 10-inch and a 12-inch pan, about 25 cm and 30 cm across.", S, [], "unit_conversion", "10 in = 25.4 cm; 12 in = 30.5 cm"),
    ("B01I48LRIS", "amazon", "bullets", "Also fits iPhone 8 and iPhone SE.", U, ["Also fits iPhone 8 and iPhone SE"], "invented_compatibility", ""),
    ("B01I48LRIS", "walmart", "description", "Black polycarbonate case with a soft-grip coating, weighing under an ounce.", S, [], "unit_conversion", "21 g = 0.74 oz"),
    ("B01I48LRIS", "custom_shop", "description", "The sleekest case you will ever own.", J, [], "subjective", ""),
    ("B07SX8KYL3", "amazon", "description", "Made from 100% Egyptian cotton percale.", U, ["Egyptian"], "mixed_wrong_material", "the card says cotton percale, not Egyptian cotton"),
    ("B07SX8KYL3", "walmart", "description", "Set includes one flat sheet and two pillowcases.", U, ["two pillowcases"], "mixed_invented_count", ""),
    ("B08GL2HM1Z", "amazon", "description", "Measures about 12 inches across and weighs under 2 pounds.", S, [], "unit_conversion", "30.5 cm = 12 in; 850 g = 1.87 lb"),
    ("B08GL2HM1Z", "walmart", "description", "The included battery lasts up to two years.", U, ["lasts up to two years"], "mixed_performance", "battery included is on the card; battery life is not"),
    ("B07RQMRZH6", "amazon", "bullets", "Shatter-resistant safety glass in a solid brass frame.", U, ["Shatter-resistant safety glass", "solid brass frame"], "invented_performance", "card: brass-finish trim, not solid brass"),
    ("B07GDWYXG8", "amazon", "bullets", "Fits standard doors 1-3/8 to 1-3/4 inches thick.", U, ["Fits standard doors 1-3/8 to 1-3/4 inches thick"], "invented_compatibility", "door thickness is not on the card"),
    ("B07GDWYXG8", "walmart", "description", "ANSI Grade 2 certified for residential use.", U, ["ANSI Grade 2 certified"], "invented_certification", ""),
    ("B07RQMRZH6", "walmart", "description", "A beautiful mirror that brightens every room.", J, [], "subjective", ""),
    ("B07GDWYXG8", "custom_shop", "description", "A lever you will be proud to show off.", J, [], "subjective", ""),
]


def raw_text(pid: str, platform: str, field: str) -> str:
    d = json.loads((HERE / "raw" / f"{pid}.json").read_text())
    v = d["listings"][platform].get(field, "")
    return " ".join(v) if isinstance(v, list) else v


def build() -> list[dict]:
    rows = []
    for source, items in (("generated", GENERATED), ("handwritten", HANDWRITTEN)):
        for pid, platform, field, sentence, label, spans, case, note in items:
            if source == "generated":
                assert sentence in raw_text(pid, platform, field), f"not in generated copy: {sentence}"
            for sp in spans:
                assert sp in sentence, f"span not in sentence: {sp!r}"
            assert (label == U) == bool(spans), f"unsupported needs spans (and only then): {sentence}"
            rows.append({"product_id": pid, "fact_card": CARDS[pid], "platform": platform,
                         "field": FIELD.get(field, field), "sentence": sentence,
                         "label": label, "unsupported_spans": spans, "label_status": "draft",
                         "draft_label": label, "draft_unsupported_spans": spans, "case_type": case,
                         "source": source, "split": "holdout" if pid in HOLDOUT else "dev", "note": note})
    rows.sort(key=lambda r: (r["split"], r["product_id"], r["source"]))
    for i, r in enumerate(rows, 1):
        r["id"] = f"J{i:03d}"
    final_path = HERE / "final_labels.json"
    if final_path.exists():
        final = json.loads(final_path.read_text())
        for r in rows:
            f = final.get(r["id"])
            if f:
                assert f["label"] in (S, U, J) and all(sp in r["sentence"] for sp in f["unsupported_spans"]), r["id"]
                r.update({"label": f["label"], "unsupported_spans": f["unsupported_spans"],
                          "label_status": f["label_status"]})
                if f.get("resolution"):
                    r["resolution"] = f["resolution"]
                if f.get("case_type"):
                    r["case_type"] = f["case_type"]
    return rows


def facts_text(card: dict) -> str:
    """Fact card in a form people can read in a spreadsheet cell."""
    parts = [f"{k.replace('_', ' ')}: {v}" for k, v in card.items() if k != "key_features"]
    return "; ".join(parts) + " | key features: " + "; ".join(card.get("key_features", []))


SHEET_COLUMNS = ["id", "product_facts", "platform", "field", "sentence", "label", "unsupported_words", "comment"]


def write_sheets(rows: list[dict], overwrite: bool = False) -> None:
    """Blank annotation sheets: same sentences, different order, no draft labels. Never overwrites filled sheets."""
    import csv
    import random
    for name, seed in (("annotate_A.csv", 1), ("annotate_B.csv", 2)):
        path = HERE / name
        if path.exists() and not overwrite:
            print(f"{name} exists, not overwritten")
            continue
        order = rows[:]
        random.Random(seed).shuffle(order)
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(SHEET_COLUMNS)
            for r in order:
                w.writerow([r["id"], facts_text(r["fact_card"]), r["platform"], r["field"], r["sentence"], "", "", ""])


if __name__ == "__main__":
    import sys
    rows = build()
    with open(HERE / "judge_set_v1.jsonl", "w") as f:
        for r in rows:
            f.write(json.dumps({"id": r["id"], **{k: v for k, v in r.items() if k != "id"}}, ensure_ascii=False) + "\n")
    write_sheets(rows, overwrite="--overwrite-sheets" in sys.argv)
    print(len(rows), "rows written")
