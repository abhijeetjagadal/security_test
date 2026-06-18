"""Veefly API Test Suite — Flask web app.

A browser UI (no terminal needed) to manage API endpoints, run functional tests,
capture golden responses, and watch live PASS/FAIL/REVIEW verdicts. Replaces both
the old Node CLI runner and the Bruno desktop app.

Run:  python app.py    ->    open http://localhost:5000
"""
import datetime
import json
import os
import queue
import threading

from flask import Flask, Response, jsonify, render_template, request, stream_with_context

from core import config as config_mod
from core import store
from core import runner
from core.curl_import import parse_curl, looks_encrypted_body
from core.crypto import decrypt_payload
from core.paths import REPORTS_DIR

app = Flask(__name__)


# ----------------------------------------------------------------------------
# Pages
# ----------------------------------------------------------------------------
@app.route("/")
def index():
    return render_template("index.html")


# ----------------------------------------------------------------------------
# Endpoints CRUD
# ----------------------------------------------------------------------------
@app.get("/api/endpoints")
def list_endpoints():
    return jsonify(store.list_endpoints())


@app.get("/api/endpoints/<path:key>")
def get_endpoint(key):
    ep = store.get_endpoint(key)
    if ep is None:
        return jsonify({"error": "not found"}), 404
    ep["golden"] = store.load_golden(key)
    return jsonify(ep)


@app.post("/api/endpoints")
def create_endpoint():
    data = request.get_json(force=True) or {}
    original_key = data.pop("originalKey", None)
    saved = store.save_endpoint(data, original_key=original_key)
    return jsonify(saved)


@app.delete("/api/endpoints/<path:key>")
def delete_endpoint(key):
    ok = store.delete_endpoint(key)
    return jsonify({"deleted": ok})


@app.post("/api/import-curl")
def import_curl():
    """Parse a pasted curl command into a prefilled endpoint (not yet saved).

    If the request body is an already-encrypted {"payload": "<cipher>"} (e.g.
    the frontend encrypted it), we try to decrypt it via the app's /debug/decrypt
    so we can store readable plaintext that the runner re-encrypts fresh each run.
    If decryption isn't possible (API down / APP_DEBUG off), we keep the cipher
    and mark bodyEncrypted so the runner sends it verbatim (no double-encryption).
    """
    data = request.get_json(force=True) or {}
    try:
        parsed = parse_curl(data.get("curl", ""))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    parsed["bodyEncrypted"] = False
    parsed["encryptRequest"] = False
    parsed["decryptResponse"] = False
    note = None

    if looks_encrypted_body(parsed.get("body")):
        cfg = config_mod.load_config()
        decrypted = decrypt_payload(cfg, parsed["body"])
        if decrypted is not None:
            parsed["body"] = decrypted
            parsed["encryptRequest"] = True      # re-encrypt this plaintext at run time
            parsed["decryptResponse"] = True     # response is almost certainly encrypted too
            note = ("🔓 The request body was encrypted — I decrypted it to plaintext. "
                    "The runner will re-encrypt it fresh each run and decrypt the response.")
        else:
            parsed["bodyEncrypted"] = True       # keep cipher, send verbatim
            parsed["decryptResponse"] = True
            note = ("🔒 The request body is already encrypted, but I couldn't reach "
                    "/debug/decrypt (is the API running with APP_DEBUG=true?). Stored the "
                    "cipher as-is and will send it verbatim. With the API up, re-import to "
                    "store readable plaintext.")

    if note:
        parsed["note"] = note
    return jsonify(parsed)


@app.delete("/api/golden/<path:key>")
def delete_golden(key):
    ok = store.delete_golden(key)
    return jsonify({"deleted": ok})


# ----------------------------------------------------------------------------
# Config
# ----------------------------------------------------------------------------
@app.get("/api/config")
def get_config():
    return jsonify(config_mod.load_config_raw())


@app.put("/api/config")
def put_config():
    data = request.get_json(force=True) or {}
    config_mod.save_config(data)
    return jsonify({"saved": True})


# ----------------------------------------------------------------------------
# Reports history
# ----------------------------------------------------------------------------
@app.get("/api/reports")
def list_reports():
    if not os.path.isdir(REPORTS_DIR):
        return jsonify([])
    files = sorted((f for f in os.listdir(REPORTS_DIR) if f.endswith(".json")), reverse=True)
    return jsonify(files[:50])


@app.get("/api/reports/<name>")
def get_report(name):
    safe = os.path.basename(name)
    path = os.path.join(REPORTS_DIR, safe)
    if not os.path.exists(path):
        return jsonify({"error": "not found"}), 404
    with open(path, "r", encoding="utf-8") as fh:
        return jsonify(json.load(fh))


# ----------------------------------------------------------------------------
# Run (live, Server-Sent Events)
# ----------------------------------------------------------------------------
def _save_report(results, capture):
    """Persist a non-capture run to reports/ and return the filename."""
    if capture:
        return None
    os.makedirs(REPORTS_DIR, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y-%m-%dT%H-%M-%S")
    summary = {}
    for r in results:
        summary[r["verdict"]] = summary.get(r["verdict"], 0) + 1
    fname = f"run-{stamp}.json"
    with open(os.path.join(REPORTS_DIR, fname), "w", encoding="utf-8") as fh:
        json.dump({"stamp": stamp, "summary": summary, "results": results}, fh, indent=2, ensure_ascii=False)
    return fname


@app.get("/api/run")
def run_stream():
    """Stream a run as SSE. Query params: mode=global|group|only, target=..., capture=0|1."""
    mode = request.args.get("mode", "global")
    target = request.args.get("target")
    capture = request.args.get("capture", "0") in ("1", "true", "yes")

    cfg = config_mod.load_config()
    endpoints = runner.select_endpoints(mode, target)

    q = queue.Queue()

    def on_event(etype, payload):
        q.put((etype, payload))

    def worker():
        try:
            results = runner.run(cfg, endpoints, capture_mode=capture, on_event=on_event)
            fname = _save_report(results, capture)
            if fname:
                q.put(("report", {"file": fname}))
        except Exception as exc:  # noqa: BLE001
            q.put(("fatal", {"error": str(exc)}))
        finally:
            q.put(("__end__", None))

    @stream_with_context
    def generate():
        if not endpoints:
            yield _sse("fatal", {"error": "No matching endpoints found."})
            return
        yield _sse("begin", {"count": len(endpoints), "capture": capture})
        threading.Thread(target=worker, daemon=True).start()
        while True:
            etype, payload = q.get()
            if etype == "__end__":
                break
            yield _sse(etype, payload)

    return Response(generate(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def _sse(event, data):
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    print(f"\n  Veefly API Test Suite  ->  http://localhost:{port}\n")
    app.run(host="127.0.0.1", port=port, threaded=True, debug=False)
