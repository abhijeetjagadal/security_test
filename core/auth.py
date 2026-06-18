"""Auth: log in once, cache the token, reuse it for bearer endpoints.
Ported from the old auth.js."""
from .crypto import encrypt_body, path_matches
from .http_client import fire


def get_by_path(obj, dotted):
    """Read a dot-path (e.g. 'data.access_token') out of a nested dict."""
    if not obj or not dotted:
        return None
    cur = obj
    for key in dotted.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(key)
        if cur is None:
            return None
    return cur


def get_auth_token(cfg):
    """Return {"token": str|None, "source": str} or {"token": None, "error": str}."""
    a = cfg.get("auth", {})

    if not a.get("enabled") and a.get("manualToken"):
        return {"token": a["manualToken"], "source": "manual"}
    if not a.get("enabled"):
        return {"token": None, "error": "auth.enabled is false and no manualToken set"}

    login_path = a.get("loginPath", "/login")
    body = a.get("credentials", {}) or {}

    enc = cfg.get("encryption")
    if enc and path_matches(login_path, enc.get("requestPaths")):
        try:
            body = encrypt_body(cfg, a.get("credentials", {}) or {})
        except RuntimeError as exc:
            return {"token": None, "error": f"login-encrypt: {exc}"}

    res = fire("POST", cfg["baseUrl"] + login_path,
               headers={"Content-Type": "application/json", "Accept": "application/json"},
               body=body)

    if not res["ok"]:
        return {"token": None, "error": f"login request failed: {res['error']}"}
    if res["status"] not in (200, 201):
        return {"token": None, "error": f"login returned {res['status']}: {res['text'][:200]}"}

    token_path = a.get("tokenJsonPath", "access_token")
    token = (
        get_by_path(res["json"], token_path)
        or get_by_path(res["json"], "data." + token_path)
        or get_by_path(res["json"], "token")
    )
    if not token:
        keys = ",".join(res["json"].keys()) if isinstance(res["json"], dict) else "none"
        return {"token": None, "error": f'login ok but no token at "{token_path}". Response keys: {keys}'}
    return {"token": token, "source": "login"}
