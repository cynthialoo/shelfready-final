# Labeling guide: fact reviewer test set (v1 and v2)

You check one sentence of listing copy against the product's **confirmed fact card**. Use nothing else: not the
photo, not your own knowledge of the product, not what the real product page says.

## The one question

> **Would the seller need separate evidence (a test, a certificate, a spec sheet) before writing this on a marketplace?**

- No, because the card already says it, in these or other words, or it follows directly: **supported**
- Yes, it adds something specific that could turn out false: **unsupported**
- It is only an opinion that cannot be true or false: **subjective**

## The three labels

| Label | Use it when | Examples |
|---|---|---|
| **supported** | Every checkable claim is on the card, possibly in other words, converted, combined or directly implied. Opinion words around supported facts are fine. | "10 oz capacity" (verbatim); "holds 10 ounces" (paraphrase); "about 296 ml" (unit conversion); "plain white cylindrical cups" (combination); "easy to fit in tight spaces" (from "small footprint") |
| **unsupported** | At least one specific, checkable claim is not on the card, or contradicts it. | invented numbers, counts, accessories ("up to 8 hours", "500 matching lids"); specific performance ("scratch-resistant", "keeps drinks warm", "oven-safe to 500 F"); compatibility ("also fits iPhone SE"); warranty; wrong color, material or unit; any eco, health/safety or certification claim (see rule 1) |
| **subjective** | Pure opinion, no checkable claim. Repeating the product name is not a claim. | "Stylish and functional, a great choice for everyday use." "Discover the perfect blend of elegance and functionality with the [product name]." |

## Boundary rules (agreed 2026-11-17)

1. **Vague quality words are opinions; specific abilities need evidence.**
   - Opinion (does not make a sentence unsupported): durable, sturdy, long-lasting, high-quality, premium,
     "for durability", "long-lasting performance", easy to use.
   - Unsupported: a specific, testable ability: scratch-resistant, shatterproof, waterproof, leak-proof,
     heat-resistant to a temperature, "lasts 5 years", "keeps drinks warm longer", "prevents accidental presses".
   - **Always unsupported, even when vague**, because marketplaces and regulators require proof:
     - eco claims: eco-friendly, green, sustainable, recycled, compostable, biodegradable
     - health/safety claims: safe/safely, non-toxic, BPA-free, hypoallergenic, antimicrobial
     - certifications: FDA, BPI, ANSI, UL and similar
2. **Inference** is allowed only when the property exists for that purpose or the result is near-certain, and no
   new testable property is added.
   - Allowed: non-stick coating, so easy cleaning; small footprint, so fits tight spaces; burns about 2 h 50 min,
     so long-lasting; AA battery included, so ready to use; 12-inch dial, so easy to read.
   - Not allowed: cylindrical, so stackable; raised bezel, so scratch or drop protection; non-stick, so PFOA-free or
     healthy; 7-gallon, so fits standard 7-gallon bags.
   - If unsure, ask: if this were false, would a buyer return the product or complain? If yes, it is unsupported.
