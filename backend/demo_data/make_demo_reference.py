"""Builds the SYNTHETIC reference set used only in demo mode (no real data needed to show the features).

Run from the repository root:  python backend/demo_data/make_demo_reference.py
Every record carries "synthetic": true. Never report results computed on this data as experiment results.
"""
import json
import random
from pathlib import Path

OUT = Path(__file__).parent / "reference"
LEAF = "Travel Mugs & Tumblers"
rng = random.Random(42)

GENERIC = [
    "Premium quality stainless steel for everyday use",
    "Keeps drinks cold for 24 hours and hot for 12 hours",
    "Leak-proof lid so you can toss it in your bag",
    "BPA-free and food-grade materials",
    "Easy to clean, dishwasher safe lid",
    "Perfect gift for friends and family",
    "Sweat-free double-wall vacuum insulation",
]
SPECIFIC = [
    "Handle folds flat for storage",
    "Wide mouth fits standard ice cubes",
    "Slim base fits most car cup holders",
    "Powder-coated finish resists chipping",
    "Includes two reusable straws and a cleaning brush",
    "Magnetic slider lid",
    "Silicone bottom pad reduces noise on desks",
    "Laser-etched measurement marks inside",
    "Rotating lid with three positions: straw, sip and closed",
    "Weighs under one pound when empty",
]
CAPS = ["20 oz", "30 oz", "32 oz", "40 oz", "24 oz"]
COLORS = ["Black", "White", "Navy", "Rose", "Sage", "Lavender", "Teal", "Sand"]


def products():
    out = []
    for i in range(24):
        cap = rng.choice(CAPS)
        color = rng.choice(COLORS)
        feats = rng.sample(GENERIC, 4) + rng.sample(SPECIFIC, 1)
        rng.shuffle(feats)
        brand = f"Brand {chr(65 + i % 26)}{i:02d}"
        out.append({
            "asin": f"SYNTH{i:05d}", "title": f"{brand} Insulated Tumbler {cap} with Lid and Straw, {color}",
            "brand": brand, "features": feats,
            "description": f"A {cap} insulated tumbler in {color.lower()}. " + " ".join(feats[:2]),
            "leaf_category": LEAF, "price": f"{rng.randint(15, 45)}.99",
            "rating": round(rng.uniform(3.8, 4.8), 1), "rating_number": rng.randint(50, 20000), "synthetic": True,
        })
    for i in range(6):   # a second category, so category matching has something to reject
        out.append({
            "asin": f"SYNTB{i:05d}", "title": f"Brand W{i:02d} Sports Water Bottle 32 oz, Wide Mouth",
            "brand": f"Brand W{i:02d}", "features": ["Wide mouth", "Carry loop", "BPA-free plastic"],
            "description": "A plastic sports bottle.", "leaf_category": "Water Bottles", "price": "12.99",
            "rating": 4.4, "rating_number": rng.randint(50, 5000), "synthetic": True,
        })
    return out


REVIEW_BITS = [
    ("It fits in my car cup holder perfectly.", 5), ("Does not fit my car cup holder, too wide at the base.", 2),
    ("The lid leaks when tipped over.", 2), ("No leaks so far, great lid.", 5),
    ("The handle is comfortable to carry.", 5), ("Handle feels flimsy.", 2),
    ("Keeps ice all day at the office.", 5), ("Love the color, matte finish looks nice.", 5),
    ("The color faded after a few washes.", 2), ("40 oz is the perfect size for the gym.", 5),
    ("Too heavy when full.", 3), ("Easy to clean.", 4), ("Straw is hard to clean.", 3),
    ("Great for commuting and travel.", 5), ("Big capacity, I refill less often.", 5),
]


def reviews(prods):
    out = []
    for p in prods:
        for text, stars in rng.sample(REVIEW_BITS, 6):
            out.append({"asin": p["asin"], "rating": stars, "text": text, "synthetic": True})
    return out


QUESTIONS = [
    "Which tumbler fits in a car cup holder for my commute?",
    "What is a good large-capacity tumbler with a handle for the gym?",
    "Recommend a leak-resistant tumbler I can carry in a backpack.",
    "Which insulated tumbler keeps drinks cold at the office all day?",
    "I want a 40 oz tumbler with a straw, which one?",
    "Best tumbler for a student who walks between classes?",
    "Which tumbler has a comfortable handle and a matte finish?",
    "Looking for a green tumbler as a gift for a coworker.",
    "What tumbler is easy to clean and fits under a coffee machine?",
    "Which tumbler is light enough to carry all day?",
    "Recommend a stainless steel tumbler for hot coffee on road trips.",
    "Which tumbler has a lid that won't spill in the car?",
]


def questions():
    out = [{"question": q, "leaf_category": LEAF, "kind": "recommendation", "synthetic": True} for q in QUESTIONS]
    out += [{"question": "Is the lid dishwasher safe?", "leaf_category": LEAF, "kind": "other", "synthetic": True}]
    return out


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    prods = products()
    for name, rows in (("products", prods), ("reviews", reviews(prods)), ("questions", questions())):
        (OUT / f"{name}.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n",
                                           encoding="utf-8")
        print(f"{name}: {len(rows)} rows")


if __name__ == "__main__":
    main()
