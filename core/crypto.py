"""Request/response encryption via the app's APP_DEBUG-gated helpers
(/debug/encrypt, /debug/decrypt). Ported from the old crypto.js."""
from .http_client import fire


def path_matches(path, prefixes):
    """True if `path` equals or starts with any configured prefix."""
    for p in (prefixes or []):
        if path == p or path.startswith(p):
            return True
    return False


def encrypt_body(cfg, plain_object):
    """Encrypt a plain dict via /debug/encrypt. Returns {"payload": "<cipher>"}.
    Raises RuntimeError if the helper is unreachable / APP_DEBUG is off."""
    enc = cfg.get("encryption", {})
    url = cfg["baseUrl"] + enc.get("encryptPath", "/debug/encrypt")
    res = fire("POST", url,
               headers={"Content-Type": "application/json", "Accept": "application/json"},
               body=plain_object or {})
    if not res["ok"] or res["status"] != 200 or not (res["json"] and res["json"].get("payload")):
        raise RuntimeError(
            f"encrypt failed (status {res['status']}). Is APP_DEBUG=true and {url} reachable?"
        )
    return {"payload": res["json"]["payload"]}


def _extract_cipher(encrypted):
    """Pull the cipher string out of a response. Handles a bare string, the
    common wrapper keys ({"payload"|"response"|"data"|"encrypted": "..."}), or a
    single-key dict whose only value is a string."""
    if isinstance(encrypted, str):
        return encrypted
    if isinstance(encrypted, dict):
        for key in ("payload", "response", "data", "encrypted"):
            val = encrypted.get(key)
            if isinstance(val, str) and val:
                return val
        str_vals = [v for v in encrypted.values() if isinstance(v, str) and v]
        if len(str_vals) == 1:
            return str_vals[0]
    return None


def decrypt_payload(cfg, encrypted):
    """Decrypt a response payload via /debug/decrypt. Accepts a raw cipher string
    or a dict wrapping it ({"payload"|"response"|"data": "..."}). Returns the
    decrypted data or None on failure."""
    payload = _extract_cipher(encrypted)
    if not payload:
        return None
    enc = cfg.get("encryption", {})
    url = cfg["baseUrl"] + enc.get("decryptPath", "/debug/decrypt")
    res = fire("POST", url,
               headers={"Content-Type": "application/json", "Accept": "application/json"},
               body={"payload": payload})
    if not res["ok"] or res["status"] != 200 or res["json"] is None:
        return None
    if isinstance(res["json"], dict) and "data" in res["json"]:
        return res["json"]["data"]
    return res["json"]
