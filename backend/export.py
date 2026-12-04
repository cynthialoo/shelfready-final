"""Exports: text, CSV, image ZIP with check reports, HTML product block and schema.org JSON-LD.

Every export records which listing version, fact-card version and rule-profile version it contains.
A listing with must-fix problems is exported only as a draft ("draft_with_warnings"), never as approved.
The CSV is a generic field/value table for copy-paste, not a marketplace upload template.
The JSON-LD contains only facts from the fact card. Google's Product rich results also need offers, review
or aggregateRating data; ShelfReady does not invent prices or ratings, so add them from your shop system.
"""
import csv
import html
import io
import json
import time
import zipfile
from pathlib import Path

from .facts import FactCard, usable_facts
from .platforms import PlatformProfile


def export_status(item: dict, stale: bool) -> str:
    report = item.get("report") or {}
    if stale:
        return "stale (fact card changed after this version; regenerate or re-check)"
    if report.get("must_fix"):
        return "draft_with_warnings"
    return "approved"


def _label(profile: PlatformProfile, key: str) -> str:
    return next((f.label for f in profile.fields if f.key == key), key)


def to_text(items: dict[str, dict], profiles: dict[str, PlatformProfile]) -> str:
    lines = []
    for pid, item in items.items():
        p = profiles[pid]
        lines.append(f"===== {p.name} =====")
        lines.append(f"(version {item['version']}, {item['status']})")
        for key, value in item["fields"].items():
            text = "\n".join(f"  - {v}" for v in value) if isinstance(value, list) else value
            lines.append(f"[{_label(p, key)}]\n{text}\n")
    return "\n".join(lines) or "No listings generated yet."


def to_csv(items: dict[str, dict], profiles: dict[str, PlatformProfile]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["platform", "field", "label", "item", "value", "listing_version", "status"])
    for pid, item in items.items():
        for key, value in item["fields"].items():
            values = value if isinstance(value, list) else [value]
            for i, v in enumerate(values, 1):
                w.writerow([pid, key, _label(profiles[pid], key), i if isinstance(value, list) else "", v,
                            item["version"], item["status"]])
    return buf.getvalue()


def json_ld(card: FactCard, fields: dict, images: list[str]) -> dict:
    f = usable_facts(card)
    title = fields.get("title") or f.get("product_name")
    desc = fields.get("description") or fields.get("short_description") or ""
    data = {"@context": "https://schema.org", "@type": "Product", "name": title, "description": desc}
    if f.get("brand"):
        data["brand"] = {"@type": "Brand", "name": f["brand"]}
    for key, prop in (("model", "model"), ("color", "color"), ("material", "material"), ("category", "category")):
        if f.get(key):
            data[prop] = f[key]
    if f.get("model"):
        data["sku"] = f["model"]
    if f.get("weight"):
        data["weight"] = {"@type": "QuantitativeValue", "description": f["weight"]}
    if f.get("dimensions"):
        data["additionalProperty"] = [{"@type": "PropertyValue", "name": "Dimensions", "value": f["dimensions"]}]
    if f.get("capacity"):
        data.setdefault("additionalProperty", []).append({"@type": "PropertyValue", "name": "Capacity",
                                                          "value": f["capacity"]})
    if images:
        data["image"] = images
    return data


def json_ld_validation(data: dict) -> dict:
    """Syntax/required-field check, and what is still missing for Google Product rich results."""
    problems = [k for k in ("name",) if not data.get(k)]
    rich = [k for k in ("offers", "review", "aggregateRating") if k in data]
    return {"valid_schema_org_product": not problems, "missing_required": problems,
            "rich_result_eligible": bool(rich),
            "note": None if rich else "Add offers (price, availability) or review data from your shop system "
                                      "to be eligible for Google Product rich results. ShelfReady does not invent them."}


