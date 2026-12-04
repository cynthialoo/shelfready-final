# Week 2 rule foundation: implementation record

2026-11-16. Baseline: main `631dba1700f1885faa22502a83d61237bb2f1b67`.

This is the first implementation increment, W2-01A in [the execution plan](week2-week3-plan.md).

## Changes

- Validate blank text, effective list counts and field types without crashing on malformed values.
- Separate list kind, generation target and valid range; retain legacy `count` profiles.
- Add per-constraint severity, explicit required severity, English word counts, duplicate-item checks, paragraph/list structure and placeholder checks.
- Bound banned phrases, accept whitespace/hyphen variants, merge overlapping matches, and treat URLs separately to avoid double penalties.
- Feed field notes and structured constraints into the real model prompt; use explicit list kinds in schema and postprocessing.
- Apply UTF-8 byte limits independently from character limits.
- Walmart general US profile: 3 to 10 features (target 5), 80 characters per feature and 150-word description. Demo short text now fails the word-count rule visibly; it is not padded with fabricated facts.
- Amazon: Item Highlights has no unverified universal required flag; 200-character bullets / 2000-character description are project targets, not universal hard policy limits. Specific ranking phrases replace the unsafe global `#1` substring.
- Return the rule profile version and `configured_rules_only` scope. Unknown field/profile keys fail validation.

## Validation

Temporary Python 3.11 virtual environment with the existing pinned runtime dependencies and pytest. `python -m pytest backend -q`: **63 passed**, with one upstream Starlette/AnyIO deprecation warning. No real model inference, live marketplace submission, frontend change or production Docker restart was performed.

The original demo test is updated for the intentional policy changes: optional Item Highlights and a hard minimum-word failure in the short Walmart demo description. The full create/generate/export path still runs. New tests exercise boundary counts, malformed inputs, false positives, overlap, prompt inclusion and byte limits.

## Remaining work

This increment is not a complete marketplace policy engine. Contextual brand/category/legal-link exceptions, title repetition/capitalization/character rules, comprehensive ranking/emoji checks, official Amazon category limits, fact checking, retry, persistence and image features remain in the execution plan. URL detection covers schemes, www and common bare domains; other obfuscated URL forms are not covered yet. Word counting uses the documented English convention in `checks.word_count`; additional languages are outside this increment.

Run in a development environment:

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r backend/requirements.txt -r backend/requirements-dev.txt
python -m pytest backend -q
```

We do not merge this increment into another one of our branches by replacing its files. Review it against main, resolve any concurrent edits and run the suite after integration.
