"""Скриншоти веб-застосунку (Playwright + встановлений Microsoft Edge) -> docs/screenshots/.

Використання:
  python tools/screenshots.py normal     # звичайний стан: плитки, графіки, журнал, діагностика, налаштування
  python tools/screenshots.py alert      # під час навантаження: банер попередження
  python tools/screenshots.py offline    # немає зв'язку з брокером
"""

import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parents[1] / "docs" / "screenshots"
OUT.mkdir(parents=True, exist_ok=True)
URL = "http://localhost:8080/"
PHONE = dict(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True,
             color_scheme="dark", locale="uk-UA")


def open_page(browser, ctx_opts, range_s=None):
    ctx = browser.new_context(**ctx_opts)
    if range_s:
        ctx.add_init_script(f"localStorage.setItem('pcmon.range', '{range_s}')")
    page = ctx.new_page()
    page.goto(URL)
    page.wait_for_selector("#dashboard:not([hidden])", timeout=20000)
    return ctx, page


def shot_el(page, selector, name, pad_top=0):
    # закріплена верхня панель не повинна перекривати блок на знімку
    page.add_style_tag(content=".topbar{position:static !important}")
    el = page.locator(selector).first
    el.scroll_into_view_if_needed()
    page.evaluate(f"window.scrollBy(0, -{pad_top})")
    time.sleep(0.4)
    el.screenshot(path=str(OUT / name))
    print("->", name)


def normal(browser):
    ctx, page = open_page(browser, PHONE, 300)
    time.sleep(12)                                  # кілька ping/pong і нових точок
    page.screenshot(path=str(OUT / "phone_top.png"))
    print("-> phone_top.png")
    shot_el(page, ".charts", "phone_charts.png")
    page.locator("#chartTemp canvas").scroll_into_view_if_needed()
    box = page.locator("#chartTemp canvas").bounding_box()
    page.mouse.move(box["x"] + box["width"] * 0.7, box["y"] + box["height"] / 2)
    time.sleep(0.4)
    shot_el(page, "#chartTemp", "phone_tooltip.png")
    page.mouse.move(5, 5)
    shot_el(page, ".panel", "phone_log.png")
    shot_el(page, ".panel:last-of-type", "phone_diag.png")
    page.evaluate("window.scrollTo(0,0)")
    page.click("#settingsBtn")
    time.sleep(0.5)
    page.screenshot(path=str(OUT / "phone_settings.png"))
    print("-> phone_settings.png")
    ctx.close()

    ctx, page = open_page(browser, dict(viewport={"width": 1280, "height": 900}, device_scale_factor=1.5,
                                        color_scheme="dark", locale="uk-UA"), 900)
    time.sleep(4)
    page.screenshot(path=str(OUT / "desktop_full.png"), full_page=True)
    print("-> desktop_full.png")
    ctx.close()

    ctx, page = open_page(browser, {**PHONE, "color_scheme": "light"}, 300)
    time.sleep(3)
    page.screenshot(path=str(OUT / "phone_light.png"))
    print("-> phone_light.png")
    ctx.close()


def alert(browser):
    ctx, page = open_page(browser, PHONE, 300)
    page.wait_for_selector("#alertBanner:not([hidden])", timeout=180000)
    time.sleep(2)
    page.screenshot(path=str(OUT / "phone_alert.png"))
    print("-> phone_alert.png")
    shot_el(page, "#chartTemp", "phone_alert_chart.png", pad_top=80)
    ctx.close()


def offline(browser):
    ctx = browser.new_context(**PHONE)
    ctx.add_init_script("localStorage.setItem('pcmon.settings', JSON.stringify({url:'ws://localhost:9999'}))")
    page = ctx.new_page()
    page.goto(URL)
    time.sleep(8)
    page.screenshot(path=str(OUT / "phone_offline.png"))
    print("-> phone_offline.png")
    ctx.close()


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "normal"
    with sync_playwright() as p:
        b = p.chromium.launch(channel="msedge")
        {"normal": normal, "alert": alert, "offline": offline}[mode](b)
        b.close()
