// OBDriver Dashboard – ohne Frameworks.
"use strict";
window.addEventListener("error", (e) => fetch("/api/clientlog", { method: "POST", headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ msg: `${e.message} @ ${e.filename}:${e.lineno}` }) }).catch(() => {}));
window.addEventListener("unhandledrejection", (e) => fetch("/api/clientlog", { method: "POST", headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ msg: "Promise: " + (e.reason && e.reason.stack || e.reason) }) }).catch(() => {}));
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => MD.esc(String(s ?? ""));
const S = {
  status: null, config: null, vehicles: [], vehicle: null, pids: {}, ports: [],
  live: { buf: {}, meta: {}, items: [] }, markers: [], chat: [], session: null, sessData: null,
  view: "connect", chatAbort: null,
};

// ------------------------------------------------------------------ helpers
async function api(path, opts = {}) {
  const o = Object.assign({ headers: {} }, opts);
  if (o.body && typeof o.body !== "string") { o.body = JSON.stringify(o.body); o.headers["Content-Type"] = "application/json"; }
  const r = await fetch("/api/" + path, o);
  const ct = r.headers.get("Content-Type") || "";
  const data = ct.includes("json") ? await r.json() : await r.text();
  if (!r.ok) throw new Error((data && data.error) || r.statusText);
  return data;
}
const post = (p, body = {}) => api(p, { method: "POST", body });
function toast(msg, err = false, ms = 3500) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "toast" + (err ? " err" : "");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => t.classList.add("hidden"), ms);
}
async function guard(fn, btn) {
  if (btn) btn.disabled = true;
  try { return await fn(); } catch (e) { toast(e.message, true, 6000); } finally { if (btn) btn.disabled = false; }
}
function confirmDlg(html, okText = "OK") {
  return new Promise((res) => {
    const d = $("#dlg");
    $("#dlgBody").innerHTML = html;
    $("#dlgOk").textContent = okText;
    d.onclose = () => res(d.returnValue === "ok");
    d.showModal();
  });
}
const fmtTime = (t) => new Date(t * 1000).toLocaleString("de-DE", { dateStyle: "short", timeStyle: "medium" });
const fmtDur = (s) => { s = Math.max(0, Math.round(s)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")} min`; };
function fmtNum(v) {
  if (v == null) return "–";
  const a = Math.abs(v);
  return a >= 100 ? v.toFixed(0) : a >= 10 ? v.toFixed(1) : v.toFixed(2);
}
function download(name, text, type = "text/markdown") {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([text], { type: type + ";charset=utf-8" }));
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
const isObd = () => (S.status?.engine?.cfg?.mode || $("#modeSel").value) === "obd2";

// ------------------------------------------------------------------ views
function show(view) {
  if (!$(`.view[data-view="${view}"]`)) view = "connect";
  S.view = view;
  history.replaceState(null, "", "#" + view);
  $$(".side a").forEach((a) => a.classList.toggle("active", a.dataset.view === view));
  $$(".view").forEach((v) => v.classList.toggle("active", v.dataset.view === view));
  if (view === "faults") loadScanHist();
  if (view === "sessions") loadSessions();
  if (view === "log") loadLog();
  if (view === "vehicle") { loadDocs(); loadHistory(); }
  if (view === "live") { renderItems(); liveChart.draw(); }
}
$$(".side a").forEach((a) => a.addEventListener("click", () => show(a.dataset.view)));

// ------------------------------------------------------------------ init
async function init() {
  const st = await api("status");
  S.status = st; S.config = st.config; S.pids = st.pids;
  $("#sysInfo").innerHTML = `<dt>Version</dt><dd>${esc(st.version)}</dd><dt>Daten</dt><dd><code>${esc(st.data_dir)}</code></dd>`;
  await loadVehicles(st.config.vehicle_id);
  const c = st.config.connection;
  $("#adapterSel").value = c.adapter || "kkl";
  $("#modeSel").value = c.mode || S.vehicle?.default_mode || "vag";
  $("#baudSel").value = c.baud || "";
  await loadPorts(c.port);
  updateConnForm();
  if (c.address) $("#moduleSel").value = c.address;
  fillSettings();
  S.chat = JSON.parse(localStorage.getItem("chat:" + (S.vehicle?.id || "")) || "[]");
  renderChat();
  applyStatus(st.engine);
  startEvents();
  if (location.hash.length > 1) show(location.hash.slice(1));
}

function startEvents() {
  const es = new EventSource("/api/events");
  es.addEventListener("status", (e) => applyStatus(JSON.parse(e.data)));
  es.addEventListener("samples", (e) => onSamples(JSON.parse(e.data)));
  es.addEventListener("marker", (e) => { S.markers.push(JSON.parse(e.data)); liveChart.setMarkers(S.markers); });
  es.addEventListener("scan", (e) => onScan(JSON.parse(e.data)));
  es.addEventListener("basic_done", (e) => onBasicDone(JSON.parse(e.data)));
  es.addEventListener("log", (e) => {
    if (S.view === "log") { const p = $("#logPre"); p.textContent += JSON.parse(e.data) + "\n"; p.scrollTop = p.scrollHeight; }
  });
  es.onerror = () => { $("#connText").textContent = "Server nicht erreichbar …"; $("#connChip").className = "conn err"; };
}

// ------------------------------------------------------------------ vehicles
async function loadVehicles(selectId) {
  S.vehicles = await api("vehicles");
  const sel = $("#vehicleSel");
  sel.innerHTML = S.vehicles.map((v) => `<option value="${esc(v.id)}">${esc(v.name)}</option>`).join("");
  const id = S.vehicles.find((v) => v.id === selectId) ? selectId : S.vehicles[0]?.id;
  sel.value = id;
  selectVehicle(id, false);
}
function selectVehicle(id, save = true) {
  S.vehicle = S.vehicles.find((v) => v.id === id) || null;
  if (save) post("config", { vehicle_id: id }).catch(() => {});
  const mods = S.vehicle?.modules || [];
  $("#moduleSel").innerHTML = mods.map((m) => `<option value="${esc(m.address)}">${esc(m.address)} – ${esc(m.name)}</option>`).join("")
    || `<option value="01">01 – Motorelektronik</option>`;
  if (save && S.vehicle?.default_mode) $("#modeSel").value = S.vehicle.default_mode;
  updateConnForm();
  fillVehicleForm();
  renderPresets();
  S.chat = JSON.parse(localStorage.getItem("chat:" + (id || "")) || "[]");
  renderChat();
  if (S.view === "faults") loadScanHist();
  if (S.view === "sessions") loadSessions();
  if (S.view === "vehicle") { loadDocs(); loadHistory(); }
  renderBasicProcs();
}
$("#vehicleSel").addEventListener("change", (e) => selectVehicle(e.target.value));

function fillVehicleForm() {
  const v = S.vehicle || {};
  $$("#vehForm [data-k], #vehNotes").forEach((el) => { el.value = v[el.dataset.k] ?? ""; });
  $("#vehWeak").value = (v.weak_points || []).join("\n");
}
function readVehicleForm(base) {
  const v = Object.assign({}, base);
  $$("#vehForm [data-k], #vehNotes").forEach((el) => { v[el.dataset.k] = el.value.trim(); });
  v.weak_points = $("#vehWeak").value.split("\n").map((s) => s.trim()).filter(Boolean);
  return v;
}
$("#vehSave").onclick = (e) => guard(async () => {
  const v = await post("vehicles", readVehicleForm(S.vehicle));
  await loadVehicles(v.id);
  toast("Fahrzeug gespeichert");
}, e.target);
$("#vehNew").onclick = () => guard(async () => {
  const name = prompt("Name des neuen Fahrzeugs:", "Mein Auto");
  if (!name) return;
  const v = await post("vehicles", { name, default_mode: "obd2", diag: "Generisches OBD-II" });
  await loadVehicles(v.id);
  show("vehicle");
});
$("#vehReset").onclick = (e) => guard(async () => {
  if (!(await confirmDlg("Steuergeräte, Messwertblöcke und Schwachstellen auf das Originalprofil zurücksetzen? FIN, km-Stand und Notizen bleiben.", "Zurücksetzen"))) return;
  const v = await post("vehicles/reset", readVehicleForm(S.vehicle));
  await loadVehicles(v.id);
  toast("Profil zurückgesetzt");
}, e.target);
$("#vehDelete").onclick = () => guard(async () => {
  if (!S.vehicle || !(await confirmDlg(`Fahrzeug <b>${esc(S.vehicle.name)}</b> löschen? Aufnahmen und Scans bleiben in der Datenbank.`, "Löschen"))) return;
  await api("vehicles/" + encodeURIComponent(S.vehicle.id), { method: "DELETE" });
  await loadVehicles();
});

// ------------------------------------------------------------------ connection
async function loadPorts(prefer) {
  const r = await api("ports");
  S.ports = r.ports;
  const sel = $("#portSel");
  sel.innerHTML = r.ports.map((p) => `<option value="${esc(p.path)}">${esc(p.path)} – ${esc(p.label)}${p.chip ? " (" + esc(p.chip) + ")" : ""}</option>`).join("")
    || `<option value="">kein USB-Adapter gefunden</option>`;
  if (prefer && r.ports.some((p) => p.path === prefer)) sel.value = prefer;
  const w = [...r.warnings, ...(r.ports.find((p) => p.path === sel.value)?.warnings || [])];
  $("#portWarn").innerHTML = w.map(esc).join("<br>");
  $("#portWarn").classList.toggle("hidden", !w.length || $("#adapterSel").value === "sim");
  if (!r.ports.length && $("#adapterSel").value !== "sim") {
    $("#portWarn").innerHTML = "Kein USB-Seriell-Adapter gefunden. Kabel einstecken und ↻ drücken – oder zum Ausprobieren „Simulator“ wählen." + (w.length ? "<br>" + w.map(esc).join("<br>") : "");
    $("#portWarn").classList.remove("hidden");
  }
}
$("#portRefresh").onclick = () => loadPorts($("#portSel").value);
$("#portSel").onchange = () => loadPorts($("#portSel").value);
function updateConnForm() {
  const ad = $("#adapterSel").value;
  if (ad === "elm327") $("#modeSel").value = "obd2";
  $("#modeSel").disabled = ad === "elm327";
  $("#portSel").disabled = ad === "sim";
  $("#moduleRow").classList.toggle("hidden", $("#modeSel").value !== "vag");
  $("#autoscanBtn").disabled = !(S.vehicle?.modules?.length);
  $("#portWarn").classList.toggle("hidden", ad === "sim" || !$("#portWarn").innerHTML);
}
$("#adapterSel").onchange = updateConnForm;
$("#modeSel").onchange = updateConnForm;
function connCfg(address) {
  return {
    adapter: $("#adapterSel").value, port: $("#portSel").value, mode: $("#modeSel").value,
    address: address || $("#addrInput").value.trim() || $("#moduleSel").value || "01",
    baud: $("#baudSel").value, vehicle_id: S.vehicle?.id,
  };
}
async function connect(address) {
  const cfg = connCfg(address);
  if (cfg.mode === "obd2") cfg.address = "33";
  const info = await post("connect", cfg);
  toast("Verbunden: " + info.protocol);
  renderItems();
  return info;
}
$("#connectBtn").onclick = (e) => guard(() => connect(), e.target);
$("#disconnectBtn").onclick = (e) => guard(() => post("disconnect"), e.target);
$("#autoscanBtn").onclick = (e) => guard(async () => {
  $("#scanBox").classList.remove("hidden");
  $("#scanTbl tbody").innerHTML = "";
  $("#scanBar").style.width = "0";
  const res = await post("autoscan", connCfg());
  const n = res.filter((r) => r.ok).length, f = res.reduce((a, r) => a + (r.faults?.length || 0), 0);
  toast(`Auto-Scan fertig: ${n}/${res.length} Steuergeräte erreicht, ${f} Fehler`);
}, e.target);
$("#scanCancel").onclick = () => post("autoscan/cancel");
function onScan(d) {
  $("#scanBox").classList.remove("hidden");
  $("#scanBar").style.width = ((d.i + (d.state === "fertig" ? 1 : 0.5)) / d.n * 100) + "%";
  if (d.state !== "fertig") return;
  const r = d.result;
  const txt = r.ok ? (r.faults.length ? `<b style="color:var(--bad)">${r.faults.length} Fehler</b>: ` +
    r.faults.map((f) => esc(f.code + (f.pcode ? "/" + f.pcode : "") + " " + (f.text || ""))).join("; ") : `<span style="color:var(--ok)">OK, keine Fehler</span>`) +
    `<div class="hint">${esc(r.ident)}</div>` : `<span class="hint">${esc(r.error)}</span>`;
  $("#scanTbl tbody").insertAdjacentHTML("beforeend", `<tr><td>${esc(r.module)}</td><td>${esc(r.name)}</td><td>${txt}</td></tr>`);
}

function applyStatus(e) {
  if (!e) return;
  const prevConn = S.status?.engine?.connection;
  S.status = S.status || {};
  S.status.engine = e;
  if (e.live_items?.length && JSON.stringify(e.live_items) !== JSON.stringify(S.live.items)) { S.live.items = [...e.live_items]; renderItems(); }
  const chip = $("#connChip");
  const c = e.connection;
  let cls = "conn", txt = e.state;
  if (e.busy) { cls += " busy"; txt = e.busy; }
  else if (c) { cls += " ok"; txt = `${c.protocol} · ${c.address} · ${c.ident || ""}`; }
  else if (e.state === "fehler" || e.state === "wiederverbinden") { cls += " err"; txt = e.state === "wiederverbinden" ? "Verbindung verloren – verbinde neu …" : "Fehler: " + e.error; }
  chip.className = cls;
  $("#connText").textContent = txt;
  chip.title = txt;
  $("#rateText").textContent = c && e.live_items.length ? `${e.rate} Abfr./s` : "";
  const rec = $("#recBtn");
  rec.classList.toggle("on", !!e.recording);
  rec.textContent = e.recording ? `■ Stopp (${fmtDur(Date.now() / 1000 - e.recording.started)})` : "● Aufnahme";
  const info = [["Status", e.state + (e.error ? " – " + e.error : "")]];
  if (c) info.push(["Protokoll", c.protocol], ["Adresse", c.address], ["Ident", c.ident || "–"], ["Baudrate", c.baud || "–"]);
  if (e.recording) info.push(["Aufnahme", `#${e.recording.session_id}, ${e.recording.samples} Messpunkte`]);
  $("#connInfo").innerHTML = info.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("");
  $("#faultsModule").textContent = c ? `Steuergerät ${c.address}: ${moduleName(c.address)}` : "Nicht verbunden";
  if (JSON.stringify(prevConn) !== JSON.stringify(c) && S.view === "live") renderItems();
  renderBasic(e);
}
function moduleName(addr) {
  if (addr === "33") return "OBD-II Motor";
  return (S.vehicle?.modules || []).find((m) => m.address === addr)?.name || "Steuergerät " + addr;
}

// ------------------------------------------------------------------ faults
function faultHtml(f, i) {
  const title = `${f.code}${f.pcode && f.pcode !== f.code ? " · " + f.pcode : ""}`;
  return `<div class="fault ${f.sporadic ? "spor" : ""}">
    <div class="code">${esc(title)}${f.sporadic ? '<span class="badge">sporadisch</span>' : ""}</div>
    <div class="txt">${esc(f.text || "(keine Beschreibung in der Tabelle – KI fragen)")}</div>
    <div class="meta">${esc(f.type || "")}${f.raw_status != null ? " · Status 0x" + Number(f.raw_status).toString(16).toUpperCase().padStart(2, "0") : ""}</div>
    <button data-ask="${i}">KI fragen</button></div>`;
}
let lastFaults = [];
function renderFaults(res) {
  lastFaults = res.faults;
  let html = res.faults.length ? res.faults.map(faultHtml).join("") : `<div class="nofault">Kein Fehler gespeichert (${esc(res.module_name)}).</div>`;
  if (res.status) {
    const st = res.status;
    html = `<div class="card"><b>MIL:</b> ${st.mil ? '<span style="color:var(--bad)">AN</span>' : "aus"} · Readiness: ` +
      (st.readiness || []).map((r) => `${esc(r.name)} ${r.ready ? "✓" : "✗"}`).join(", ") + `</div>` + html;
  }
  $("#faultList").innerHTML = html;
  $$("#faultList [data-ask]").forEach((b) => b.onclick = () => {
    const f = lastFaults[+b.dataset.ask];
    askChat(`Erkläre den Fehler ${f.code}${f.pcode ? " (" + f.pcode + ")" : ""} „${f.text}“ (${f.type || ""}${f.sporadic ? ", sporadisch" : ""}) für dieses Fahrzeug: mögliche Ursachen nach Wahrscheinlichkeit, wie ich sie mit dem Tool und einfachen Mitteln prüfe, und typische Reparatur.`);
  });
}
$("#readFaultsBtn").onclick = (e) => guard(async () => { renderFaults(await post("faults/read")); loadScanHist(); }, e.target);
$("#clearFaultsBtn").onclick = (e) => guard(async () => {
  const ok = await confirmDlg(`<h3>Fehlerspeicher löschen?</h3><p>Der aktuelle Stand wird vorher automatisch gespeichert.</p>
    <p class="hint">Hinweis: Beim Löschen werden auch Readiness-Codes zurückgesetzt (wichtig vor der AU/HU) und Adaptionen bleiben erhalten. Sporadische Fehler kommen wieder, wenn die Ursache noch besteht.</p>`, "Löschen");
  if (!ok) return;
  const r = await post("faults/clear", { confirm: true });
  renderFaults(r.after);
  toast(`Gelöscht. Vorher ${r.before.faults.length}, jetzt ${r.after.faults.length} Einträge.`);
  loadScanHist();
}, e.target);
$("#askFaultsBtn").onclick = () => askChat("Bewerte den Fehlerspeicher: Welche Einträge hängen zusammen, was ist die wahrscheinlichste gemeinsame Ursache, und in welcher Reihenfolge soll ich prüfen?");
async function loadScanHist() {
  if (!S.vehicle) return;
  S.scans = await api("scans?vehicle=" + encodeURIComponent(S.vehicle.id));
  const mods = [...new Set(S.scans.map((x) => x.module))].sort();
  const ms = $("#scanMod"), cur = ms.value;
  ms.innerHTML = '<option value="">alle Steuergeräte</option>' + mods.map((m) => `<option value="${esc(m)}">${esc(m)} ${esc(moduleName(m))}</option>`).join("");
  ms.value = mods.includes(cur) ? cur : "";
  renderScanHist();
}
function inRange(t, fromId, toId) {
  const f = $(fromId).value, to = $(toId).value;
  if (f && t < new Date(f + "T00:00:00").getTime() / 1000) return false;
  if (to && t > new Date(to + "T23:59:59").getTime() / 1000) return false;
  return true;
}
S.scanSel = new Set();
function renderScanHist() {
  const rows = (S.scans || []).filter((x) => inRange(x.t, "#scanFrom", "#scanTo") && (!$("#scanMod").value || x.module === $("#scanMod").value));
  $("#scanHist tbody").innerHTML = rows.slice(0, 200).map((x) => `<tr><td><input type="checkbox" data-sc="${x.id}" ${S.scanSel.has(x.id) ? "checked" : ""}></td><td>${fmtTime(x.t)}</td><td>${esc(x.module)} ${esc(x.module_name)}</td>
    <td>${x.faults.length ? x.faults.map((f) => esc(f.code + (f.pcode ? "/" + f.pcode : ""))).join(", ") : '<span class="hint">keine</span>'}</td><td class="hint">${esc(x.note)}</td></tr>`).join("")
    || `<tr><td colspan="5" class="hint">Keine Abfragen im gewählten Zeitraum.</td></tr>`;
  $$("#scanHist [data-sc]").forEach((cb) => cb.onchange = () => {
    const id = +cb.dataset.sc;
    cb.checked ? S.scanSel.add(id) : S.scanSel.delete(id);
    while (S.scanSel.size > 2) S.scanSel.delete([...S.scanSel][0]);
    renderScanHist();
  });
  $("#scanCmpBtn").disabled = S.scanSel.size !== 2;
}
["#scanFrom", "#scanTo", "#scanMod"].forEach((id) => $(id).addEventListener("change", renderScanHist));
$("#scanCmpBtn").onclick = () => guard(async () => {
  const [a, b] = [...S.scanSel];
  const md = await api(`scandiff?a=${a}&b=${b}`);
  $("#scanDiff").innerHTML = MD.render(md) + `<div class="row gap"><button id="scanDiffAi">KI fragen</button><button id="scanDiffClose">Schließen</button></div>`;
  $("#scanDiff").classList.remove("hidden");
  $("#scanDiffClose").onclick = () => $("#scanDiff").classList.add("hidden");
  $("#scanDiffAi").onclick = () => askChat("Hier der Vergleich zweier Fehlerspeicher-Abfragen:\n\n" + md + "\nWas bedeutet die Veränderung, und war die Reparatur erfolgreich?");
});

// ------------------------------------------------------------------ live
const liveChart = new StripChart($("#liveChart"), { follow: 300, empty: "Live-Abfrage starten, dann erscheinen hier die Verläufe.", onReset: () => liveChart.follow(+$("#liveWindow").value) });
$("#liveWindow").onchange = (e) => liveChart.follow(+e.target.value);

function parseItem(s) {
  s = String(s).trim();
  if (!s) return null;
  if (isObd()) { const n = parseInt(s.replace(/^0x/i, ""), 16); return isNaN(n) ? null : n; }
  const n = parseInt(s, 10);
  return n >= 0 && n <= 255 ? n : null;
}
function itemName(it) {
  if (isObd()) return `${it.toString(16).toUpperCase().padStart(2, "0")} ${S.pids[it.toString(16).toUpperCase().padStart(2, "0")] || ""}`;
  const mod = S.status?.engine?.connection?.address || $("#moduleSel").value;
  const g = S.vehicle?.groups?.[mod]?.[String(it)];
  return String(it).padStart(3, "0") + (g ? " " + g.title : "");
}
function renderItems() {
  $("#itemLabel").textContent = isObd() ? "OBD-PIDs (hex):" : "Messwertblöcke:";
  $("#itemChips").innerHTML = S.live.items.map((it, i) => `<span class="chip" data-i="${i}">${esc(itemName(it))} <span class="x">✕</span></span>`).join("")
    || '<span class="hint">keine ausgewählt</span>';
  $$("#itemChips .chip").forEach((c) => c.onclick = () => { S.live.items.splice(+c.dataset.i, 1); renderItems(); });
  let hints = "";
  const conn = S.status?.engine?.connection;
  if (isObd()) {
    const sup = conn?.supported || Object.keys(S.pids).map((h) => parseInt(h, 16));
    hints = "Verfügbar: " + sup.filter((p) => S.pids[p.toString(16).toUpperCase().padStart(2, "0")]).map((p) =>
      `<span class="chip" data-add="${p}">${esc(itemName(p))}</span>`).join(" ");
  } else {
    const mod = conn?.address || $("#moduleSel").value;
    const groups = S.vehicle?.groups?.[mod] || {};
    const keys = Object.keys(groups);
    hints = keys.length ? `Bekannte Blöcke für ${esc(mod)} (typische Belegung): ` + keys.map((k) => `<span class="chip" data-add="${k}">${esc(itemName(+k))}</span>`).join(" ")
      : "Für dieses Steuergerät sind keine Blöcke hinterlegt – einfach Nummern 1–255 ausprobieren.";
  }
  $("#groupHints").innerHTML = hints;
  $$("#groupHints [data-add]").forEach((c) => c.onclick = () => addItem(+c.dataset.add));
}
function addItem(it) {
  if (it == null || S.live.items.includes(it)) return;
  if (S.live.items.length >= 8) return toast("Maximal 8 gleichzeitig (K-Line ist langsam).", true);
  S.live.items.push(it);
  renderItems();
}
$("#itemAdd").onclick = () => { addItem(parseItem($("#itemInput").value)); $("#itemInput").value = ""; };
$("#itemInput").addEventListener("keydown", (e) => { if (e.key === "Enter") $("#itemAdd").click(); });
function renderPresets() {
  const ps = S.vehicle?.live_presets || [];
  $("#presets").innerHTML = ps.map((p, i) => `<span class="chip" data-p="${i}" title="Steuergerät ${esc(p.module)}">${esc(p.name)}</span>`).join("") || '<span class="hint">keine</span>';
  $$("#presets .chip").forEach((c) => c.onclick = () => guard(async () => {
    const p = ps[+c.dataset.p];
    const conn = S.status?.engine?.connection;
    const wantObd = p.module === "obd";
    if (!wantObd && (!conn || conn.address !== p.module || conn.mode !== "vag")) {
      $("#modeSel").value = "vag"; updateConnForm();
      toast(`Verbinde mit Steuergerät ${p.module} …`);
      await connect(p.module);
    } else if (wantObd && (!conn || conn.mode !== "obd2")) {
      $("#modeSel").value = "obd2"; updateConnForm();
      await connect("33");
    }
    S.live.items = [...p.items];
    renderItems();
    await startLive();
  }));
}
async function startLive() {
  if (!S.live.items.length) throw new Error("Erst Messwertblöcke auswählen.");
  S.live.buf = {}; S.live.meta = {};
  $("#tiles").innerHTML = "";
  await post("live", { items: S.live.items });
}
$("#liveStart").onclick = (e) => guard(startLive, e.target);
$("#liveStop").onclick = (e) => guard(() => post("live", { items: [] }), e.target);

let tileTimer = 0;
function onSamples(d) {
  for (const v of d.values) {
    S.live.meta[v.key] = v;
    if (v.value != null) {
      const b = S.live.buf[v.key] || (S.live.buf[v.key] = []);
      b.push([v.t, v.value, v.value, v.value]);
      if (b.length > 20000) b.splice(0, b.length - 15000);
    }
  }
  if (!tileTimer) tileTimer = setTimeout(() => { tileTimer = 0; renderTiles(); renderLiveChart(); }, 200);
}
function renderTiles() {
  const box = $("#tiles");
  const now = Date.now() / 1000;
  const keys = Object.keys(S.live.meta).sort((a, b) => keyOrder(a) - keyOrder(b));
  for (const k of keys) {
    const m = S.live.meta[k];
    let el = box.querySelector(`[data-k="${CSS.escape(k)}"]`);
    if (!el) {
      el = document.createElement("div");
      el.className = "tile";
      el.dataset.k = k;
      el.innerHTML = `<div class="n"></div><div class="v"></div><div class="mm"></div>`;
      box.appendChild(el);
    }
    el.className = "tile" + (m.status === "warn" ? " warn" : "") + (now - m.t > 6 ? " stale" : "");
    el.querySelector(".n").textContent = m.name;
    el.querySelector(".n").title = m.name + (m.raw?.length ? ` (roh: ${m.raw.join(", ")})` : "");
    el.querySelector(".v").innerHTML = m.value != null ? `${esc(fmtNum(m.value))}<small>${esc(m.unit)}</small>` : esc(m.text);
    el.querySelector(".mm").textContent = m.value != null ? `min ${fmtNum(m.min)} · max ${fmtNum(m.max)}${m.range ? ` · Soll ${m.range[0]}…${m.range[1]}` : ""}` : "";
  }
}
function keyOrder(k) {
  const p = k.split(":");
  return (p[1].startsWith("GE") ? 100000 : 0) + (parseInt(p[1].replace(/\D/g, ""), 10) || 0) * 10 + (+p[2] || 0);
}
function renderLiveChart() {
  const keys = Object.keys(S.live.buf).sort((a, b) => keyOrder(a) - keyOrder(b));
  liveChart.setSeries(keys.map((k) => ({ key: k, name: S.live.meta[k].name, unit: S.live.meta[k].unit, data: S.live.buf[k], range: S.live.meta[k].range })));
  liveChart.setMarkers(S.markers);
}
setInterval(() => { if (S.view === "live" && liveChart.followSec) liveChart.draw(); }, 1000);

// ------------------------------------------------------------------ recording & markers
$("#recBtn").onclick = (e) => guard(async () => {
  if (S.status?.engine?.recording) {
    const r = await post("record/stop");
    toast(`Aufnahme #${r.session_id} gespeichert`);
  } else {
    if (!S.status?.engine?.live_items?.length) throw new Error("Zuerst Live-Daten starten – aufgenommen werden die Live-Werte.");
    const r = await post("record/start", {});
    toast(`Aufnahme #${r.session_id} läuft. Leertaste = Marker setzen.`);
  }
}, e.target);
setInterval(() => { if (S.status?.engine?.recording) applyStatus(S.status.engine); }, 1000);
let markerCount = 0;
async function setMarker(ask) {
  let label = `Marker ${++markerCount}`;
  if (ask) {
    const l = prompt("Was ist gerade passiert? (z. B. Ruckeln, Leerlauf schwankt)", "Symptom");
    if (l === null) return;
    label = l || label;
  }
  await post("marker", { label });
  toast("⚑ " + label + (S.status?.engine?.recording ? "" : " (keine Aufnahme aktiv – nur im Live-Diagramm)"), false, 1500);
}
$("#markBtn").onclick = () => guard(() => setMarker(!document.body.classList.contains("drive")));
$("#driveBtn").onclick = () => { document.body.classList.toggle("drive"); if (document.body.classList.contains("drive")) show("live"); };

// ------------------------------------------------------------------ sessions
S.sessSel = new Set();
async function loadSessions() {
  if (!S.vehicle) return;
  S.sessions = await api("sessions?vehicle=" + encodeURIComponent(S.vehicle.id));
  renderSessions();
}
function renderSessions() {
  const q = $("#sessSearch").value.trim().toLowerCase();
  const rows = (S.sessions || []).filter((x) => inRange(x.started, "#sessFrom", "#sessTo") &&
    (!q || (x.title + " " + (x.notes || "")).toLowerCase().includes(q)));
  $("#sessTbl tbody").innerHTML = rows.map((x) => `<tr data-id="${x.id}" class="${S.session === x.id ? "sel" : ""}"><td><input type="checkbox" data-cmp="${x.id}" ${S.sessSel.has(x.id) ? "checked" : ""}></td><td>${fmtTime(x.started)}</td><td>${esc(x.title)}</td>
    <td>${x.ended ? fmtDur(x.ended - x.started) : "läuft"}</td><td>${x.n_markers || ""}</td></tr>`).join("")
    || `<tr><td colspan="5" class="hint">Keine Aufnahmen im Zeitraum. Live-Daten starten → „● Aufnahme“.</td></tr>`;
  $$("#sessTbl tbody tr[data-id]").forEach((tr) => tr.onclick = (e) => { if (!e.target.matches("input")) openSession(+tr.dataset.id); });
  $$("#sessTbl [data-cmp]").forEach((cb) => cb.onchange = () => {
    const id = +cb.dataset.cmp;
    cb.checked ? S.sessSel.add(id) : S.sessSel.delete(id);
    while (S.sessSel.size > 2) S.sessSel.delete([...S.sessSel][0]);
    renderSessions();
  });
  $("#sessCmpBtn").disabled = S.sessSel.size !== 2;
  $("#sessCmpBtn").textContent = S.sessSel.size === 2 ? `Vergleichen: #${[...S.sessSel].join(" ↔ #")}` : "Vorher/Nachher: zwei Aufnahmen markieren";
}
["#sessFrom", "#sessTo"].forEach((id) => $(id).addEventListener("change", renderSessions));
$("#sessSearch").addEventListener("input", renderSessions);
$("#sessCmpBtn").onclick = () => guard(() => openCompare(...[...S.sessSel]));
let sessChart = null;
async function openSession(id) {
  S.session = id;
  $$("#sessTbl tbody tr").forEach((tr) => tr.classList.toggle("sel", +tr.dataset.id === id));
  const s = await api("sessions/" + id);
  S.sessData = s;
  $("#ctxSessName").textContent = "#" + id;
  const dur = (s.ended || Date.now() / 1000) - s.started;
  $("#sessDetail").innerHTML = `
    <div class="row gap"><input id="sessTitle" value="${esc(s.title)}"><button id="sessSave">Speichern</button></div>
    <p class="hint">${fmtTime(s.started)} · ${fmtDur(dur)} · ${esc(s.info?.connection?.protocol || "")} · ${esc(s.info?.connection?.ident || "")}</p>
    <div class="row gap wrap">
      <button id="sessAi" class="primary">Im KI-Chat auswerten</button>
      <button id="sessMd">Export Markdown</button>
      <button id="sessCsv">Export CSV</button>
      <button id="sessPdf">Bericht / PDF</button>
      <span class="spacer"></span>
      <button id="sessDel" class="danger">Löschen</button>
    </div>
    <div class="chips" id="sessChans" style="margin:12px 0 4px"></div>
    <canvas id="sessChart" class="chart" style="height:460px"></canvas>
    <p class="hint">Mausrad = Zoom (lädt feinere Daten nach), Ziehen = Verschieben, Doppelklick = alles</p>
    <h3>Statistik</h3>
    <table class="tbl"><thead><tr><th>Messwert</th><th>Einheit</th><th class="num">n</th><th class="num">min</th><th class="num">Mittel</th><th class="num">max</th></tr></thead><tbody>
    ${s.channels.map((c) => `<tr><td>${esc(c.name)}</td><td>${esc(c.unit)}</td><td class="num">${c.n}</td><td class="num">${fmtNum(c.min)}</td><td class="num">${fmtNum(c.avg)}</td><td class="num">${fmtNum(c.max)}</td></tr>`).join("")}
    </tbody></table>
    <h3>Marker</h3>
    ${s.markers.length ? "<ul>" + s.markers.map((m) => `<li>${fmtDur(m.t - s.started)} – ${esc(m.label)}</li>`).join("") + "</ul>" : '<p class="hint">keine</p>'}
    <label>Notizen zur Aufnahme (gehen in den KI-Kontext)<textarea id="sessNotes" rows="3">${esc(s.notes || "")}</textarea></label>`;
  const visible = new Set(s.channels.slice(0, 6).map((c) => c.id));
  const renderChans = () => {
    $("#sessChans").innerHTML = s.channels.map((c) => `<span class="chip ${visible.has(c.id) ? "on" : ""}" data-c="${c.id}">${esc(c.name)}</span>`).join("");
    $$("#sessChans .chip").forEach((el) => el.onclick = () => { const id2 = +el.dataset.c; visible.has(id2) ? visible.delete(id2) : visible.add(id2); renderChans(); loadSeries(); });
  };
  sessChart = new StripChart($("#sessChart"), { onRange: (r) => loadSeries(r), onReset: () => loadSeries() });
  async function loadSeries(range) {
    const ids = [...visible];
    if (!ids.length) { sessChart.setSeries([]); return; }
    const q = `sessions/${id}/series?ch=${ids.join(",")}&points=${Math.round($("#sessChart").clientWidth * 1.2)}` + (range ? `&t0=${range[0]}&t1=${range[1]}` : "");
    const data = await api(q);
    const keep = range ? sessChart.view : null;
    sessChart.setSeries(s.channels.filter((c) => visible.has(c.id)).map((c) => ({ name: c.name, unit: c.unit, data: data[c.id] || [], gap: Math.max(10, dur / 200) })));
    if (keep) sessChart.view = keep;
    sessChart.setMarkers(s.markers);
  }
  renderChans();
  loadSeries();
  $("#sessSave").onclick = () => guard(async () => { await post("sessions/" + id, { title: $("#sessTitle").value, notes: $("#sessNotes").value }); loadSessions(); toast("Gespeichert"); });
  $("#sessNotes").onchange = () => post("sessions/" + id, { notes: $("#sessNotes").value });
  $("#sessAi").onclick = () => { $("#ctxSess").checked = true; openChat(); askChat("Werte die ausgewählte Aufnahme aus: Was ist auffällig (auch an den Markern), was bedeutet das, und was soll ich als Nächstes prüfen oder messen?"); };
  $("#sessMd").onclick = () => { location.href = `/api/report?session=${id}&vehicle=${encodeURIComponent(S.vehicle.id)}&dl=1`; };
  $("#sessCsv").onclick = () => { location.href = `/api/sessions/${id}/csv`; };
  $("#sessPdf").onclick = () => window.open(`/report.html?session=${id}&vehicle=${encodeURIComponent(S.vehicle.id)}`, "_blank");
  $("#sessDel").onclick = () => guard(async () => {
    if (!(await confirmDlg(`Aufnahme <b>#${id}</b> endgültig löschen?`, "Löschen"))) return;
    await api("sessions/" + id, { method: "DELETE" });
    S.session = null; $("#ctxSess").checked = false; $("#ctxSessName").textContent = "";
    $("#sessDetail").innerHTML = '<p class="hint">Gelöscht.</p>';
    loadSessions();
  });
}

// ------------------------------------------------------------------ settings
function fillSettings() {
  const a = S.config.ai;
  $("#aiProvider").value = a.provider;
  $("#anKey").value = a.anthropic.api_key || "";
  $("#anModel").value = a.anthropic.model || "";
  $("#anEffort").value = a.anthropic.effort || "medium";
  $("#anEnv").textContent = a.env_key ? "ANTHROPIC_API_KEY ist gesetzt und wird genutzt, wenn hier kein Schlüssel steht." : "Schlüssel aus der Claude Console (platform.claude.com). Er bleibt lokal in data/config.json.";
  $("#oaUrl").value = a.openai.base_url || "";
  $("#oaModel").value = a.openai.model || "";
  $("#oaKey").value = a.openai.api_key || "";
  $("#aiDetail").value = a.detail || "normal";
  $("#aiMask").checked = !!a.mask_vin;
  updateAiForm();
}
function updateAiForm() {
  $("#aiAnthropic").classList.toggle("hidden", $("#aiProvider").value !== "anthropic");
  $("#aiOpenai").classList.toggle("hidden", $("#aiProvider").value !== "openai");
}
$("#aiProvider").onchange = updateAiForm;
async function saveAi() {
  S.config = await post("config", { ai: {
    provider: $("#aiProvider").value, detail: $("#aiDetail").value, mask_vin: $("#aiMask").checked,
    anthropic: { api_key: $("#anKey").value.trim(), model: $("#anModel").value.trim(), effort: $("#anEffort").value },
    openai: { base_url: $("#oaUrl").value.trim(), model: $("#oaModel").value.trim(), api_key: $("#oaKey").value.trim() },
  } });
  fillSettings();
}
$("#aiSave").onclick = (e) => guard(async () => { await saveAi(); toast("Gespeichert"); }, e.target);
$("#aiTest").onclick = (e) => guard(async () => {
  await saveAi();
  $("#aiTestRes").textContent = "teste …";
  const r = await post("ai/test");
  $("#aiTestRes").textContent = r.answer.slice(0, 200);
}, e.target);
$("#oaFetch").onclick = (e) => guard(async () => {
  await saveAi();
  const models = await api("ai/models");
  $("#oaModels").innerHTML = models.map((m) => `<option>${esc(m)}</option>`).join("");
  toast(models.length + " Modelle gefunden");
}, e.target);

// ------------------------------------------------------------------ log
async function loadLog() {
  const lines = await api("log?n=1500");
  const p = $("#logPre");
  p.textContent = lines.join("\n") + "\n";
  p.scrollTop = p.scrollHeight;
}
$("#logRefresh").onclick = loadLog;
$("#logDl").onclick = () => { location.href = "/api/log?dl=1"; };

// ------------------------------------------------------------------ chat
function openChat() {
  $("#chat").classList.remove("hidden");
  liveChart.draw();
}
$("#chatBtn").onclick = () => { $("#chat").classList.toggle("hidden"); liveChart.draw(); };
function saveChat() { localStorage.setItem("chat:" + (S.vehicle?.id || ""), JSON.stringify(S.chat.slice(-60))); }
function msgEl(m, i) {
  const d = document.createElement("div");
  d.className = "msg " + m.role;
  if (m.role === "user") d.textContent = m.content;
  else {
    d.innerHTML = `<div class="body">${MD.render(m.content)}</div><div class="tools"><button data-a="copy">Kopieren</button><button data-a="md">Als .md speichern</button><button data-a="pdf">Drucken/PDF</button></div>`;
    d.querySelector('[data-a="copy"]').onclick = () => navigator.clipboard.writeText(m.content).then(() => toast("Kopiert"));
    d.querySelector('[data-a="md"]').onclick = () => download(`ki-antwort-${new Date().toISOString().slice(0, 16).replace(/[:T]/g, "")}.md`, m.content);
    d.querySelector('[data-a="pdf"]').onclick = () => { localStorage.setItem("printMd", m.content); window.open("/report.html?local=1", "_blank"); };
  }
  return d;
}
function renderChat() {
  const log = $("#chatLog");
  log.innerHTML = "";
  if (!S.chat.length) log.innerHTML = `<p class="hint">Frag mich zu Fehlercodes, Live-Werten oder Aufnahmen. Ich sehe automatisch die oben angehakten Daten aus dem Tool.<br><br>Ohne eingerichtete KI: Aufnahme → „Export Markdown“ und die Datei in einen beliebigen KI-Chat ziehen.</p>`;
  S.chat.forEach((m, i) => log.appendChild(msgEl(m, i)));
  log.scrollTop = log.scrollHeight;
}
function chatContext() {
  return { vehicle_id: S.vehicle?.id, scans: $("#ctxScans").checked, live: $("#ctxLive").checked,
    session_id: $("#ctxSess").checked && S.session ? S.session : null, docs: $("#ctxDocs").checked,
    compare: $("#ctxCmp").checked && S.compare ? S.compare : null };
}
async function askChat(q) {
  openChat();
  if (S.chatAbort) return toast("Antwort läuft noch …", true);
  q = q.trim();
  if (!q) return;
  S.chat.push({ role: "user", content: q });
  renderChat();
  const m = { role: "assistant", content: "" };
  S.chat.push(m);
  const el = msgEl(m);
  el.querySelector(".body").innerHTML = '<span class="hint">denkt nach …</span>';
  $("#chatLog").appendChild(el);
  const ctrl = new AbortController();
  S.chatAbort = ctrl;
  $("#chatSend").textContent = "Stopp";
  try {
    const r = await fetch("/api/chat", { method: "POST", headers: { "Content-Type": "application/json" }, signal: ctrl.signal,
      body: JSON.stringify({ messages: S.chat.slice(0, -1).slice(-20), context: chatContext() }) });
    const reader = r.body.getReader();
    const dec = new TextDecoder();
    let last = 0;
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      m.content += dec.decode(value, { stream: true });
      if (Date.now() - last > 120) {
        last = Date.now();
        el.querySelector(".body").innerHTML = MD.render(m.content);
        const log = $("#chatLog");
        if (log.scrollHeight - log.scrollTop - log.clientHeight < 200) log.scrollTop = log.scrollHeight;
      }
    }
  } catch (e) {
    if (e.name !== "AbortError") m.content += "\n\n**Fehler:** " + e.message;
    else m.content += "\n\n_(abgebrochen)_";
  } finally {
    S.chatAbort = null;
    $("#chatSend").textContent = "Senden";
    if (!m.content.trim()) m.content = "_(keine Antwort)_";
    saveChat();
    renderChat();
  }
}
$("#chatForm").onsubmit = (e) => {
  e.preventDefault();
  if (S.chatAbort) { S.chatAbort.abort(); return; }
  const q = $("#chatInput").value;
  $("#chatInput").value = "";
  askChat(q);
};
$("#chatInput").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("#chatForm").requestSubmit(); } });
$$(".quick button").forEach((b) => b.onclick = () => askChat(b.dataset.q));
$("#chatClear").onclick = async () => { if (await confirmDlg("Chat-Verlauf für dieses Fahrzeug leeren?", "Leeren")) { S.chat = []; saveChat(); renderChat(); } };
$("#chatExport").onclick = () => download("ki-chat.md", S.chat.map((m) => (m.role === "user" ? "## Frage\n\n" : "## Antwort\n\n") + m.content).join("\n\n"));
$("#ctxShow").onclick = (e) => guard(async () => {
  e.preventDefault();
  const c = chatContext();
  const q = $("#chatInput").value || S.chat.filter((m) => m.role === "user").slice(-1)[0]?.content || "";
  const md = await api(`ai/context?vehicle=${encodeURIComponent(c.vehicle_id || "")}&live=${c.live ? 1 : 0}&scans=${c.scans ? 1 : 0}&docs=${c.docs ? 1 : 0}` +
    `${c.session_id ? "&session=" + c.session_id : ""}${c.compare ? "&compare=" + c.compare.join(",") : ""}&q=${encodeURIComponent(q)}`);
  await confirmDlg(`<h3>Kontext für die KI (${md.length} Zeichen)</h3><pre>${esc(md)}</pre>`, "Schließen");
});

// ------------------------------------------------------------------ keyboard
document.addEventListener("keydown", (e) => {
  if (e.target.matches("input, textarea, select") || e.ctrlKey || e.metaKey || e.altKey || $("#dlg").open) return;
  if (e.code === "Space") { e.preventDefault(); guard(() => setMarker(false)); }
  else if (e.key === "r" || e.key === "R") $("#recBtn").click();
  else if (e.key === "f" || e.key === "F") $("#driveBtn").click();
  else if (e.key === "k" || e.key === "K") $("#chatBtn").click();
  else if (/^[1-7]$/.test(e.key)) show($$(".side a")[+e.key - 1].dataset.view);
});
if (matchMedia("(prefers-color-scheme: light)").matches && localStorage.getItem("theme") !== "dark") document.documentElement.classList.add("light");

// init() wird am Ende von features.js aufgerufen
