"""Subprocess entry point for the heavy AI forecasters.

We run Kronos / TimesFM in a separate Python process so the Streamlit
process never has to load torch. This sidesteps a Windows DLL collision:
TA-Lib and torch each bundle their own OpenMP / MKL runtime, and loading
both into one process can crash it silently. (Originally hit with the
conda-forge TA-Lib build; the pip wheels bundle OpenMP the same way, so the
isolation is still what keeps this safe.) With this runner, torch loads
fresh in its own process
where it can claim DLL load order, and Streamlit never imports torch.

CLI:
    python -m forecast_runner --model kronos --input PICKLE_IN --output PICKLE_OUT --horizon N

Both files are read/written as pickle with protocol 5. Input is a DataFrame.
Output is a dict with keys: predictions (Series), lower (Series), upper (Series),
model_name (str). The parent process reconstructs a ForecastResult.
"""
from __future__ import annotations

import os

# Two things have to happen before pickle.load is invoked: defuse the
# OpenMP duplicate-runtime abort, and import torch *first*. Pickle-loading
# a DataFrame brings numpy/pandas (and their bundled MKL DLLs) into the
# process; if that happens before torch imports, torch's own DLLs can't
# resolve their symbol versions and crash with WinError 127. Importing
# torch here, at the top of the runner, claims DLL load order.
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
import torch  # noqa: F401, E402

import argparse
import pickle
import sys
import traceback
from pathlib import Path


def _run(model_name: str, df, horizon: int):
    # Import here so the CLI's --help works without torch installed.
    if model_name == "kronos":
        from forecast_kronos import predict_kronos
        return predict_kronos(df, horizon)
    if model_name == "timesfm":
        from forecast_timesfm import predict_timesfm
        return predict_timesfm(df, horizon)
    raise ValueError(f"forecast_runner: unknown model {model_name!r}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--model", required=True, choices=["kronos", "timesfm"])
    ap.add_argument("--input", required=True, help="Pickle path of OHLCV DataFrame")
    ap.add_argument("--output", required=True, help="Pickle path to write result dict to")
    ap.add_argument("--horizon", required=True, type=int)
    args = ap.parse_args()

    in_path = Path(args.input)
    out_path = Path(args.output)
    with in_path.open("rb") as f:
        df = pickle.load(f)

    try:
        result = _run(args.model, df, args.horizon)
    except Exception:
        payload = {"error": traceback.format_exc()}
        with out_path.open("wb") as f:
            pickle.dump(payload, f, protocol=5)
        return 1

    payload = {
        "predictions": result.predictions,
        "lower": result.lower,
        "upper": result.upper,
        "model_name": result.model_name,
    }
    with out_path.open("wb") as f:
        pickle.dump(payload, f, protocol=5)
    return 0


if __name__ == "__main__":
    sys.exit(main())