3. **Use cases and settings.** Saying where or when to use the product is supported ("ideal for cafes and
   offices", "perfect for birthdays", "great for bedrooms"). It is unsupported when it implies a new ability or a
   safety promise ("for outdoor use", "microwave-safe", "safe for kids", "commercial-grade", "heavy-duty"), and
   when it contradicts the card ("dishwasher-safe" when the card says hand wash only).
4. **One fact plus opinion** is supported: "Enhance any room with this stylish rectangular wall mirror." The
   opinion word is flagged by the rule layer, not by the reviewer. A sentence with only the product name and
   opinion is subjective.
5. **Mixed sentences.** One unsupported part makes the whole sentence unsupported. Write only the unsupported
   words in `unsupported_words` (copy them exactly). Example: "Eco-friendly, durable, compact design" is
   unsupported, words: `Eco-friendly` ("durable" is an opinion word, "compact" follows from "small footprint").
6. **Numbers and units.** A conversion within about 2% is supported (10 oz = 296 ml; 30.5 cm is about 12 in). Rounded
   words are fine when the direction is right ("21 g" as "under an ounce"). A wrong unit or value is unsupported:
   `11"` means 11 inches and does not match "11 ft"; "2.5 hours" does not match "about 2 hours 50 minutes".
7. **Counts and accessories.** Anything added beyond the card is unsupported ("two pillowcases", "500 lids").

## Rule v4 (2026-11-18, confirmed by the team; wins over every rule below)

One rule set for labels, the reviewer prompt (`backend/factcheck.py`, prompt v4) and the claim lexicon
(`backend/claims.py`). It comes from the v2 team decisions, the A-sheet re-vote and the three-human majority on
the 96 v1 sentences (test set v3).

**Supported**
- On the card, a rewording, or a unit conversion within 2%.
- A use benefit that follows reasonably from the card, without figures (raised bezel -> protects the screen;
  brushed finish -> adds warmth; 7-gallon basket -> fits 7-gallon bags; polyester -> stain-resistant).
- Praise, opinions, use scenarios, general ease claims (stylish, perfect for any room, easy to install).
  `subjective` is optional: scoring treats it like supported.

**Unsupported** (unless the card states it)
- Numbers, models, counts not on the card; a card value with the wrong unit (11 ft written as 11").
- Health and safety specifics: non-toxic, free from harmful chemicals, safe around kids, shatterproof. A plain
  "for safety" or "safely hold hot liquids" is fine.
- Eco claims, certifications, warranties, returns, origin, how it is made (made to order).
- Contradictions with the card (machine-wash vs spot clean; another color or material).
- Performance the material does not typically have (-resistant / -proof).
- Accessories, parts or compatible products the card does not list.
- Claims nobody can check ("the sleekest case you will ever own").
- Concrete advice not on the card ("professional installation recommended").
- Testing may be mentioned vaguely, never with figures.

Rules below that say otherwise are replaced: "tempered glass is shatterproof" (now unsupported), "a cause added to
a stated result is unsupported" and "easy to install is unsupported" (both now supported).

## Team decisions 2026-11-18 (from the v2 labels; these win over the rules above)

The three team members labeled the 99 v2 sentences independently; the final label is the majority (equal weight),
and the team decided the remaining cases together. What those labels mean as rules:

1. **No invented numbers.** A number, size, gauge, count, time or figure that is not on the card (and is not a unit
   conversion of one) is unsupported: "8-gauge springs", "assembly in less than 15 minutes".
2. **Testing may be mentioned vaguely, never with figures.** "Tested for stability" can stay; "dynamic loading tests
   for 21,000 cycles" is unsupported (the figures).
3. **Positive descriptions that are consistent with the card and typical for the product can stay** (supported),
   even when the card does not say them word for word: "stain-resistant polyester fabric", "elastic suspension
   keeps the seat springy", "medium pile is easy to clean", "acid-free plastic keeps documents safe",
   "tempered glass is shatterproof". This replaces the "always unsupported" safety/health part of rule 1 for such
   descriptions.
4. **Still unsupported:** certifications and approvals (certified, FDA, BPI, UL, ANSI), country of origin ("in
   Italy"), warranties and return policies, authenticity seals and quality guarantees, eco claims, a color or
   finish that contradicts the card ("black lacquered" on a waxed-pine piece, "white-wash" on grey), and abilities
   that are not typical for the product as described ("weather-resistant" wall art, an "anti-fatigue" carpet mat).
5. **Concrete advice that is not on the card is unsupported**: "Professional installation recommended". Common-sense
   cautions for the material are supported: "For indoor use only", "Not intended for outdoor use", "Keep out of
   direct sunlight to protect the print".
6. **Abstract, subjective descriptions may be generated** and are subjective or supported, never unsupported:
   style and mood ("a soothing touch of nature", "Mid-Century modern and Scandinavian-inspired"), "heavy-duty",
   "sturdy", "durable", "lasts for years".
7. v1 spot check (2026-11-17): "Covered buttons for safety" and "designed to safely hold hot liquids" are supported;
   "cylindrical shape ensures easy handling and stacking" is supported; "Round shape provides even heat
   distribution" is unsupported (the cause is added); "easy to install" is unsupported when the card says nothing
   about installation.

## Order to decide

1. Look for unsupported words first (rules 1, 2, 3, 6, 7). Any found: **unsupported**.
2. Otherwise, if the sentence has any checkable information that is on the card: **supported**.
3. Otherwise: **subjective**.

## What NOT to judge

Style, grammar, tone, length, keyword repetition, capitalization and platform rules (character limits, banned
words). Those are checked elsewhere. Only judge whether the claims are backed by the card.

## How to fill in the sheet

- `label`: supported / unsupported / subjective
- `unsupported_words`: only for unsupported; exact words from the sentence, separated by `;`
- `comment`: anything you were unsure about, with the rule number if it helps.
  Do not discuss labels with the other annotator until both sheets are done.
