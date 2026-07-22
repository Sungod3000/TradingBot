"""Post-install self-check, run by install.bat as its final step.

Imports every third-party package the app needs plus the app's own modules,
so a broken install is caught here rather than as a stack trace in the
browser. Exits non-zero if anything required is missing.

The AI forecast extras are reported but never fail the check: they are
optional by design and the app runs without them.
"""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

# install.bat runs us from the project root, but allow direct runs too.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


# (import name, human-readable label)
REQUIRED_PACKAGES = [
    ("streamlit", "Streamlit (UI)"),
    ("plotly", "Plotly (charts)"),
    ("pandas", "pandas"),
    ("numpy", "NumPy"),
    ("sklearn", "scikit-learn"),
    ("talib", "TA-Lib (indicators)"),
    ("backtrader", "Backtrader (backtests)"),
    ("yfinance", "yfinance (market data)"),
    ("requests", "requests"),
    ("lxml", "lxml"),
    ("pytrends", "pytrends (Google Trends)"),
    ("tqdm", "tqdm"),
]

# Own modules: catches syntax errors and missing transitive dependencies
# that a bare package import would not surface.
REQUIRED_APP_MODULES = [
    "config",
    "indicators",
    "strategy",
    "backtest",
    "chart",
    "data_loader",
    "database",
    "forecast",
    "ui",
    "app",
]

OPTIONAL_PACKAGES = [
    ("torch", "PyTorch"),
    ("transformers", "transformers (TimesFM)"),
    ("huggingface_hub", "huggingface_hub"),
    ("einops", "einops (Kronos)"),
]


def _check(module_name: str, label: str) -> str | None:
    """Import module_name; return None on success or the error text on failure."""
    try:
        importlib.import_module(module_name)
    except Exception as exc:  # noqa: BLE001 - any import failure is a failure
        return f"{type(exc).__name__}: {exc}"
    return None


def main() -> int:
    failures: list[tuple[str, str]] = []

    print("      Checking packages ...")
    for module_name, label in REQUIRED_PACKAGES:
        error = _check(module_name, label)
        if error is None:
            print(f"        OK    {label}")
        else:
            print(f"        FAIL  {label} -> {error}")
            failures.append((label, error))

    print("      Checking application modules ...")
    for module_name in REQUIRED_APP_MODULES:
        error = _check(module_name, module_name)
        if error is None:
            print(f"        OK    {module_name}.py")
        else:
            print(f"        FAIL  {module_name}.py -> {error}")
            failures.append((f"{module_name}.py", error))

    installed_optional = [
        label for module_name, label in OPTIONAL_PACKAGES if _check(module_name, label) is None
    ]
    print("      AI forecast models (optional) ...")
    if len(installed_optional) == len(OPTIONAL_PACKAGES):
        print("        OK    installed - Kronos and TimesFM are available")
    elif installed_optional:
        print("        PARTIAL - some AI packages are missing; re-run: install.bat ai")
    else:
        print("        not installed - baseline forecast only (this is fine)")
        print("        add them any time with: install.bat ai")

    if failures:
        print()
        print(f"      {len(failures)} required component(s) failed to load.")
        return 1

    print()
    print("      All required components loaded successfully.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
