# Veefly API Test Suite — Python + Web UI

Automated endpoint testing with a **browser interface** (no terminal needed).
A Python/Flask app lets you manage API endpoints, fire them, handle
auth/encryption, and uses a **local Ollama** model to judge each response against
a saved "golden" expected output → ✅ Pass / ❌ Fail / 🟡 Review / ⛔ Error.

> Phase 1 checks **output correctness**. The security/vulnerability layer is
> Phase 2 — not built yet.

## The interface

This replaces both the old terminal runner **and** the Bruno app. Everything is
done in the browser at **http://localhost:5000**:

- **Endpoints panel** (left) — every endpoint, grouped, with `Run` / `Capture` /
  `Edit` / `Delete` buttons and a golden-saved indicator. `＋ Add Endpoint` opens
  a form (no `.bru` files to hand-edit).
- **Results panel** (right) — live PASS/FAIL/REVIEW/ERROR verdicts stream in as
  each endpoint runs, with the judge's reason and any differences.
- **⚙ Config** — edit `config.json` (base URL, login creds, Ollama model,
  encryption rules) right in the UI.
- **🗂 Reports** — browse past run results.

## Layout

```
api-test-suite/
├─ app.py                 ← Flask web app (serves UI + REST + live SSE runs)
├─ start.bat              ← double-click: sets up venv, installs deps, opens browser
├─ requirements.txt
├─ core/                  ← the engine
│   ├─ config.py  store.py  http_client.py
│   ├─ auth.py    crypto.py  judge.py  runner.py
├─ templates/index.html   ← the UI
├─ static/app.js style.css
├─ endpoints/<group>/<name>.json   ← endpoint definitions (managed by the UI)
├─ expected/<group>/<name>.json    ← golden responses (created by Capture)
├─ reports/               ← saved run results
└─ config.json            ← base URL, login creds, ollama model, encryption rules
```

## Setup & run

1. **Double-click `start.bat`** (or run `python app.py` inside the venv).
   First run creates `.venv`, installs Flask + requests, and opens the browser.
2. In the UI, click **⚙ Config** and fill in:
   - `baseUrl` — your local/staging API base (default `http://localhost:8000/api`)
   - `auth.credentials` — a test email/password the runner logs in with
     (or set `auth.enabled:false` and paste `auth.manualToken`)
   - `ollama.model` — whatever `ollama list` shows (e.g. `qwen2.5`, `llama3.1:8b`)
3. Make sure **Ollama is running** (`ollama serve`, default `http://localhost:11434`).
4. Make sure the **API is running** and (for encrypted routes) `APP_DEBUG=true`
   so the `/debug/encrypt` + `/debug/decrypt` helpers work.

## How a verdict is reached

1. **Auth** — log in once, reuse the token for `bearer` endpoints.
2. **Encrypt** request body if the path is in `encryption.requestPaths`.
3. **Fire** the request; **decrypt** the response if needed.
4. **Deterministic gate** — must be valid JSON, no 5xx. Fails here skip the LLM.
5. **Ollama judge** — compares actual vs golden, ignoring volatile fields
   (ids, timestamps...) → `PASS` / `FAIL` / `REVIEW` + reason.

## Adding an endpoint

1. Click **＋ Add Endpoint**, fill in method/url/headers/body.
   Use `{{baseUrl}}` in the URL and pick `auth: bearer` for protected routes.
2. Put a one-line description in **Docs** — the judge uses it.
3. Click **⤓ Capture** on that endpoint to save its golden.
4. Review it via **👁 Golden**. From then on **▶ Run All** includes it.

### …or import from curl

Click **⤵ Import curl** and paste a curl command (browser devtools → "Copy as
cURL", bash **or** Windows-cmd form both work). The importer:

- strips the scheme/host (and a leading `/api`) → rewrites the URL to `{{baseUrl}}/...`
- turns an `Authorization: Bearer …` header into `auth: bearer` and **drops the
  pasted token** — the runner injects a fresh one from login/`manualToken`
- drops browser-noise headers (`sec-*`, `user-agent`, `origin`, `referer`, …)
- parses the JSON `--data-raw` body into an object

It opens the editor prefilled so you can name it, add a Docs line, and save.

## Notes / limits

- `REVIEW` = the judge wasn't confident, or no golden exists yet — look manually.
- The LLM verdict can occasionally vary; the deterministic gate covers the
  certain cases.
- Runs are sequential (clean live logs).
