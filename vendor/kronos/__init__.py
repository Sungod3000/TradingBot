"""Vendored Kronos model code.

Upstream: https://github.com/shiyu-coder/Kronos  (model/ subdirectory)
License: MIT (see upstream repo LICENSE)
Vendored: only the absolute -> relative import in kronos.py was patched;
everything else is upstream-as-is.
"""

from .kronos import KronosTokenizer, Kronos, KronosPredictor

model_dict = {
    'kronos_tokenizer': KronosTokenizer,
    'kronos': Kronos,
    'kronos_predictor': KronosPredictor
}


def get_model_class(model_name):
    if model_name in model_dict:
        return model_dict[model_name]
    else:
        print(f"Model {model_name} not found in model_dict")
        raise NotImplementedError


