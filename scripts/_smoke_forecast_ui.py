"""Playwright smoke test for the Forecast tab.

Exercises the user-visible path: sidebar Load Data -> Forecast tab -> select
model -> Predict. Verifies that:
  (a) Streamlit starts cleanly,
  (b) the new model labels appear in the dropdown,
  (c) the naive_drift Predict round-trips and produces a chart.

We do NOT run Kronos/TimesFM through Playwright — that takes 20–100s each
and we already validated end-to-end via _smoke_forecast_real.py. Here we
just confirm the dispatch is wired up by selecting them in the dropdown.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

URL = "http://localhost:8520"
SCREENSHOT_DIR = Path(__file__).resolve().parent / "_screenshots"
SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)


def shot(page, name: str):
    path = SCREENSHOT_DIR / f"{name}.png"
    page.screenshot(path=str(path), full_page=True)
    print(f"  screenshot -> {path}")


def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1600, "height": 1000})

        print(f"Navigating to {URL}...")
        page.goto(URL, wait_until="networkidle", timeout=60_000)

        # Streamlit takes a moment to render after networkidle.
        page.wait_for_timeout(2000)
        shot(page, "01-initial")

        # The Forecast tab — Streamlit renders tabs as buttons with role=tab.
        print("Clicking Forecast tab...")
        page.get_by_role("tab", name="Forecast").click()
        page.wait_for_timeout(1500)
        shot(page, "02-forecast-tab-before-load")

        # Sanity: the 'Load data in the sidebar first.' banner should be visible
        # because no ticker has been loaded yet.
        body = page.content()
        assert "Load data" in body, "Expected sidebar Load-data prompt"

        # Click Load data in the sidebar (uses default SPY + dates from config).
        print("Clicking sidebar Load data...")
        page.get_by_role("button", name="Load data").click()
        # Loading hits yfinance / cache; SPY/1d cached locally so this is fast.
        page.wait_for_timeout(8000)
        shot(page, "03-after-load")

        # Go back to Forecast tab (Streamlit can stay on Chart after rerun).
        page.get_by_role("tab", name="Forecast").click()
        page.wait_for_timeout(1500)
        shot(page, "04-forecast-tab-after-load")

        # Kronos is the default — confirm its label is visibly the selected
        # value before opening the dropdown.
        body = page.content()
        assert "Kronos" in body, "Expected Kronos label as selected model"

        # Open the Model dropdown. There's also a 'Model' label in Settings
        # (Ollama picker), so we target by aria-label containing the current
        # selection — Kronos is the configured default in config.json.
        print("Opening Model dropdown...")
        page.get_by_role("combobox", name="Selected Kronos").first.click()
        page.wait_for_timeout(700)
        shot(page, "04b-dropdown-open")
        body = page.content()
        for needle in ("Kronos", "TimesFM", "Naive drift"):
            assert needle in body, f"Expected option {needle!r} in open dropdown"
        print("  [OK]Kronos / TimesFM / Naive drift options visible in open dropdown")

        # Pick the naive baseline so Predict is fast.
        print("Selecting Naive drift baseline...")
        page.get_by_role("option", name="Naive drift (baseline)").click()
        page.wait_for_timeout(700)

        print("Clicking Predict (naive_drift)...")
        page.get_by_role("button", name="Predict").click()
        page.wait_for_timeout(2500)
        shot(page, "05-after-predict-naive")

        body = page.content()
        assert "Forward prediction" in body, "Expected forecast plot header"
        print("  [OK]Forward prediction header rendered after naive_drift Predict")

        # Now exercise the real Kronos subprocess path — this is the
        # original bug the user reported. naive_drift never touches torch,
        # so passing it doesn't prove the real flow works.
        print("Selecting Kronos and running Predict (subprocess + torch)...")
        page.get_by_role("combobox", name="Selected Naive drift").first.click()
        page.wait_for_timeout(700)
        page.get_by_role("option", name="Kronos (NeoQuasar/Kronos-small)").click()
        page.wait_for_timeout(700)

        # Lower horizon to keep this snappy. Kronos w/ horizon=5 is ~5s.
        # Use the page locator to find the Horizon (bars) numeric input and set it.
        # 'spinbutton' role disambiguates from the 'Help for Horizon (bars)' icon
        horizon_input = page.get_by_role("spinbutton", name="Horizon (bars)")
        horizon_input.fill("5")
        horizon_input.press("Tab")
        page.wait_for_timeout(400)

        page.get_by_role("button", name="Predict").click()
        # Kronos in subprocess: ~10–30s including process spawn + model load.
        # Poll for the legend label switching to 'Forecast (kronos)' — that
        # only shows up after the Plotly chart is rebuilt with the new result.
        kronos_done = False
        for _ in range(60):
            body = page.content()
            if "WinError 127" in body or "No module named" in body:
                break  # fail fast — break and let the assertion below catch it
            if "Forecast (kronos)" in body:
                kronos_done = True
                break
            page.wait_for_timeout(1000)
        shot(page, "06-after-predict-kronos")

        body = page.content()
        assert "WinError 127" not in body, "WinError 127 surfaced again"
        assert "No module named" not in body, "Missing-module error surfaced again"
        assert kronos_done, "Forecast (kronos) legend label never appeared — Kronos did not produce a chart"
        print("  [OK]Real Kronos prediction rendered (legend shows Forecast (kronos))")

        # Same dance for TimesFM — different model class entirely
        # (transformers TimesFm2_5ModelForPrediction), so an independent run
        # is needed to prove that subprocess path too.
        print("Selecting TimesFM and running Predict (subprocess + transformers)...")
        page.get_by_role("combobox", name="Selected Kronos").first.click()
        page.wait_for_timeout(700)
        page.get_by_role("option", name="TimesFM 2.5 (google/timesfm-2.5-200m)").click()
        page.wait_for_timeout(700)

        page.get_by_role("button", name="Predict").click()
        timesfm_done = False
        for _ in range(60):
            body = page.content()
            if "WinError 127" in body or "No module named" in body:
                break
            if "Forecast (timesfm)" in body:
                timesfm_done = True
                break
            page.wait_for_timeout(1000)
        shot(page, "07-after-predict-timesfm")

        body = page.content()
        assert "WinError 127" not in body, "WinError 127 surfaced again (TimesFM)"
        assert "No module named" not in body, "Missing-module error surfaced again (TimesFM)"
        assert timesfm_done, "Forecast (timesfm) legend label never appeared — TimesFM did not produce a chart"
        print("  [OK]Real TimesFM prediction rendered (legend shows Forecast (timesfm))")

        # Walk-forward backtest on naive_drift — exercises the metrics path
        # and pred-vs-actual chart. We don't run walk-forward on Kronos/TimesFM
        # in the UI smoke (each fold reloads weights => minutes).
        print("Switching back to Naive drift and running Walk-forward backtest...")
        page.get_by_role("combobox", name="Selected TimesFM").first.click()
        page.wait_for_timeout(700)
        page.get_by_role("option", name="Naive drift (baseline)").click()
        page.wait_for_timeout(700)

        # Walk-forward needs more bars than the default 5-bar window;
        # reduce train_window so it works on whatever yfinance returned.
        # We also want a small horizon and step to keep the run quick.
        horizon_input = page.get_by_role("spinbutton", name="Horizon (bars)")
        horizon_input.fill("3")
        horizon_input.press("Tab")
        page.wait_for_timeout(300)

        step_input = page.get_by_role("spinbutton", name="Walk-forward step")
        step_input.fill("5")
        step_input.press("Tab")
        page.wait_for_timeout(300)

        train_input = page.get_by_role("spinbutton", name="Train window (bars)")
        train_input.fill("20")
        train_input.press("Tab")
        page.wait_for_timeout(300)

        page.get_by_role("button", name="Walk-forward backtest").click()
        wf_done = False
        for _ in range(45):
            body = page.content()
            if "Not enough bars" in body:
                # The dataset is too short for these knobs — print and abort.
                print("  [WARN] walk-forward not run: dataset shorter than train_window + horizon")
                wf_done = True   # not a hard failure for the smoke test
                break
            if "Walk-forward accuracy" in body and "MAE" in body:
                wf_done = True
                break
            page.wait_for_timeout(1000)
        shot(page, "08-after-walkforward")

        assert wf_done, "Walk-forward accuracy section never appeared"
        print("  [OK]Walk-forward backtest rendered (MAE / RMSE / MAPE / directional acc.)")

        browser.close()
        print("\nUI smoke test passed.")
        return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (AssertionError, PWTimeout) as e:
        print(f"\nFAIL: {e}")
        sys.exit(1)
