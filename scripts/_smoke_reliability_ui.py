"""Playwright smoke for the Reliability + Monte Carlo expanders in the Forecast tab.

Uses naive_drift only to keep the run fast (~10s). The full Kronos/TimesFM
sweep would take minutes and is not appropriate for a smoke. The point here
is to prove the expanders render, the run path works end-to-end, and the
four charts appear (headline table, accuracy decay, lead-time decay,
calibration heatmap, MC envelope).
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

URL = "http://localhost:8520"
SHOTS = Path(__file__).resolve().parent / "_screenshots"
SHOTS.mkdir(parents=True, exist_ok=True)


def shot(page, name: str) -> None:
    p = SHOTS / f"{name}.png"
    page.screenshot(path=str(p), full_page=True)
    print(f"  screenshot -> {p.name}")


def wait_for_text(page, needle: str, timeout_s: int = 30) -> bool:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if needle in page.content():
            return True
        page.wait_for_timeout(500)
    return False


def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1600, "height": 1200})
        page.goto(URL, wait_until="networkidle", timeout=60_000)
        page.wait_for_timeout(2000)

        # Load 5y SPY so there's enough data for h=252.
        print("Picking 5Y quick-range button + loading data...")
        page.get_by_role("button", name="5Y", exact=True).click()
        page.wait_for_timeout(800)
        page.get_by_role("button", name="Load data").click()
        page.wait_for_timeout(8000)
        shot(page, "rb-01-loaded")

        # Switch to Forecast tab.
        print("Opening Forecast tab...")
        page.get_by_role("tab", name="Forecast").click()
        page.wait_for_timeout(1500)

        # Open the Reliability expander.
        print("Opening Reliability analysis expander...")
        page.get_by_text("Reliability analysis (multi-horizon backtest)").click()
        page.wait_for_timeout(1000)
        shot(page, "rb-02-expander-open")

        # Trim horizons to something fast for the smoke: just 1, 5, 21.
        print("Reducing horizons to 1,5,21 for speed...")
        horizons_input = page.get_by_role("textbox", name="Horizons (comma-separated)")
        horizons_input.fill("1, 5, 21")
        horizons_input.press("Tab")
        page.wait_for_timeout(500)

        # Smaller bootstrap N too.
        boot_input = page.get_by_role("spinbutton", name="Bootstrap N")
        boot_input.fill("200")
        boot_input.press("Tab")
        page.wait_for_timeout(400)

        # Run the sweep (naive_drift only, set in config -> default).
        print("Running reliability sweep (naive_drift only, 3 horizons, ~5s)...")
        page.get_by_role("button", name="Run reliability sweep").click()
        ok = wait_for_text(page, "Headline metrics with 95% bootstrap CI", timeout_s=45)
        shot(page, "rb-03-sweep-done")
        assert ok, "Headline metrics section did not appear after sweep"
        body = page.content()
        for needle in (
            "MAPE",
            "Accuracy decay",
            "Lead-time decay",
            "Band calibration heatmap",
            "Skill vs naive",
        ):
            assert needle in body, f"missing '{needle}' in rendered sweep view"
        print("  [OK]Reliability sweep rendered: table + 3 charts + heatmap")

        # Monte Carlo expander — new layout: Method selector + per-method controls.
        print("Opening Monte Carlo expander...")
        page.get_by_text("Monte Carlo — path distribution & risk metrics").click()
        page.wait_for_timeout(800)
        shot(page, "rb-04-mc-expander")

        # Historical simulation is the default method. Just hit Run.
        print("Running historical simulation (default IID, 500 paths × 10 bars)...")
        # The Forecast tab also has Horizon (bars) and Number of paths (N) inputs
        # higher up — the MC ones are last in DOM order.
        n_paths_input = page.get_by_role("spinbutton", name="Number of paths (N)").last
        n_paths_input.fill("500")
        n_paths_input.press("Tab")
        page.wait_for_timeout(300)
        horizon_input = page.get_by_role("spinbutton", name="Horizon (bars)").last
        horizon_input.fill("10")
        horizon_input.press("Tab")
        page.wait_for_timeout(300)

        page.get_by_role("button", name="Run historical simulation").click()
        ok = wait_for_text(page, "Path envelope", timeout_s=20)
        shot(page, "rb-05a-hist-sim-done")
        assert ok, "Path envelope did not appear after historical simulation"
        body = page.content()
        assert "Target price" in body, "Target probability widget missing"
        assert "historical simulation" in body, "Path source caption missing 'historical simulation'"
        print("  [OK]Historical simulation rendered (envelope + target prob widget)")

        # Switch method to VaR / CVaR — uses the paths just generated.
        print("Switching to VaR / CVaR view...")
        page.get_by_role("combobox", name="Selected Historical simulation (model-free, recommended)").click()
        page.wait_for_timeout(500)
        page.get_by_role("option", name="VaR / CVaR (uses paths from any method above)").click()
        page.wait_for_timeout(1000)
        shot(page, "rb-05b-var-cvar")
        body = page.content()
        assert "Tail probability" in body, "VaR alpha slider missing"
        # Two metrics: VaR(α) at +N, CVaR(α) at +N
        assert "VaR(" in body and "CVaR(" in body, "VaR/CVaR metrics missing"
        print("  [OK]VaR / CVaR metrics + slider rendered")

        # Switch to a placeholder method - should show the not-implemented warning.
        print("Switching to a placeholder (block bootstrap CIs) to verify the warning...")
        page.get_by_role("combobox", name="Selected VaR / CVaR (uses paths from any method above)").click()
        page.wait_for_timeout(500)
        page.get_by_role("option", name="Block bootstrap CIs (coming soon)").click()
        page.wait_for_timeout(800)
        shot(page, "rb-05c-placeholder")
        body = page.content()
        assert "not implemented yet" in body, "Placeholder warning missing"
        print("  [OK]Placeholder method shows the 'not implemented yet' warning")

        browser.close()
        print("\nReliability UI smoke passed.")
        return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (AssertionError, PWTimeout) as e:
        print(f"\nFAIL: {e}")
        sys.exit(1)
