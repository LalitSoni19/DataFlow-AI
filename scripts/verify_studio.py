"""Exercise the local Studio against an isolated warehouse in a real browser."""
import csv
import os
import re
import socket
import tempfile
import threading
from pathlib import Path

import uvicorn
from playwright.sync_api import Page, expect, sync_playwright

from run_studio import local_app

SALES = b"""order_id,order_date,amount,currency,status,category,customer,region
A1,2026-04-01,70,USD,paid,Home,Alice,East
A2,2026-04-02,30,USD,paid,Home,Bob,East
A3,2026-04-03,25,EUR,paid,Books,Carla,West
"""


def navigate(page: Page, route: str) -> None:
    link = page.locator(f"nav a[href='#{route}']")
    link.click()
    expect(link).to_have_attribute("aria-current", "page")


def check_workspace(page: Page) -> None:
    expect(page.get_by_text("Start your workspace")).to_be_visible()
    page.get_by_role("button", name="Import Data").click()
    page.locator("#files").set_input_files({"name": "sales.csv", "mimeType": "text/csv", "buffer": SALES})
    page.locator("#reviewfiles").click()
    page.locator("#publish").click()
    page.locator("#done").click()

    revenue = page.locator(".kpis .card").filter(has_text="Revenue").locator(".number")
    currency = page.get_by_role("combobox", name="Reporting currency")
    currency.select_option("EUR")
    expect(revenue).to_have_text("25")
    currency.select_option("USD")
    expect(revenue).to_have_text("100")
    with page.expect_download() as report:
        page.locator("#report").click()
    assert "100.00" in report.value.path().read_text(encoding="utf8")

    navigate(page, "explorer")
    page.locator("[data-table]").first.click()
    expect(page.locator("#query")).to_have_value(re.compile(r"SELECT \* FROM .+"))
    page.locator("#template").select_option(label="Revenue by Category (flex_sales_reporting)")
    page.locator("#run").click()
    expect(page.get_by_role("cell", name="100", exact=True)).to_be_visible()
    with page.expect_download() as download:
        page.locator("#export").click()
    with download.value.path().open(encoding="utf8", newline="") as result:
        assert float(next(csv.DictReader(result))["total_revenue"]) == 100

    navigate(page, "analyst")
    page.locator("#question").fill("Top 5 customers by region and sort them in decresing order")
    page.locator("#ask button").click()
    expect(page.get_by_text("Generated SQL", exact=True)).to_be_visible()
    expect(page.locator(".answer tbody tr").first).to_contain_text("Alice")
    expect(page.locator(".answer tbody tr").last).to_contain_text("Bob")
    for key in ("color", "fontSize"):
        values = page.locator(".message-text").evaluate_all(
            "(items, key) => items.map(item => getComputedStyle(item)[key])", key
        )
        assert len(set(values)) == 2, (key, values)

    for route in ("explorer", "sql", "analyst", "pipelines", "quality", "settings"):
        navigate(page, route)
        expect(page.locator("main h2").first).to_be_visible()
        page.get_by_role("link", name="DataFlow AI overview").click()
        expect(page.locator(".toolbar h1")).to_have_text("Overview")
    point = page.locator(".trend-point").first
    point.hover()
    expect(page.locator(".trend-detail")).to_have_text("2026-04 · 100 USD")
    page.locator("#orders").click()
    point.focus()
    expect(page.locator(".trend-detail")).to_have_text("2026-04 · 2 orders")
    expect(page.locator(".legend button").first).to_contain_text("Home")

    navigate(page, "pipelines")
    page.locator("#restore").click()
    expect(page.locator("#history option")).to_have_count(2)
    navigate(page, "sql")
    expect(page.locator("#export")).to_be_disabled()
    navigate(page, "analyst")
    expect(page.locator(".message")).to_have_count(0)


def check_mobile(page: Page) -> None:
    expect(page.get_by_text("Start your workspace")).to_be_visible()
    page.locator("#menu").click()
    expect(page.locator("#menu")).to_have_attribute("aria-expanded", "true")
    navigate(page, "settings")
    expect(page.get_by_text("Workspace settings")).to_be_visible()
    page.locator("#menu").click()
    navigate(page, "overview")
    page.locator("#sample").click()
    expect(page.locator(".kpis")).to_be_visible(timeout=30000)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator("#import").click()
    expect(page.locator("#reviewfiles")).to_be_in_viewport()
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog")).to_have_count(0)


def verify() -> None:
    with tempfile.TemporaryDirectory(prefix="studio-verification-") as tmp, socket.socket() as sock:
        app = local_app(Path(tmp))
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}/studio/"
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            with sync_playwright() as pw:
                channel = os.getenv("STUDIO_BROWSER_CHANNEL", "msedge") or None
                browser = pw.chromium.launch(channel=channel, headless=True)
                try:
                    errors = []
                    for viewport, check in [({"width": 1440, "height": 900}, check_workspace),
                                            ({"width": 390, "height": 844}, check_mobile)]:
                        page = browser.new_page(viewport=viewport)
                        page.on("pageerror", lambda error: errors.append(str(error)))
                        page.goto(url)
                        check(page)
                    assert not errors, errors
                finally:
                    browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=10)
    print("Passed Studio import, currencies, reports, SQL, AI, restore, mobile and session isolation.")


if __name__ == "__main__":
    verify()