def to_html(card: FactCard, fields: dict, images: list[str], ld: dict) -> str:
    e = html.escape
    parts = ['<section class="shelfready-product">']
    if images:
        parts.append(f'  <img src="{e(images[0])}" alt="{e(fields.get("title", ""))}">')
    parts.append(f"  <h1>{e(fields.get('title', ''))}</h1>")
    for key, value in fields.items():
        if key == "title":
            continue
        if isinstance(value, list):
            parts.append("  <ul>" + "".join(f"<li>{e(v)}</li>" for v in value) + "</ul>")
        elif value:
            parts.append(f"  <p>{e(value)}</p>")
    parts.append("</section>")
    parts.append('<script type="application/ld+json">\n' + json.dumps(ld, ensure_ascii=False, indent=2) + "\n</script>")
    return "\n".join(parts)


def report_markdown(product_id: str, items: dict[str, dict], profiles: dict[str, PlatformProfile],
                    images: list[dict], consistency: list[dict]) -> str:
    lines = [f"# ShelfReady check report — product {product_id}", "",
             f"Generated {time.strftime('%Y-%m-%d %H:%M')}. Checks cover the configured rules and the confirmed "
             "fact card; a green result is not a guarantee that a marketplace will accept the listing.", ""]
    for pid, item in items.items():
        r = item.get("report") or {}
        lines += [f"## {profiles[pid].name}", f"- Listing version {item['version']} ({item['source']}), "
                  f"fact card v{item['facts_version']}, rules {item['profile_version']}",
                  f"- Status: **{item['status']}**, score {r.get('score')}, must-fix {r.get('must_fix')}",
                  f"- Scope: {json.dumps(r.get('scope', {}), ensure_ascii=False)}"]
        for i in r.get("issues", []):
            lines.append(f"  - [{i['level']}] {i.get('where', i['field'])}: {i['message']}")
        lines.append("")
    if consistency:
        lines.append("## Cross-platform consistency")
        lines += [f"- {i['message']}" for i in consistency]
        lines.append("")
    if images:
        lines.append("## Images")
        for img in images:
            if img["kind"] == "original":
                continue
            meta = img["meta"]
            status = meta.get("check", {}).get("status") or ("passed" if meta.get("fidelity", {}).get("passed") else "")
            lines.append(f"- {img['kind']} {img['platform'] or ''} {img['method'] or ''}: {status or 'not checked'} "
                         f"{'(placeholder background, not a generated image)' if meta.get('placeholder') else ''}")
    return "\n".join(lines)


def build_zip(product_id: str, card: FactCard, items: dict[str, dict], profiles: dict[str, PlatformProfile],
              images: list[dict], consistency: list[dict], manifest_extra: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("listings.txt", to_text(items, profiles))
        z.writestr("listings.csv", to_csv(items, profiles))
        z.writestr("check_report.md", report_markdown(product_id, items, profiles, images, consistency))
        z.writestr("check_report.json", json.dumps({pid: it.get("report") for pid, it in items.items()},
                                                   ensure_ascii=False, indent=2, default=str))
        z.writestr("fact_card.json", card.model_dump_json(indent=2))
        names = []
        for img in images:
            if img["kind"] == "original":
                continue
            src = Path(img["path"])
            if src.exists():
                name = f"images/{img['platform'] or 'all'}/{img['kind']}_{img['method'] or 'main'}_{img['id']}{src.suffix}"
                z.write(src, name)
                names.append(name)
        for pid, item in items.items():
            if profiles[pid].custom:
                imgs = [n for n in names if f"/{pid}/" in n or "/all/" in n]
                ld = json_ld(card, item["fields"], imgs)
                z.writestr(f"{pid}/product.jsonld", json.dumps(ld, ensure_ascii=False, indent=2))
                z.writestr(f"{pid}/product.html", to_html(card, item["fields"], imgs, ld))
        manifest = {"product_id": product_id, "exported": time.strftime("%Y-%m-%dT%H:%M:%S"),
                    "listings": {pid: {k: it[k] for k in ("version", "source", "facts_version", "profile_version",
                                                          "status")} for pid, it in items.items()},
                    "images": names, **manifest_extra,
                    "csv_note": "Generic field/value table for copy-paste; not a marketplace upload template."}
        z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    return buf.getvalue()
