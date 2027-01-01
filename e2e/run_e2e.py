# Optional browser test: GPS, photo, owner link, risk simulator (Playwright).
import io
import json
import random
import re
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw, TiffImagePlugin
from playwright.sync_api import sync_playwright

BASE = "http://localhost:5173"
SHOTS = Path(sys.argv[1] if len(sys.argv) > 1 else "e2e/shots")
SHOTS.mkdir(parents=True, exist_ok=True)
OUTLET_A = {"id": "OA0011", "lat": 12.876519, "lng": 79.138094}
OUTLET_B = {"id": "OA0015", "lat": 12.903375, "lng": 79.130052}
results = []


def check(name, ok):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name)


def make_photo(path, seed, lat=None, lng=None):
    rng = random.Random(seed)
    img = Image.new("RGB", (900, 700), (rng.randint(0, 255),) * 3)
    draw = ImageDraw.Draw(img)
    for _ in range(80):
        x, y = rng.randint(0, 900), rng.randint(0, 700)
        draw.rectangle([x, y, x + rng.randint(10, 160), y + rng.randint(10, 160)],
                       fill=tuple(rng.randint(0, 255) for _ in range(3)))
    for i in range(0, 900, 12):
        draw.line([(i, 0), (i, 700)], fill=(0, 0, 0))
    exif = Image.Exif()
    exif[0x8769] = {36867: datetime.now().strftime("%Y:%m:%d %H:%M:%S")}
    if lat is not None:
        rat = TiffImagePlugin.IFDRational

        def dms(v):
            d = int(v)
            m = int((v - d) * 60)
            s = round(((v - d) * 60 - m) * 60 * 100)
            return (rat(d, 1), rat(m, 1), rat(s, 100))
        exif[0x8825] = {1: "N", 2: dms(lat), 3: "E", 4: dms(lng)}
    img.save(path, "JPEG", quality=92, exif=exif)


def sign_in(page, user, password, path="/"):
    page.goto(BASE + path)
    page.fill("input[type=text]", user)
    page.fill("input[type=password]", password)
    page.get_by_role("button", name="Sign in").click()


def open_outlet(page, code):
    page.fill("input[type=search]", code)
    page.locator("section[aria-label=\"Today's Beat\"] ul > li button").first.click()
    page.wait_for_selector("text=Prep card")


def fill_checklist(page):
    page.wait_for_selector("text=Checklist (")
    blocks = page.locator("aside section").filter(has_text="Checklist (")
    for _ in range(6):
        for btn in blocks.locator("button.rounded-full").all()[:0]:
            pass
    items = blocks.locator("> div").all()
    for item in items:
        choice = item.locator("button.rounded-full")
        if choice.count():
            choice.first.click()
        elif item.locator("input[type=date]").count():
            item.locator("input[type=date]").fill("2026-08-10")
        elif item.locator("input[type=number]").count():
            item.locator("input[type=number]").fill("5")
        elif item.locator("input[type=text]").count():
            item.locator("input[type=text]").fill("Share scheme sheet")


tmp = Path("/tmp/fb_photos")
tmp.mkdir(exist_ok=True)
make_photo(tmp / "a.jpg", 1, OUTLET_A["lat"], OUTLET_A["lng"])
make_photo(tmp / "dup.jpg", 2)

