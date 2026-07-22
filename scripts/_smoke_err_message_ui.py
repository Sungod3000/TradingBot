"""Confirm the verbose 'Not enough bars' message renders correctly in Streamlit.

Loads a tiny window (1W = ~5 bars), clicks Run reliability sweep at the
default 7-horizon sweep, and asserts the new helpful breakdown is visible.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

URL = "http://localhost:8520"
SHOTS = Path(__file__).resolve().parent / "_screenshots"


def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1600, "height": 1400})
        page.goto(URL, wait_until="networkidle", timeout=60_000)
        page.wait_for_timeout(2000)

        # 1W = ~5 trading days, deliberately too few.
        page.get_by_role("button", name="1W", exact=True).click()
        page.wait_for_timeout(600)
        page.get_by_role("button", name="Load data").click()
        page.wait_for_timeout(6000)

        page.get_by_role("tab", name="Forecast").click()
        page.wait_for_timeout(1500)
        page.get_by_text("Reliability analysis (multi-horizon backtest)").click()
        page.wait_for_timeout(800)

        # Use defaults (which include horizon=252 → guaranteed failure on 1W).
        page.get_by_role("button", name="Run reliability sweep").click()

        # Wait for the verbose error to render.
        deadline = time.time() + 15
        err_visible = False
        while time.time() < deadline:
            body = page.content()
            if "Need at least" in body and "Shortfall" in body:
                err_visible = True
                break
            page.wait_for_timeout(500)

        page.screenshot(path=str(SHOTS / "err-not-enough-bars.png"), full_page=True)
        assert err_visible, "Verbose 'Not enough bars' error did not appear"
        body = page.content()
        for needle in (
            "Not enough bars for reliability sweep",
            "Loaded:",
            "Need at least",
            "Shortfall",
            "Fix any one of",
            "5Y / 10Y quick-range",
        ):
            assert needle in body, f"missing '{needle}' in verbose error"
        print("  [OK]Verbose 'Not enough bars' error rendered with all expected sections")

        browser.close()
        return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (AssertionError, PWTimeout) as e:
        print(f"FAIL: {e}")
        sys.exit(1)
