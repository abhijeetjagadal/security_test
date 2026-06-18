"use strict";

const $ = (sel) => document.querySelector(sel);
const el = (tag, cls, html) => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (html != null) e.innerHTML = html;
  return e;
};
const esc = (s) => String(s == null ? "" : s).replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));

let currentES = null; // active EventSource for a run

// --------------------------------------------------------------------------
// Endpoints list
// --------------------------------------------------------------------------
async function loadEndpoints() {
  const eps = await fetch("/api/endpoints").then((r) => r.json());
  $("#epCount").textContent = eps.length;
  const list = $("#endpointList");
  list.innerHTML = "";
  if (!eps.length) {
    list.appendChild(el("div", "empty", "No endpoints yet.<br>Click <b>＋ Add Endpoint</b>."));
    return;
  }
  const groups = {};
  eps.forEach((e) => (groups[e.group] = groups[e.group] || []).push(e));
  Object.keys(groups).sort().forEach((g) => {
    list.appendChild(el("div", "ep-group-label", esc(g)));
    groups[g].forEach((e) => list.appendChild(epItem(e)));
  });
}

function epItem(e) {
  const item = el("div", "ep-item");
  item.innerHTML = `
    <div class="ep-top">
      <span class="method ${esc(e.method)}">${esc(e.method)}</span>
      <span class="ep-name">${esc(e.name)}</span>
      <span class="golden-dot ${e.has_golden ? "yes" : "no"}" title="${e.has_golden ? "golden saved" : "no golden yet"}">
        ${e.has_golden ? "● golden" : "○ no golden"}</span>
    </div>
    <div class="ep-url">${esc(e.url)} ${e.auth === "bearer" ? "· 🔒 bearer" : ""}</div>
    <div class="ep-actions">
      <button class="btn tiny primary" data-act="run">▶ Run</button>
      <button class="btn tiny" data-act="capture">⤓ Capture</button>
      <button class="btn tiny" data-act="edit">✎ Edit</button>
      ${e.has_golden ? '<button class="btn tiny" data-act="golden">👁 Golden</button>' : ""}
      <button class="btn tiny" data-act="del">🗑</button>
    </div>`;
  item.querySelector('[data-act="run"]').onclick = () => startRun("only", e.name, false);
  item.querySelector('[data-act="capture"]').onclick = () => startRun("only", e.name, true);
  item.querySelector('[data-act="edit"]').onclick = () => openEpModal(e.key);
  item.querySelector('[data-act="del"]').onclick = () => deleteEndpoint(e);
  const gb = item.querySelector('[data-act="golden"]');
  if (gb) gb.onclick = () => viewGolden(e.key);
  return item;
}

async function deleteEndpoint(e) {
  if (!confirm(`Delete endpoint "${e.name}" (and its golden)?`)) return;
  await fetch("/api/endpoints/" + e.key, { method: "DELETE" });
  loadEndpoints();
}

async function viewGolden(key) {
  const ep = await fetch("/api/endpoints/" + key).then((r) => r.json());
  openViewer("Golden — " + ep.name, JSON.stringify(ep.golden, null, 2));
}

// --------------------------------------------------------------------------
// Endpoint editor
// --------------------------------------------------------------------------
function fillEpForm(e, isEdit) {
  $("#f_originalKey").value = isEdit ? (e.key || "") : "";
  $("#f_name").value = e.name || "";
  $("#f_group").value = e.group || "";
  $("#f_method").value = e.method || "GET";
  $("#f_auth").value = e.auth || "none";
  $("#f_url").value = e.url || "";
  $("#f_headers").value = JSON.stringify(e.headers || {}, null, 2);
  $("#f_body").value = e.body == null ? "" : JSON.stringify(e.body, null, 2);
  $("#f_encryptRequest").checked = !!e.encryptRequest;
  $("#f_bodyEncrypted").checked = !!e.bodyEncrypted;
  $("#f_decryptResponse").checked = !!e.decryptResponse;
  $("#f_docs").value = e.docs || "";
  const info = $("#epFormInfo");
  if (e.note) { info.textContent = e.note; info.classList.remove("hidden"); }
  else { info.classList.add("hidden"); }
}

function openEpModal(key) {
  $("#epFormError").classList.add("hidden");
  if (key) {
    $("#epModalTitle").textContent = "Edit Endpoint";
    fetch("/api/endpoints/" + key).then((r) => r.json()).then((e) => fillEpForm(e, true));
  } else {
    $("#epModalTitle").textContent = "Add Endpoint";
    fillEpForm({ headers: { Accept: "application/json" } }, false);
  }
  $("#epModal").classList.remove("hidden");
}

