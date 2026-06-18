"""Load / save the central config.json.

The file keeps "//"-prefixed documentation keys for humans; we strip them from
the in-memory view so they never leak into runtime logic, and we never write
them back unless they were already there (we preserve the file as-is on save
of a full object passed by the UI).
"""
import json

from .paths import CONFIG_PATH


def _strip_doc_keys(obj):
    """Recursively drop keys that start with '//' (inline documentation)."""
    if isinstance(obj, dict):
        return {k: _strip_doc_keys(v) for k, v in obj.items() if not str(k).startswith("//")}
    if isinstance(obj, list):
        return [_strip_doc_keys(v) for v in obj]
    return obj


def load_config():
    """Return the config as a dict with documentation keys stripped."""
    with open(CONFIG_PATH, "r", encoding="utf-8") as fh:
        raw = json.load(fh)
    return _strip_doc_keys(raw)


def load_config_raw():
    """Return the config exactly as stored (used by the UI editor)."""
    with open(CONFIG_PATH, "r", encoding="utf-8") as fh:
        return json.load(fh)


def save_config(obj):
    """Persist a full config object (as supplied by the UI)."""
    with open(CONFIG_PATH, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=2, ensure_ascii=False)
    return True
