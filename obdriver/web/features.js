// Erweiterungen: Fahrzeugerkennung, Grundeinstellung, Vorher/Nachher-Vergleich, eigene Unterlagen.
"use strict";

// ------------------------------------------------------------------ Fahrzeugerkennung
$("#identBtn").onclick = (e) => guard(async () => {
  const box = $("#identBox");
  box.classList.remove("hidden");
  box.innerHTML = '<p class="hint">Lese FIN und Teilenummern (OBD-II, Motor, Kombiinstrument) … das dauert 10–20 s.</p>';
  const r = await post("identify", Object.assign(connCfg(), { probe: true }));
  const vin = r.vins[0];
  let html = `<h3>Erkanntes Fahrzeug</h3><dl class="kv">
    <dt>Ergebnis</dt><dd><b>${esc(r.best || r.make || "nicht eindeutig")}</b> (Sicherheit: ${esc(r.confidence)})</dd>
    ${vin ? `<dt>FIN</dt><dd><code>${esc(vin.vin)}</code> · ${esc(vin.make)} · Modelljahr ${esc(vin.year)}${vin.year_alt ? " (oder " + vin.year_alt + ")" : ""}${vin.type ? " · Typ " + esc(vin.type_code) + " = " + esc(vin.type) : ""}</dd>` : "<dt>FIN</dt><dd class='hint'>nicht auslesbar (bei älteren VAG normal)</dd>"}
    </dl>`;
  if (r.parts.length) html += `<table class="tbl"><thead><tr><th>Quelle</th><th>Teilenummer</th><th>Bauteil</th><th>Typ</th></tr></thead><tbody>` +
    r.parts.map((p) => `<tr><td>${esc(p.source)}</td><td><code>${esc(p.part)}</code></td><td>${esc(p.module)}</td><td>${esc(p.type)}</td></tr>`).join("") + "</tbody></table>";
  const errs = r.sources.filter((x) => x.error);
  if (errs.length) html += `<p class="hint">Nicht erreicht: ${errs.map((x) => esc(x.source)).join(", ")}</p>`;
  html += '<div class="row gap wrap" style="margin-top:10px">';
  r.matches.forEach((m) => { html += `<button data-use="${esc(m.id)}" class="primary">„${esc(m.name)}“ verwenden</button>`; });
  if (r.best || vin) html += `<button id="identNew">Als neues Fahrzeug anlegen</button>`;
  html += "</div>";
  box.innerHTML = html;
  $$("#identBox [data-use]").forEach((b) => b.onclick = () => guard(async () => {
    const v = S.vehicles.find((x) => x.id === b.dataset.use);
    if (vin && v && !v.vin) await post("vehicles", Object.assign({}, v, { vin: vin.vin }));
    await loadVehicles(b.dataset.use);
    toast("Fahrzeug ausgewählt" + (vin && v && !v.vin ? ", FIN übernommen" : ""));
  }));
  const nb = $("#identNew");
  if (nb) nb.onclick = () => guard(async () => {
    const name = prompt("Name für das Fahrzeug:", r.best || r.make || "Mein Auto");
    if (!name) return;
    const [make, ...model] = (r.best || r.make || "").split(" ");
    const v = await post("vehicles", { name, make: vin?.make || make || "", model: model.join(" "), year: vin?.year || "",
      vin: vin?.vin || "", default_mode: r.parts.length ? "vag" : "obd2",
      diag: r.parts.length ? "VAG (K-Line), automatisch erkannt" : "Generisches OBD-II, automatisch erkannt" });
    await loadVehicles(v.id);
    toast("Neues Fahrzeug angelegt – Steuergeräte kannst du unter Fahrzeug ergänzen");
  });
}, e.target);

// ------------------------------------------------------------------ Grundeinstellung
function renderBasicProcs() {
  const procs = S.vehicle?.procedures || [];
  $("#basicProcs").innerHTML = procs.map((p, i) => `<span class="chip" data-proc="${i}" title="Steuergerät ${esc(p.module)}, Gruppe ${p.group}">${esc(p.name)}</span>`).join("")
    || '<span class="hint">keine Vorlagen für dieses Fahrzeug</span>';
  $$("#basicProcs [data-proc]").forEach((c) => c.onclick = () => guard(() => basicWizard(procs[+c.dataset.proc])));
}
$("#basicCustom").onclick = () => guard(() => {
  const g = parseInt($("#basicGroup").value, 10);
  if (!(g > 0 && g < 256)) throw new Error("Gruppe 1–255 eingeben");
  const mod = S.status?.engine?.connection?.address || $("#moduleSel").value;
  return basicWizard({ name: `Grundeinstellung Gruppe ${String(g).padStart(3, "0")}`, module: mod, group: g, max_s: 60,
    conditions: ["Ich kenne die Funktion dieser Gruppe für dieses Steuergerät (Reparaturleitfaden)", "Zündung an, Motor so wie im Leitfaden gefordert"],
    expect: "Steuergeräteabhängig", after: "" });
});