// Open the editor prefilled with an arbitrary object (used by curl import).
function openEpModalPrefilled(data) {
  $("#epFormError").classList.add("hidden");
  $("#epModalTitle").textContent = "Add Endpoint (from curl)";
  fillEpForm(data, false);
  $("#epModal").classList.remove("hidden");
}

async function importCurl() {
  const err = $("#curlError");
  err.classList.add("hidden");
  const curl = $("#curlText").value.trim();
  if (!curl) { err.textContent = "Paste a curl command first."; err.classList.remove("hidden"); return; }
  const res = await fetch("/api/import-curl", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ curl }),
  });
  const data = await res.json();
  if (!res.ok) { err.textContent = data.error || "Could not parse curl."; err.classList.remove("hidden"); return; }
  $("#curlModal").classList.add("hidden");
  $("#curlText").value = "";
  openEpModalPrefilled(data);
}

async function saveEndpoint() {
  const errBox = $("#epFormError");
  errBox.classList.add("hidden");
  let headers = {}, body = null;
  try {
    const h = $("#f_headers").value.trim();
    headers = h ? JSON.parse(h) : {};
  } catch (_) { return showFormErr("Headers must be valid JSON."); }
  const b = $("#f_body").value.trim();
  if (b) {
    try { body = JSON.parse(b); } catch (_) { return showFormErr("Body must be valid JSON (or empty)."); }
  }
  if (!$("#f_name").value.trim()) return showFormErr("Name is required.");
  if (!$("#f_url").value.trim()) return showFormErr("URL is required.");

  const payload = {
    originalKey: $("#f_originalKey").value || null,
    name: $("#f_name").value.trim(),
    group: $("#f_group").value.trim() || "general",
    method: $("#f_method").value,
    auth: $("#f_auth").value,
    url: $("#f_url").value.trim(),
    headers, body,
    encryptRequest: $("#f_encryptRequest").checked,
    bodyEncrypted: $("#f_bodyEncrypted").checked,
    decryptResponse: $("#f_decryptResponse").checked,
    docs: $("#f_docs").value.trim(),
  };
  await fetch("/api/endpoints", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
  });
  $("#epModal").classList.add("hidden");
  loadEndpoints();
}
function showFormErr(msg) { const b = $("#epFormError"); b.textContent = msg; b.classList.remove("hidden"); }

// --------------------------------------------------------------------------
// Config editor
// --------------------------------------------------------------------------
async function openConfig() {
  $("#cfgError").classList.add("hidden");
  const cfg = await fetch("/api/config").then((r) => r.json());
  $("#cfgText").value = JSON.stringify(cfg, null, 2);
  $("#cfgModal").classList.remove("hidden");
}
async function saveConfig() {
  let parsed;
  try { parsed = JSON.parse($("#cfgText").value); }
  catch (_) { const b = $("#cfgError"); b.textContent = "Invalid JSON."; b.classList.remove("hidden"); return; }
  await fetch("/api/config", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(parsed) });
  $("#cfgModal").classList.add("hidden");
}

// --------------------------------------------------------------------------
// Reports
// --------------------------------------------------------------------------
async function openReports() {
  const files = await fetch("/api/reports").then((r) => r.json());
  if (!files.length) return openViewer("Reports", "No saved reports yet.");
  const links = files.map((f) => `<div class="rep-link" data-f="${esc(f)}" style="cursor:pointer;color:var(--accent);padding:4px 0;">${esc(f)}</div>`).join("");
  openViewer("Reports (click to view)", "");
  $("#viewBody").innerHTML = links;
  $("#viewBody").querySelectorAll(".rep-link").forEach((d) => {
    d.onclick = async () => {
      const rep = await fetch("/api/reports/" + d.dataset.f).then((r) => r.json());
      openViewer(d.dataset.f, JSON.stringify(rep, null, 2));
    };
  });
}

// --------------------------------------------------------------------------
// Viewer modal
// --------------------------------------------------------------------------
function openViewer(title, text) {
  $("#viewTitle").textContent = title;
  $("#viewBody").textContent = text;
  $("#viewModal").classList.remove("hidden");
}

// --------------------------------------------------------------------------
// Running tests (live via SSE)
// --------------------------------------------------------------------------
const tally = { PASS: 0, FAIL: 0, REVIEW: 0, ERROR: 0 };
function resetTally() {
  tally.PASS = tally.FAIL = tally.REVIEW = tally.ERROR = 0;
  paintTally();
}
function paintTally() {
  $("#tPass").textContent = tally.PASS;
  $("#tFail").textContent = tally.FAIL;
  $("#tReview").textContent = tally.REVIEW;
  $("#tError").textContent = tally.ERROR;
}