errors = []
with sync_playwright() as p:
    browser = p.chromium.launch()

    # 1. Real GPS + fresh geotagged photo (mobile viewport)
    ctx = browser.new_context(
        viewport={"width": 390, "height": 844}, permissions=["geolocation"],
        geolocation={"latitude": OUTLET_A["lat"], "longitude": OUTLET_A["lng"],
                     "accuracy": 8})
    page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append(str(e)))
    sign_in(page, "BDM005", "bdm005@2026")
    page.wait_for_selector("text=Today's Beat")
    open_outlet(page, OUTLET_A["id"])
    check("demo mode is off by default",
          not page.get_by_label("Demo mode (simulate location)").is_checked())
    page.get_by_role("button", name="Check in at this outlet").click()
    page.wait_for_selector("text=Location captured")
    body = page.inner_text("aside")
    check("real GPS captured near the outlet",
          "Location captured" in body and re.search(r"\b[0-9] m from the outlet", body))
    page.set_input_files("input[aria-label='Take storefront photo']",
                         str(tmp / "a.jpg"))
    page.wait_for_selector("text=Fresh, sharp storefront photo attached")
    check("fresh geotagged photo accepted (+10)", True)
    page.screenshot(path=str(SHOTS / "drawer_real_gps_photo.png"))
    fill_checklist(page)
    page.get_by_role("button", name="Submit visit").click()
    page.wait_for_selector("text=Visit logged")
    result_text = page.inner_text("aside")
    check("result lists real dwell and photo reasons",
          "storefront photo" in result_text.lower()
          and "at the counter" in result_text.lower())
    page.screenshot(path=str(SHOTS / "result_real_gps.png"))
    check("no horizontal scroll (mobile)",
          page.evaluate("document.documentElement.scrollWidth<=innerWidth+1"))

    # 2. Demo mode + reused photo + owner link
    page.get_by_role("button", name="Back to beat").click()
    open_outlet(page, OUTLET_B["id"])
    page.get_by_label("Demo mode (simulate location)").check()
    page.locator("aside select").first.select_option(index=3)  # 600 m
    page.get_by_role("button", name="Check in at this outlet").click()
    page.wait_for_selector("text=Checked in (simulated)")
    page.set_input_files("input[aria-label='Take storefront photo']",
                         str(tmp / "a.jpg"))
    page.wait_for_selector("text=already used")
    check("reused photo is detected", True)
    fill_checklist(page)
    page.get_by_role("button", name="Submit visit").click()
    page.wait_for_selector("text=Visit logged")
    check("simulated location is recorded in reasons",
          "simulated" in page.inner_text("aside").lower())
    check("low trust queues an owner confirmation",
          "owner confirmation" in page.inner_text("aside").lower())
    page.screenshot(path=str(SHOTS / "result_demo_reused.png"))

    cred = json.loads(urllib.request.urlopen(
        BASE + "/api/confirmations").read())
    token = cred[0]["token"]
    owner = ctx.new_page()
    owner.goto(BASE + "/confirm/" + token)
    owner.wait_for_selector("text=Did")
    owner.screenshot(path=str(SHOTS / "owner_confirm.png"))
    owner.get_by_role("button", name="No, nobody visited").click()
    owner.wait_for_selector("text=You said no visit happened")
    check("owner link: deny works without any login", True)
    owner.goto(BASE + "/confirm/not-a-real-token")
    owner.wait_for_selector("text=This link cannot be used")
    check("owner link: bad token shows a clear message", True)
    ctx.close()

    # 3. Permission denied
    ctx2 = browser.new_context(viewport={"width": 390, "height": 844})
    d = ctx2.new_page()
    sign_in(d, "BDM005", "bdm005@2026")
    d.wait_for_selector("text=Today's Beat")
    open_outlet(d, OUTLET_A["id"])
    d.get_by_role("button", name="Check in at this outlet").click()
    d.wait_for_selector("text=permission was denied", timeout=15000)
    check("denied location permission gives a clear message", True)
    ctx2.close()

    # 4. Manager: photo in flagged queue, revenue at risk, simulator
    mctx = browser.new_context(viewport={"width": 1440, "height": 900})
    m = mctx.new_page()
    m.on("pageerror", lambda e: errors.append(str(e)))
    sign_in(m, "manager", "manager@2026", "/manager")
    m.wait_for_selector("text=Flagged and low-trust visits")
    m.wait_for_selector("img[alt='Storefront']", timeout=10000)
    check("flagged queue shows the storefront photo", True)
    check("flagged queue marks simulated location",
          "Simulated location" in m.inner_text("body"))
    m.locator("a[aria-label='View storefront photo']").first.click()
    m.wait_for_selector("[role=dialog] img")
    check("photo opens full size", True)
    m.keyboard.press("Escape")
    m.locator("[role=dialog]").click()
    m.get_by_role("link", name="Revenue at risk").click()
    m.wait_for_selector("text=Recovery simulator")
    m.wait_for_selector("text=At risk every month")
    m.screenshot(path=str(SHOTS / "revenue_at_risk.png"), full_page=True)
    before = m.locator("text=Expected recovery").locator("xpath=..").inner_text()
    slider = m.locator("input[type=range]").first
    slider.evaluate("""(el) => {
        const set = Object.getOwnPropertyDescriptor(
            HTMLInputElement.prototype, 'value').set;
        set.call(el, '0');
        el.dispatchEvent(new Event('input', {bubbles: true}));
    }""")
    after = m.locator("text=Expected recovery").locator("xpath=..").inner_text()
    check("simulator starts with a non-zero default recovery",
          "\u20B90\n" not in before.split("EXPECTED RECOVERY")[-1][:12]
          and "0% of at risk" not in before)
    check("simulator reacts to capacity (zero visits recovers nothing)",
          before != after and "\u20B90" in after)
    check("simulator states its assumptions are not measured",
          "not measured" in m.inner_text("body"))
    check("tab is a real URL", m.url.endswith("/manager/risk"))
    m.reload()
    m.wait_for_selector("text=Recovery simulator")
    check("revenue-at-risk survives a refresh", True)
    check("no JS errors", not errors)
    print(errors)
    browser.close()

print("ALL PASS" if all(results) else "FAILURES")