async function basicWizard(proc) {
  let conn = S.status?.engine?.connection;
  if (!conn || conn.mode !== "vag" || conn.address !== proc.module) {
    if (!(await confirmDlg(`Für „${esc(proc.name)}“ wird eine Verbindung zu Steuergerät <b>${esc(proc.module)}</b> (${esc(moduleName(proc.module))}) aufgebaut.`, "Verbinden"))) return;
    $("#modeSel").value = "vag"; updateConnForm();
    await connect(proc.module);
    conn = S.status?.engine?.connection;
  }
  if (!conn?.basic) throw new Error("Diese Verbindung unterstützt keine Grundeinstellung.");
  const exp = conn.basic === "experimentell";
  toast("Prüfe Fehlerspeicher …");
  let faults = [];
  try { faults = (await post("faults/read")).faults; } catch (e) { faults = null; }
  const conds = proc.conditions || [];
  const body = `<div class="wizard"><h3>${esc(proc.name)}</h3>
    <p>Steuergerät ${esc(proc.module)} · Gruppe <b>${String(proc.group).padStart(3, "0")}</b> · Zeitlimit ${proc.max_s || 60} s · Protokoll ${esc(conn.protocol)}</p>
    <p class="hint">${esc(proc.expect || "")}</p>
    <p><b>Vorbedingungen – bitte bestätigen:</b></p>
    ${conds.map((c, i) => `<label class="check"><input type="checkbox" class="wz-c" data-i="${i}"> ${esc(c)}</label>`).join("")}
    ${faults === null ? '<div class="warnbox">Fehlerspeicher konnte nicht gelesen werden.</div>' :
      faults.length ? `<div class="warnbox"><b>${faults.length} Fehler gespeichert:</b> ${faults.map((f) => esc(f.code + " " + (f.text || ""))).join("; ")}<br>Meist muss der Fehlerspeicher vorher leer sein (beheben/löschen, Zündung aus/an).
        <label class="check"><input type="checkbox" class="wz-c"> trotzdem fortfahren</label></div>` : '<p style="color:var(--ok)">✓ Kein Fehler gespeichert.</p>'}
    ${exp ? `<div class="warnbox"><b>Experimentell:</b> Dieses Steuergerät spricht KWP2000. Die Befehle stammen aus einem offenen Projekt und sind nicht an jedem Steuergerät geprüft. Im Zweifel VCDS(-Lite) verwenden.
      <label class="check"><input type="checkbox" class="wz-c" id="wzExp"> Ich verstehe das Risiko und möchte es trotzdem versuchen</label></div>` : ""}
    <p class="hint">Abbruch jederzeit mit „Stopp“. Nach dem Zeitlimit beendet das Tool die Grundeinstellung selbst.</p></div>`;
  const ok = await new Promise((res) => {
    const d = $("#dlg");
    $("#dlgBody").innerHTML = body;
    const okb = $("#dlgOk");
    okb.textContent = "Grundeinstellung starten";
    const upd = () => { okb.disabled = $$(".wz-c", d).some((c) => !c.checked); };
    $$(".wz-c", d).forEach((c) => c.onchange = upd);
    upd();
    d.onclose = () => { okb.disabled = false; res(d.returnValue === "ok"); };
    d.showModal();
  });
  if (!ok) return;
  S.basicProc = proc;
  S.live.buf = {}; S.live.meta = {}; $("#tiles").innerHTML = "";
  await post("basic", { group: proc.group, max_s: proc.max_s || 60, confirm: true, experimental: exp });
  show("live");
}
function renderBasic(e) {
  const b = e?.basic, bn = $("#basicBanner");
  if (!b) { if (!bn.dataset.done) bn.classList.add("hidden"); return; }
  delete bn.dataset.done;
  const el = Math.round(Date.now() / 1000 - b.started);
  bn.className = "banner";
  bn.innerHTML = `<div><div class="hint">Grundeinstellung läuft · Gruppe ${String(b.group).padStart(3, "0")}</div>
    <div class="big">${esc(b.last_text || "…")}</div></div><div class="spacer"></div>
    <div class="big">${el} / ${b.max_s} s</div><button id="basicStop" class="danger">■ Stopp</button>`;
  $("#basicStop").onclick = () => guard(() => post("basic/stop"));
}
setInterval(() => { if (S.status?.engine?.basic) renderBasic(S.status.engine); }, 1000);
function onBasicDone(d) {
  const bn = $("#basicBanner");
  bn.dataset.done = "1";
  bn.className = "banner " + (d.ok ? "ok" : "bad");
  const after = S.basicProc?.after ? `<div class="hint">Danach: ${esc(S.basicProc.after)}</div>` : "";
  bn.innerHTML = `<div><div class="hint">Grundeinstellung Gruppe ${String(d.group).padStart(3, "0")} – ${esc(d.reason)} nach ${d.duration_s} s</div>
    <div class="big">${esc(d.result || "kein Status gemeldet")}</div>${after}</div><div class="spacer"></div>
    <button id="basicAsk">KI fragen</button><button id="basicClose">OK</button>`;
  $("#basicClose").onclick = () => { delete bn.dataset.done; bn.classList.add("hidden"); };
  $("#basicAsk").onclick = () => askChat(`Ich habe die Grundeinstellung Gruppe ${d.group} durchgeführt (${d.reason}, ${d.duration_s} s). Letzter Status: „${d.result}“. Ist das in Ordnung, und was sollte ich jetzt tun?`);
  toast(`Grundeinstellung ${d.reason}: ${d.result || "–"}`, !d.ok, 6000);
  loadHistory();
}