function setStatus(text, running) {
  const s = $("#runStatus");
  s.innerHTML = text;
  s.className = "run-status " + (running ? "running" : "idle");
}

function rowFor(key) {
  let row = document.getElementById("res-" + cssId(key));
  if (!row) {
    row = el("div", "result-row pending");
    row.id = "res-" + cssId(key);
    $("#resultList").appendChild(row);
  }
  return row;
}
const cssId = (k) => k.replace(/[^a-z0-9]/gi, "_");

function paintResult(r, pending) {
  const row = rowFor(r.key);
  const v = pending ? "pending" : r.verdict;
  row.className = "result-row " + v;
  const status = r.httpStatus != null ? `[${r.httpStatus}]` : "[…]";
  let html = `<div class="rr-top">
      <span class="verdict-badge ${v}">${pending ? "running…" : esc(r.verdict)}</span>
      <span class="rr-name">${esc(r.name)}</span>
      <span class="rr-status">${status}</span>
    </div>`;
  if (!pending && r.reason) html += `<div class="rr-reason">${esc(r.reason)}</div>`;
  if (!pending && r.differences && r.differences.length) {
    html += "<ul class='rr-diffs'>" + r.differences.slice(0, 5).map((d) => `<li>${esc(d)}</li>`).join("") + "</ul>";
  }
  row.innerHTML = html;
}

function startRun(mode, target, capture) {
  if (currentES) { currentES.close(); currentES = null; }
  $("#resultList").innerHTML = "";
  resetTally();
  setRunButtons(true);

  const label = mode === "only" ? `"${target}"` : mode === "group" ? `group ${target}` : "all endpoints";
  setStatus(`${capture ? "Capturing" : "Running"} ${esc(label)}…`, true);

  const qs = new URLSearchParams({ mode, capture: capture ? "1" : "0" });
  if (target) qs.set("target", target);
  const es = new EventSource("/api/run?" + qs.toString());
  currentES = es;

  es.addEventListener("begin", (e) => {
    const d = JSON.parse(e.data);
    setStatus(`${capture ? "Capturing" : "Running"} ${d.count} endpoint(s)…`, true);
  });
  es.addEventListener("auth", (e) => {
    const d = JSON.parse(e.data);
    if (!d.ok) setStatus(`⚠ Auth failed: ${esc(d.error)} — protected endpoints may fail.`, true);
  });
  es.addEventListener("start", (e) => {
    const d = JSON.parse(e.data);
    paintResult({ key: d.key, name: d.name, httpStatus: null }, true);
  });
  es.addEventListener("result", (e) => {
    const r = JSON.parse(e.data);
    tally[r.verdict] = (tally[r.verdict] || 0) + 1;
    paintTally();
    paintResult(r, false);
  });
  es.addEventListener("done", () => finishRun(es, capture));
  es.addEventListener("fatal", (e) => {
    const d = JSON.parse(e.data);
    setStatus(`⛔ ${esc(d.error)}`, false);
    finishRun(es, capture);
  });
  es.onerror = () => { if (es.readyState === EventSource.CLOSED) finishRun(es, capture); };
}

function finishRun(es, capture) {
  if (currentES === es) currentES = null;
  es.close();
  setRunButtons(false);
  const total = tally.PASS + tally.FAIL + tally.REVIEW + tally.ERROR;
  if (total) {
    setStatus(`Done — ${total} run · ✅ ${tally.PASS} ❌ ${tally.FAIL} 🟡 ${tally.REVIEW} ⛔ ${tally.ERROR}`, false);
  } else if (!$("#runStatus").textContent.startsWith("⛔")) {
    setStatus("Done.", false);
  }
  if (capture) loadEndpoints(); // golden dots may have changed
}

function setRunButtons(running) {
  ["#runAll", "#captureAll"].forEach((s) => ($(s).disabled = running));
}

// --------------------------------------------------------------------------
// Wiring
// --------------------------------------------------------------------------
document.querySelectorAll("[data-close]").forEach((b) => (b.onclick = () => b.closest(".modal").classList.add("hidden")));
$("#runAll").onclick = () => startRun("global", null, false);
$("#captureAll").onclick = () => startRun("global", null, true);
$("#addEndpoint").onclick = () => openEpModal(null);
$("#importCurl").onclick = () => { $("#curlError").classList.add("hidden"); $("#curlModal").classList.remove("hidden"); };
$("#curlParse").onclick = importCurl;
$("#openConfig").onclick = openConfig;
$("#openReports").onclick = openReports;
$("#epSave").onclick = saveEndpoint;
$("#cfgSave").onclick = saveConfig;

loadEndpoints();
