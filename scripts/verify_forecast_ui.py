"""Headless Playwright check: open each tab, click Predict, screenshot."""

from __future__ import annotations

from pathlib import Path

from playwright.sync_api import sync_playwright

OUT_DIR = Path(__file__).parent.parent / "data" / "screenshots"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def main() -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 1600, "height": 1000})
        page = ctx.new_page()

        console_log = []
        page.on("console", lambda msg: console_log.append(f"[{msg.type}] {msg.text}"))

        print("Navigating to http://localhost:8501 ...")
        page.goto("http://localhost:8501", wait_until="networkidle", timeout=60_000)
        page.wait_for_selector("text=Trading Research Workbench", timeout=30_000)
        page.screenshot(path=str(OUT_DIR / "01_initial.png"), full_page=True)
        print(f"  saved 01_initial.png")

        # Tabs are role=tab in Streamlit
        for tab_name, fname in [
            ("Chart", "02_tab_chart_empty.png"),
            ("Signals", "03_tab_signals_empty.png"),
            ("Forecast", "04_tab_forecast_empty.png"),
        ]:
            tab = page.get_by_role("tab", name=tab_name)
            if tab.count() == 0:
                # fallback: match by partial text (Forecast tab has ⓘ suffix)
                tab = page.locator(f"div[role='tab']:has-text('{tab_name}')")
            tab.first.click()
            page.wait_for_timeout(700)
            page.screenshot(path=str(OUT_DIR / fname), full_page=True)
            print(f"  saved {fname}")

        # Click "Load data" in the sidebar with the default ticker
        print("Clicking Load data ...")
        load_btn = page.get_by_role("button", name="Load data")
        load_btn.click()
        page.wait_for_timeout(8000)  # wait for yfinance download
        page.wait_for_load_state("networkidle", timeout=60_000)
        page.screenshot(path=str(OUT_DIR / "05_after_load.png"), full_page=True)
        print("  saved 05_after_load.png")

        # Switch to Forecast tab and click Predict
        forecast_tab = page.get_by_role("tab", name="Forecast")
        if forecast_tab.count() == 0:
            forecast_tab = page.locator("div[role='tab']:has-text('Forecast')")
        forecast_tab.first.click()
        page.wait_for_timeout(700)
        page.screenshot(path=str(OUT_DIR / "06_forecast_tab.png"), full_page=True)
        print("  saved 06_forecast_tab.png")

        print("Clicking Predict ...")
        page.get_by_role("button", name="Predict").click()
        page.wait_for_timeout(3000)
        page.wait_for_load_state("networkidle", timeout=30_000)
        page.screenshot(path=str(OUT_DIR / "07_forecast_predicted.png"), full_page=True)
        print("  saved 07_forecast_predicted.png")

        print("Clicking Walk-forward backtest ...")
        page.get_by_role("button", name="Walk-forward backtest").click()
        page.wait_for_timeout(5000)
        page.wait_for_load_state("networkidle", timeout=60_000)
        page.screenshot(path=str(OUT_DIR / "08_walk_forward.png"), full_page=True)
        print("  saved 08_walk_forward.png")

        # Print any console errors
        errors = [m for m in console_log if m.startswith("[error]")]
        if errors:
            print("\nConsole errors:")
            for e in errors:
                print(" ", e)
        else:
            print("\nNo console errors.")

        browser.close()


if __name__ == "__main__":
    main()