// ------------------------------------------------------------------ Vorher/Nachher-Vergleich
async function openCompare(a, b) {
  const [A, B] = await Promise.all([api("sessions/" + a), api("sessions/" + b)]);
  const [old, neu] = A.started <= B.started ? [A, B] : [B, A];
  S.compare = [old.id, neu.id];
  $("#ctxCmpRow").classList.remove("hidden");
  $("#ctxCmpName").textContent = `#${old.id}↔#${neu.id}`;
  const md = await api(`compare?a=${old.id}&b=${neu.id}`);
  const common = old.channels.filter((c) => neu.channels.some((d) => d.name === c.name));
  $("#sessDetail").innerHTML = `
    <div class="row gap wrap"><h3 style="margin:0">Vorher/Nachher</h3><span class="spacer"></span>
      <button id="cmpAi" class="primary">Im KI-Chat auswerten</button><button id="cmpMd">Export Markdown</button></div>
    <p class="hint"><span style="color:#4ea1ff">━ A (vorher): #${old.id} ${esc(old.title)} · ${fmtTime(old.started)}</span> &nbsp;
      <span style="color:#ff6b8b">┅ B (nachher): #${neu.id} ${esc(neu.title)} · ${fmtTime(neu.started)}</span><br>Zeitachse relativ ab Aufnahmestart.</p>
    <div class="chips" id="cmpChans" style="margin:8px 0"></div>
    <canvas id="cmpChart" class="chart" style="height:460px"></canvas>
    <div class="msg assistant" style="margin-top:12px">${MD.render(md)}</div>`;
  const visible = new Set(common.slice(0, 6).map((c) => c.name));
  const chart = new StripChart($("#cmpChart"), { relative: true, empty: "Keine gemeinsamen Messwerte" });
  async function load() {
    const names = common.filter((c) => visible.has(c.name)).map((c) => c.name);
    const ia = old.channels.filter((c) => names.includes(c.name)), ib = neu.channels.filter((c) => names.includes(c.name));
    const pts = Math.round($("#cmpChart").clientWidth);
    const [da, db] = await Promise.all([
      ia.length ? api(`sessions/${old.id}/series?ch=${ia.map((c) => c.id).join(",")}&points=${pts}`) : {},
      ib.length ? api(`sessions/${neu.id}/series?ch=${ib.map((c) => c.id).join(",")}&points=${pts}`) : {}]);
    const shift = (arr, t0) => (arr || []).map((p) => [p[0] - t0, p[1], p[2], p[3]]);
    chart.setSeries(names.map((n) => {
      const ca = ia.find((c) => c.name === n), cb = ib.find((c) => c.name === n);
      return { name: n, unit: ca.unit, color: "#4ea1ff", color2: "#ff6b8b", data: shift(da[ca.id], old.started), data2: shift(db[cb.id], neu.started) };
    }));
    chart.setMarkers([...old.markers.map((m) => ({ t: m.t - old.started, label: "A: " + m.label })),
      ...neu.markers.map((m) => ({ t: m.t - neu.started, label: "B: " + m.label }))]);
  }
  const renderChans = () => {
    $("#cmpChans").innerHTML = common.map((c) => `<span class="chip ${visible.has(c.name) ? "on" : ""}" data-n="${esc(c.name)}">${esc(c.name)}</span>`).join("")
      || '<span class="hint">Die beiden Aufnahmen haben keine gleichnamigen Messwerte – gleiche Messwertblöcke aufnehmen.</span>';
    $$("#cmpChans .chip").forEach((el) => el.onclick = () => { const n = el.dataset.n; visible.has(n) ? visible.delete(n) : visible.add(n); renderChans(); load(); });
  };
  renderChans();
  load();
  $("#cmpAi").onclick = () => { $("#ctxCmp").checked = true; openChat(); askChat("Vergleiche die beiden Aufnahmen (A = vorher, B = nachher): Was hat sich verändert, ist das eine Verbesserung, und ist das Problem damit behoben? Was sollte ich noch prüfen?"); };
  $("#cmpMd").onclick = () => { location.href = `/api/compare?a=${old.id}&b=${neu.id}&dl=1`; };
}

