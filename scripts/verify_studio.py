"""Exercise the standalone studio in a real browser using synthetic sales only."""
import os
import socket
import tempfile
import threading
from pathlib import Path

import uvicorn
from playwright.sync_api import expect, sync_playwright
from run_studio import local_app


def verify():
    with tempfile.TemporaryDirectory(prefix="studio-verification-") as tmp:
        app = local_app(Path(tmp))
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
            server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
            thread = threading.Thread(target=server.run, kwargs={"sockets":[sock]}, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(channel=os.getenv("STUDIO_BROWSER_CHANNEL", "msedge") or None, headless=True)
                    try:
                        page = browser.new_page(viewport={"width":1440,"height":900})
                        errors=[]
                        page.on("pageerror",lambda error: errors.append(str(error)))
                        url = f"http://127.0.0.1:{port}/studio/"
                        page.goto(url)
                        expect(page.get_by_text("Start your workspace")).to_be_visible()
                        page.get_by_role("button",name="Import Data").click()
                        page.locator("#files").set_input_files({"name":"sales.csv","mimeType":"text/csv","buffer":b"order_id,order_date,amount,currency,status,category\nA1,2026-04-01,70,USD,paid,Home\nA2,2026-04-02,30,USD,paid,Home\n"})
                        page.locator("#reviewfiles").click()
                        page.locator("#publish").click()
                        page.locator("#done").click()
                        expect(page.locator("[data-count='100']")).to_have_text("100")
                        page.locator("nav a[href='#sql']").click()
                        page.locator("#template").select_option(label="Revenue by Category (flex_sales_reporting)")
                        page.locator("#run").click()
                        expect(page.get_by_role("cell", name="100", exact=True)).to_be_visible()
                        page.locator("nav a[href='#analyst']").click()
                        page.locator("#question").fill("What is total revenue?")
                        page.locator("#ask button").click()
                        expect(page.get_by_text("Generated SQL", exact=True)).to_be_visible()
                        for key in ("explorer","sql","analyst","pipelines","quality","settings"):
                            page.locator(f"nav a[href='#{key}']").click()
                            expect(page.locator("main h2").first).to_be_visible()
                        second = browser.new_page(viewport={"width":390,"height":844})
                        second.goto(url)
                        expect(second.get_by_text("Start your workspace")).to_be_visible()
                        second.locator("#menu").click()
                        second.locator("nav a[href='#settings']").click()
                        expect(second.get_by_text("Workspace settings")).to_be_visible()
                        assert not errors,errors
                        print("PASS: import, review, publish, KPI, seven views, mobile menu, session isolation")
                    finally:
                        browser.close()
            finally:
                server.should_exit=True
                thread.join(timeout=10)


if __name__ == "__main__":
    verify()
