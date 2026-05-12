"""Drive the running Streamlit app with Playwright to capture a hero screenshot.

Assumes the app is already running at the URL below (default port from start.bat).
Run after `start.bat` is up:
    python scripts/capture_screenshot.py
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = "http://localhost:8520"
OUT_PATH = Path(__file__).parent.parent / "docs" / "screenshot.png"


def main() -> int:
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1600, "height": 1000}, device_scale_factor=1)
        page = context.new_page()

        print(f"[screenshot] Navigating to {URL}...")
        page.goto(URL, wait_until="networkidle", timeout=30_000)
        page.wait_for_load_state("networkidle")
        time.sleep(2)  # Streamlit's first render needs a beat after networkidle.

        print("[screenshot] Clicking 'Load data'...")
        page.get_by_role("button", name="Load data").click()
        # Wait for the candlestick chart to appear (Plotly draws an svg).
        page.wait_for_selector("div.js-plotly-plot", timeout=60_000)
        time.sleep(2)

        print("[screenshot] Clicking 'Run backtest'...")
        page.get_by_role("button", name="Run backtest").click()
        # Wait for metric cards to render (they appear only after a successful backtest).
        page.wait_for_selector("text=/Return/i", timeout=60_000)
        time.sleep(3)

        # Streamlit puts toast status messages on screen — give them time to fade.
        time.sleep(2)

        print(f"[screenshot] Saving full-page PNG -> {OUT_PATH}")
        page.screenshot(path=str(OUT_PATH), full_page=True)
        browser.close()

    size_kb = OUT_PATH.stat().st_size / 1024
    print(f"[screenshot] OK ({size_kb:.0f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