// ------------------------------------------------------------------ eigene Unterlagen
async function loadDocs() {
  if (!S.vehicle) return;
  const docs = await api("docs?vehicle=" + encodeURIComponent(S.vehicle.id));
  $("#docTbl tbody").innerHTML = docs.map((d) => `<tr>
    <td><a href="/api/docs/${d.id}/file" target="_blank">${esc(d.title)}</a>${d.source && /^https?:/.test(d.source) ? ` <a href="${esc(d.source)}" target="_blank" rel="noopener" class="hint">↗ Quelle</a>` : ""}${d.builtin ? ' <span class="hint">(mitgeliefert)</span>' : ""}</td>
    <td>${d.vehicle_id ? "dieses Fahrzeug" : "alle"}</td>
    <td class="hint">${d.text_len ? Math.round(d.text_len / 100) / 10 + " k Zeichen" : "kein Text"}</td>
    <td><input type="checkbox" data-ai="${d.id}" ${d.use_ai ? "checked" : ""}></td>
    <td><button data-del="${d.id}" title="Löschen">✕</button></td></tr>`).join("") || '<tr><td colspan="5" class="hint">Noch keine Unterlagen.</td></tr>';
  $$("#docTbl [data-ai]").forEach((cb) => cb.onchange = () => post("docs/" + cb.dataset.ai, { use_ai: cb.checked ? 1 : 0 }));
  $$("#docTbl [data-del]").forEach((b) => b.onclick = () => guard(async () => {
    if (!(await confirmDlg("Unterlage löschen?", "Löschen"))) return;
    await api("docs/" + b.dataset.del, { method: "DELETE" });
    loadDocs();
  }));
}
const docScope = () => ($("#docScope").value === "v" ? S.vehicle?.id || "" : "");
$("#docFile").onchange = (e) => guard(async () => {
  for (const f of e.target.files) {
    toast("Lade hoch: " + f.name);
    const r = await fetch("/api/docs", { method: "POST", body: f, headers: {
      "Content-Type": f.type || "application/octet-stream", "X-Filename": encodeURIComponent(f.name),
      "X-Vehicle": encodeURIComponent(docScope()) } });
    const j = await r.json();
    if (!r.ok) throw new Error(j.error);
    toast(`${f.name}: ${j.text_len ? j.text_len + " Zeichen Text" : ""} ${j.note || ""}`, !!j.note, 6000);
  }
  e.target.value = "";
  loadDocs();
});
$("#docUrlBtn").onclick = () => guard(async () => {
  const url = prompt("Adresse (https://…). Die Seite wird einmal geladen und als Text gespeichert:");
  if (!url) return;
  const r = await post("docs/url", { url, vehicle_id: docScope(), fetch: true });
  toast(r.note || `Gespeichert (${r.text_len} Zeichen)`, !!r.note, 6000);
  loadDocs();
});
$("#docNoteBtn").onclick = () => guard(async () => {
  const ok = await confirmDlg(`<h3>Notiz</h3><label>Titel <input id="noteTitle" placeholder="z. B. Rechnung Werkstatt März"></label>
    <label>Text <textarea id="noteText" rows="8" placeholder="Was wurde gemacht, welche Teile, Kilometerstand …"></textarea></label>`, "Speichern");
  if (!ok) return;
  await post("docs/note", { title: $("#noteTitle").value || "Notiz", text: $("#noteText").value, vehicle_id: docScope() });
  loadDocs();
});
async function loadHistory() {
  if (!S.vehicle) return;
  const ev = await api("history?vehicle=" + encodeURIComponent(S.vehicle.id));
  $("#histTbl tbody").innerHTML = ev.map((x) => `<tr><td>${fmtTime(x.t)}</td><td>${esc(x.title)}</td>
    <td>${x.data?.ok ? '<span style="color:var(--ok)">✓</span> ' : ""}${esc(x.data?.result || "")}</td></tr>`).join("")
    || '<tr><td colspan="3" class="hint">Noch keine Einträge (z. B. Grundeinstellungen).</td></tr>';
}

init().catch((e) => toast("Start fehlgeschlagen: " + e.message, true, 10000));
