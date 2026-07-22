"""Diagnose why `import torch` fails silently in the equity-research env."""
import sys
print("python:", sys.executable)
print("version:", sys.version)
try:
    import torch
    print("torch:", torch.__version__)
except BaseException as e:
    import traceback
    traceback.print_exc()
    print("ERR_REPR:", repr(e))
