"""Thin wrapper around `requests` that never raises on HTTP status — the caller
decides pass/fail. Mirrors the old Node http.js contract."""
import requests


def fire(method, url, headers=None, body=None, timeout=30):
    """Send a request. `body` may be a dict (sent as JSON) or a string (raw).
    Returns a normalized dict: ok/status/text/json/is_json/error."""
    try:
        kwargs = {"headers": headers or {}, "timeout": timeout}
        if body is not None:
            if isinstance(body, (dict, list)):
                kwargs["json"] = body
            else:
                kwargs["data"] = body
        res = requests.request(method.upper(), url, **kwargs)
        text = res.text or ""
        parsed = None
        is_json = False
        try:
            parsed = res.json() if text else None
            is_json = True
        except ValueError:
            pass
        return {
            "ok": True,
            "status": res.status_code,
            "text": text,
            "json": parsed,
            "is_json": is_json,
            "error": None,
        }
    except requests.RequestException as exc:
        return {
            "ok": False,
            "status": 0,
            "text": "",
            "json": None,
            "is_json": False,
            "error": str(exc),
        }
