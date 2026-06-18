"""Endpoint + golden storage (Python-native JSON format).

Endpoint files live under endpoints/<group>/<slug>.json with this shape:

    {
      "name":    "Login",
      "method":  "POST",
      "url":     "{{baseUrl}}/login",
      "auth":    "none" | "bearer",
      "headers": { "Accept": "application/json", ... },
      "body":    { ... } | null,
      "docs":    "what a correct response looks like (the judge reads this)"
    }

The endpoint "key" is its path relative to endpoints/ without extension, e.g.
"auth/login". Golden responses mirror that key under expected/<key>.json.
"""
import json
import os
import re

from .paths import ENDPOINTS_DIR, EXPECTED_DIR


def slugify(name):
    s = re.sub(r"[^a-z0-9]+", "-", (name or "").strip().lower())
    return s.strip("-") or "endpoint"


def _key_to_file(key):
    return os.path.join(ENDPOINTS_DIR, *key.split("/")) + ".json"


def golden_path(key):
    return os.path.join(EXPECTED_DIR, *key.split("/")) + ".json"


def has_golden(key):
    return os.path.exists(golden_path(key))


def list_endpoints():
    """Return every endpoint as a dict, sorted by key. Each carries its key,
    group, and whether a golden exists yet."""
    out = []
    if not os.path.isdir(ENDPOINTS_DIR):
        return out
    for dirpath, _dirs, files in os.walk(ENDPOINTS_DIR):
        for fname in files:
            if not fname.endswith(".json"):
                continue
            full = os.path.join(dirpath, fname)
            rel = os.path.relpath(full, ENDPOINTS_DIR).replace("\\", "/")
            key = rel[:-len(".json")]
            try:
                with open(full, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
            except (OSError, json.JSONDecodeError):
                continue
            data["key"] = key
            data["group"] = key.split("/")[0] if "/" in key else "(root)"
            data["has_golden"] = has_golden(key)
            out.append(data)
    out.sort(key=lambda e: e["key"])
    return out


def get_endpoint(key):
    path = _key_to_file(key)
    if not os.path.exists(path):
        return None
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    data["key"] = key
    data["group"] = key.split("/")[0] if "/" in key else "(root)"
    data["has_golden"] = has_golden(key)
    return data


def save_endpoint(data, original_key=None):
    """Create or update an endpoint. The key is derived from group + name.
    If original_key is given and differs from the new key, the old file (and its
    golden) are removed so a rename doesn't leave orphans. Returns the new key.
    """
    group = slugify(data.get("group") or "general")
    name = data.get("name") or "Endpoint"
    key = f"{group}/{slugify(name)}"

    record = {
        "name": name,
        "method": (data.get("method") or "GET").upper(),
        "url": data.get("url") or "",
        "auth": data.get("auth") or "none",
        "headers": data.get("headers") or {},
        "body": data.get("body", None),
        "bodyEncrypted": bool(data.get("bodyEncrypted", False)),
        "encryptRequest": bool(data.get("encryptRequest", False)),
        "decryptResponse": bool(data.get("decryptResponse", False)),
        "docs": data.get("docs") or "",
    }

    path = _key_to_file(key)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(record, fh, indent=2, ensure_ascii=False)

    if original_key and original_key != key:
        delete_endpoint(original_key)

    record["key"] = key
    record["group"] = group
    record["has_golden"] = has_golden(key)
    return record


def delete_endpoint(key):
    path = _key_to_file(key)
    removed = False
    if os.path.exists(path):
        os.remove(path)
        removed = True
    g = golden_path(key)
    if os.path.exists(g):
        os.remove(g)
    return removed


def load_golden(key):
    path = golden_path(key)
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, json.JSONDecodeError):
        return None


def save_golden(key, data):
    path = golden_path(key)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
    return path


def delete_golden(key):
    path = golden_path(key)
    if os.path.exists(path):
        os.remove(path)
        return True
    return False
