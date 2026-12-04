"""Demo-mode UI walk-through of ShelfReady: photo/text -> fact card -> platforms -> edit (keep + partial regenerate,
scene images, save) -> check & export. Screenshots and console errors go to /tmp/e2e/shots."""
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path("/tmp/e2e/shots")
OUT.mkdir(parents=True, exist_ok=True)
URL = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:5173/"
log, errors = [], []


def shot(page, name):
    page.screenshot(path=str(OUT / f"{name}.png"), full_page=True)
    log.append(f"shot {name}")


def wait_idle(page, timeout=120000):
    page.wait_for_timeout(300)
    page.wait_for_selector("p.busy", state="detached", timeout=timeout)
    err = page.locator("p.error")
    if err.count():
        errors.append("UI error: " + err.first.inner_text())


with sync_playwright() as p:
    b = p.chromium.launch()
    page = b.new_page(viewport={"width": 1280, "height": 900})
    page.on("console", lambda m: errors.append(f"console {m.type}: {m.text}") if m.type in ("error",) else None)
    page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
    page.goto(URL)
    page.wait_for_selector("text=Extract fact card")
    page.fill("textarea", "Rectangular wall mirror with brass trim. 24 x 36 in, 9.5 lb. Glass and metal frame. "
                          "Hangs vertically or horizontally.")
    inputs = page.locator("label:has-text('Brand') input")
    inputs.fill("Amazon Basics")
    page.click("text=Extract fact card")
    wait_idle(page)
    page.wait_for_selector("text=Product fact card")
    shot(page, "1_facts")
    btn = page.locator("button:has-text('Confirm all filled values')")
    if btn.is_enabled():
        btn.click()
    # fill anything still empty that identity needs
    for label, value in [("Product name", "Rectangular Wall Mirror 24 x 36 in"), ("Category", "Wall Mirror")]:
        row = page.locator(f".fact:has(.fact-label:text-is('{label}')) input")
        if row.count() and not row.first.input_value():
            row.first.fill(value)
    for b_ in page.locator(".fact button:has-text('Confirm')").all():
        b_.click()
    page.click("text=Save fact card and continue")
    wait_idle(page)
    shot(page, "2_platforms")
    for name in ("Amazon", "Walmart"):
        cb = page.locator("button.card-hit").filter(has_text=name).first
        if cb.get_attribute("aria-checked") != "true":
            cb.click()
    page.locator("label:has-text('Also make a main image') input").check()
    page.click("button:text-is('Generate')")
    wait_idle(page, 300000)
    page.wait_for_selector("text=Save changes and check", timeout=60000)
    shot(page, "3_edit")

    # tick Keep on the first list item, regenerate the rest, the kept text must stay the same
    rows = page.locator(".item-row")
    first_text = rows.first.locator("input[type=text], textarea").first.input_value() if rows.count() else ""
    rows.first.locator("label.keep input").check()
    regen = page.locator("button:has-text('ticked, rewrite the other')")
    log.append("keep button: " + regen.inner_text())
    regen.click()
    wait_idle(page, 300000)
    after = page.locator(".item-row").first.locator("input[type=text], textarea").first.input_value()
    log.append(f"kept item unchanged: {after == first_text} ({first_text[:50]!r})")
    if after != first_text:
        errors.append("kept item changed after partial regenerate")
    shot(page, "4_partial")

    # Walmart tab
    page.locator(".tabs button, button").filter(has_text="Walmart").first.click()
    page.wait_for_timeout(500)
    shot(page, "5_walmart")

    # images panel: scene images
    imgs = page.locator("button").filter(has_text="Images")
    if imgs.count():
        imgs.first.click()
        page.wait_for_timeout(300)
        sb = page.locator("button:has-text('Generate scene images')")
        if sb.count():
            sb.click()
            page.wait_for_timeout(1500)
            wait_idle(page, 300000)
            page.wait_for_timeout(4000)
        shot(page, "6_scenes")
    else:
        log.append("no Images panel button found")

    # edit a field, save and check
    page.locator("button").filter(has_text="Copy").first.click() if page.locator("button").filter(has_text="Copy").count() else None
    ta = page.locator(".item-row textarea, .item-row input[type=text]").last
    ta.fill(ta.input_value() + " Easy to hang.")
    page.click("text=Save changes and check")
    wait_idle(page)
    shot(page, "7_saved")
    page.click("text=Go to check & export")
    wait_idle(page)
    shot(page, "8_export")
    log.append("export buttons: " + json.dumps([x.inner_text() for x in page.locator("section button").all()][:10]))
    b.close()

print("\n".join(log))
print("ERRORS:" if errors else "no errors")
print("\n".join(errors))
