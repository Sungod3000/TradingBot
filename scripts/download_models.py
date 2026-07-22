"""Pre-download HuggingFace weights for every entry in
`config.forecast.model_registry` whose `downloadable: true`.

Useful when you want the first user-facing prediction to be fast (no
multi-hundred-MB download on the critical path), or when prepping an offline
machine. Files land in ~/.cache/huggingface/hub.

Skips entries marked `downloadable: false` — these are typically either
already-present small variants or models with licenses we don't want to
auto-pull (e.g. CC-BY-NC).

Run:
    python scripts/download_models.py
    python scripts/download_models.py --only kronos_base,timesfm_2_5_200m
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

# Same DLL-order dance as app.py — torch must come up before pandas/numpy
# pull in their MKL DLLs. Harmless if torch isn't installed.
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
try:
    import torch  # noqa: F401
except ImportError:
    pass

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config


def fetch(repo: str) -> None:
    """Use huggingface_hub.snapshot_download to pull every file in the repo."""
    from huggingface_hub import snapshot_download
    # ASCII-only output: Windows cmd defaults to cp1252 and crashes on unicode arrows.
    print(f"  -> snapshot_download({repo}) ...")
    t0 = time.time()
    path = snapshot_download(repo)
    print(f"     done in {time.time() - t0:.1f}s -> {path}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--only", default="",
                    help="Comma-separated registry keys to fetch (default: all downloadable).")
    ap.add_argument("--list", action="store_true",
                    help="Print the registry and exit without downloading.")
    args = ap.parse_args()

    cfg = config.load()
    registry = cfg.get("forecast", {}).get("model_registry", {})
    # Drop the meta-comment key.
    registry = {k: v for k, v in registry.items() if not k.startswith("_")}

    if args.list:
        print(f"{'KEY':<25} {'PARAMS (M)':>12}  {'DL':>4}  {'LICENSE':<15}  REPO")
        for k, v in registry.items():
            print(f"{k:<25} {v.get('params_m', '?'):>12}  {str(v.get('downloadable', False)):>4}  "
                  f"{v.get('license', '?'):<15}  {v.get('repo')}")
        return 0

    requested = [s.strip() for s in args.only.split(",") if s.strip()] or list(registry.keys())
    missing = [k for k in requested if k not in registry]
    if missing:
        print(f"Unknown registry keys: {missing}")
        print(f"Available: {list(registry.keys())}")
        return 1

    to_fetch: list[tuple[str, str]] = []
    for k in requested:
        v = registry[k]
        if not v.get("downloadable", False):
            print(f"[skip] {k}: downloadable=false in registry. note={v.get('note', '')}")
            continue
        to_fetch.append((k, v["repo"]))

    if not to_fetch:
        print("Nothing to do.")
        return 0

    # Also grab the Kronos tokenizer if any Kronos variant was requested.
    if any(k.startswith("kronos") for k, _ in to_fetch):
        to_fetch.append(("kronos_tokenizer", "NeoQuasar/Kronos-Tokenizer-base"))

    print(f"Fetching {len(to_fetch)} repo(s):")
    for k, repo in to_fetch:
        print(f"\n[{k}] {repo}")
        try:
            fetch(repo)
        except Exception as e:
            print(f"  FAIL: {e!r}")
    print("\nDone.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
