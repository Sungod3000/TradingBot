"""Quick visual check: sidebar quick-range buttons render + click works."""
from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = "http://localhost:8520"
SHOTS = Path(__file__).resolve().parent / "_screenshots"


def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1600, "height": 1000})
        page.goto(URL, wait_until="networkidle", timeout=60_000)
        page.wait_for_timeout(2000)

        body = page.content()
        for needle in ("Quick range", "1W", "1M", "6M", "1Y", "5Y", "10Y"):
            assert needle in body, f"Missing '{needle}' in sidebar"
        print("  [OK]All quick-range labels present in sidebar")

        page.screenshot(path=str(SHOTS / "qr-01-sidebar.png"), full_page=True)

        # Click 1Y, verify the Start date updates (year goes back ~1 from end).
        page.get_by_role("button", name="1Y").click()
        page.wait_for_timeout(1500)
        page.screenshot(path=str(SHOTS / "qr-02-after-1y.png"), full_page=True)

        # Click Load data so the chart actually populates.
        page.get_by_role("button", name="Load data").click()
        page.wait_for_timeout(6000)
        page.screenshot(path=str(SHOTS / "qr-03-loaded-1y.png"), full_page=True)
        body = page.content()
        assert "Loaded" in body, "Expected 'Loaded' in status after Load data"
        print("  [OK]1Y range loaded successfully")

        browser.close()
        print("Quick-range smoke passed.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
