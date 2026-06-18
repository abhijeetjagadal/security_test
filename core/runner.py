"""Orchestrates a test run for one or more endpoints.

Flow per endpoint (unchanged from Phase 1):
  resolve vars -> (encrypt body?) -> fire -> (decrypt response?)
  -> capture golden  OR  deterministic gate -> Ollama judge vs golden -> verdict
"""
import re
from urllib.parse import urlparse

from . import store
from .auth import get_auth_token
from .crypto import decrypt_payload, encrypt_body, path_matches
from .http_client import fire
from .judge import judge

_VAR_RE = re.compile(r"\{\{(\w+)\}\}")


def _substitute(text, variables):
    if not text:
        return text
    return _VAR_RE.sub(lambda m: str(variables.get(m.group(1), m.group(0))), text)


def _api_path(full_url, base_url):
    if full_url.startswith(base_url):
        return full_url[len(base_url):] or "/"
    try:
        return urlparse(full_url).path
    except ValueError:
        return full_url


def _result(ep, http_status, verdict, reason, differences=None, confidence=None):
    return {
        "name": ep.get("name") or ep["key"],
        "key": ep["key"],
        "group": ep.get("group"),
        "httpStatus": http_status,
        "verdict": verdict,
        "reason": reason,
        "differences": differences or [],
        "confidence": confidence,
    }


def run_one(cfg, ep, token, capture_mode):
    variables = {"baseUrl": cfg["baseUrl"], "authToken": token or ""}
    url = _substitute(ep.get("url"), variables)
    api_path = _api_path(url, cfg["baseUrl"])

    headers = {k: _substitute(v, variables) for k, v in (ep.get("headers") or {}).items()}
    if ep.get("auth") == "bearer":
        prefix = cfg.get("auth", {}).get("tokenPrefix", "Bearer ")
        if token:
            headers["Authorization"] = prefix + token

    # Build / encrypt the request body.
    #   - bodyEncrypted=True  -> body is ALREADY ciphertext; send verbatim.
    #   - else, if the path is request-encrypted -> encrypt the plaintext fresh.
    body = None
    raw_body = ep.get("body", None)
    if raw_body not in (None, ""):
        enc = cfg.get("encryption")
        needs_encrypt = (
            enc and not ep.get("bodyEncrypted")
            and (ep.get("encryptRequest") or path_matches(api_path, enc.get("requestPaths")))
            and isinstance(raw_body, (dict, list))
        )
        if needs_encrypt:
            try:
                body = encrypt_body(cfg, raw_body)
                headers["Content-Type"] = "application/json"
            except RuntimeError as exc:
                return _result(ep, None, "ERROR", f"encrypt request failed: {exc}")
        else:
            body = raw_body

    res = fire(ep.get("method", "GET"), url, headers=headers, body=body, timeout=30)
    if not res["ok"]:
        return _result(ep, res["status"], "ERROR", res["error"] or "request failed")

    # Decrypt response if this path (or the endpoint's own flag) returns encrypted data.
    actual_data = res["json"] if res["json"] is not None else res["text"]
    enc = cfg.get("encryption")
    if enc and (ep.get("decryptResponse") or path_matches(api_path, enc.get("responsePaths"))):
        dec = decrypt_payload(cfg, res["json"] if res["json"] is not None else res["text"])
        if dec is not None:
            actual_data = dec

    # Capture mode: save the actual as the new golden and stop.
    if capture_mode:
        store.save_golden(ep["key"], {"httpStatus": res["status"], "body": actual_data})
        return _result(ep, res["status"], "PASS", f"captured golden -> expected/{ep['key']}.json")

    # Deterministic gate.
    gate = cfg.get("gate", {})
    if gate.get("requireValidJson") and not res["is_json"]:
        return _result(ep, res["status"], "FAIL", "response is not valid JSON")
    if res["status"] >= 500:
        return _result(ep, res["status"], "FAIL", f"server error {res['status']}")

    golden = store.load_golden(ep["key"])
    if golden is None:
        return _result(ep, res["status"], "REVIEW",
                       "no golden expected yet — capture this endpoint first")

    verdict = judge(cfg, ep.get("name") or ep["key"], ep.get("docs"),
                    golden, {"httpStatus": res["status"], "body": actual_data})
    return _result(ep, res["status"], verdict["verdict"], verdict["reason"],
                   verdict["differences"], verdict["confidence"])


def select_endpoints(mode, target):
    """mode: 'global' | 'group' | 'only'. Returns a list of endpoint dicts."""
    eps = store.list_endpoints()
    if mode == "group" and target:
        return [e for e in eps if e["group"] == target]
    if mode == "only" and target:
        t = target.lower()
        return [e for e in eps
                if (e.get("name") or "").lower() == t or t in e["key"].lower()]
    return eps


def run(cfg, endpoints, capture_mode=False, on_event=None):
    """Run a list of endpoints sequentially. Calls on_event(type, payload) as it
    goes (auth, result, done) — used to stream live progress to the UI.
    Returns the full results list."""
    def emit(etype, payload):
        if on_event:
            on_event(etype, payload)

    token = None
    if any(e.get("auth") == "bearer" for e in endpoints):
        auth = get_auth_token(cfg)
        token = auth.get("token")
        if token:
            emit("auth", {"ok": True, "source": auth.get("source")})
        else:
            emit("auth", {"ok": False, "error": auth.get("error")})

    results = []
    for ep in endpoints:
        emit("start", {"key": ep["key"], "name": ep.get("name")})
        try:
            r = run_one(cfg, ep, token, capture_mode)
        except Exception as exc:  # noqa: BLE001 — never let one endpoint kill the run
            r = _result(ep, None, "ERROR", str(exc))
        results.append(r)
        emit("result", r)

    emit("done", {"results": results})
    return results
