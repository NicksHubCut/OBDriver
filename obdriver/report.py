"""Markdown-Berichte. Dieselben Texte dienen als Kontext für den KI-Chat und als Export."""
import csv
import io
import math
import time


def _ts(t):
    return time.strftime("%d.%m.%Y %H:%M:%S", time.localtime(t)) if t else "–"


def _f(v):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "–"
    v = float(v)
    if abs(v) >= 100:
        return f"{v:.0f}"
    if abs(v) >= 10:
        return f"{v:.1f}"
    return f"{v:.2f}"


def mask_vin(vin, mask):
    if not vin or not mask:
        return vin
    return vin[:3] + "*" * max(0, len(vin) - 7) + vin[-4:] if len(vin) > 7 else "***"


def vehicle_md(v, mask=True):
    if not v:
        return "## Fahrzeug\n\nKein Fahrzeug ausgewählt.\n"
    lines = ["## Fahrzeug", "",
             f"- **{v.get('name', '')}**: {v.get('make', '')} {v.get('model', '')}, Baujahr {v.get('year', '')}",
             f"- Motor: {v.get('engine', '')}" + (f" (MKB {v['engine_code']})" if v.get("engine_code") else "")]
    if v.get("vin"):
        lines.append(f"- FIN: {mask_vin(v['vin'], mask)}")
    if v.get("mileage"):
        lines.append(f"- Kilometerstand: {v['mileage']} km")
    if v.get("diag"):
        lines.append(f"- Diagnose-Schnittstelle: {v['diag']}")
    if v.get("notes"):
        lines += ["", "### Notizen / Symptome des Besitzers", "", v["notes"]]
    if v.get("weak_points"):
        lines += ["", "### Bekannte typische Schwachstellen (allgemeine Hinweise, nicht fahrzeugspezifisch geprüft)", ""]
        lines += [f"- {w}" for w in v["weak_points"]]
    return "\n".join(lines) + "\n"


def scan_md(s):
    lines = [f"### Steuergerät {s['module']} – {s.get('module_name', '')}",
             f"Zeit: {_ts(s['t'])} · Protokoll: {s.get('protocol', '')}" + (f" · Hinweis: {s['note']}" if s.get("note") else ""),
             f"Ident: `{s.get('ident', '')}`", ""]
    st = s.get("status")
    if st:
        lines.append(f"MIL (Motorkontrollleuchte): {'AN' if st.get('mil') else 'aus'}, gespeicherte Codes laut ECU: {st.get('dtc_count')}")
        if st.get("readiness"):
            lines.append("Readiness: " + ", ".join(f"{r['name']} {'✓' if r['ready'] else '✗ nicht fertig'}" for r in st["readiness"]))
        lines.append("")
    if not s["faults"]:
        lines.append("Kein Fehler gespeichert.")
    else:
        lines += ["| Code | P-Code | Beschreibung | Fehlerart | sporadisch |", "|---|---|---|---|---|"]
        for f in s["faults"]:
            lines.append(f"| {f.get('code', '')} | {f.get('pcode', '')} | {f.get('text', '') or '(unbekannt)'} | "
                         f"{f.get('type', '')} | {'ja' if f.get('sporadic') else ''} |")
    return "\n".join(lines) + "\n"


def scans_md(scans):
    if not scans:
        return "## Fehlerspeicher\n\nNoch keine Fehlerspeicher-Abfrage gespeichert.\n"
    return "## Fehlerspeicher\n\n" + "\n".join(scan_md(s) for s in scans)


def live_md(snapshot):
    if not snapshot:
        return ""
    lines = ["## Aktuelle Live-Werte", "", f"Stand: {_ts(time.time())}", "",
             "| Messwert | aktuell | min | max | Einheit | Richtwert | Bewertung |", "|---|---|---|---|---|---|---|"]
    for e in snapshot:
        rng = f"{e['range'][0]} … {e['range'][1]}" if e.get("range") else ""
        cur = _f(e["value"]) if e["value"] is not None else e.get("text", "")
        lines.append(f"| {e['name']} | {cur} | {_f(e.get('min'))} | {_f(e.get('max'))} | {e.get('unit', '')} | "
                     f"{rng} | {'⚠ außerhalb' if e.get('status') == 'warn' else ''} |")
    return "\n".join(lines) + "\n"


def session_md(store, sid, detail="normal"):
    s = store.session(sid)
    if not s:
        return ""
    dur = (s["ended"] or time.time()) - s["started"]
    lines = [f"## Aufnahme #{s['id']}: {s['title']}", "",
             f"Start: {_ts(s['started'])} · Dauer: {int(dur // 60)} min {int(dur % 60)} s",
             f"Verbindung: {(s['info'].get('connection') or {}).get('protocol', '')} – "
             f"`{(s['info'].get('connection') or {}).get('ident', '')}`"]
    if s.get("notes"):
        lines += ["", f"Notizen: {s['notes']}"]
    lines += ["", "### Statistik je Messwert", "",
              "| Messwert | Einheit | Messungen | min | Mittel | max |", "|---|---|---|---|---|---|"]
    for c in s["channels"]:
        lines.append(f"| {c['name']} | {c['unit']} | {c['n']} | {_f(c['min'])} | {_f(c['avg'])} | {_f(c['max'])} |")
    if s["markers"]:
        lines += ["", "### Marker (vom Fahrer gesetzt, z. B. wenn ein Symptom auftritt)", ""]
        for m in s["markers"]:
            rel = m["t"] - s["started"]
            lines.append(f"- **{m['label']}** bei {int(rel // 60):02d}:{int(rel % 60):02d} ({_ts(m['t'])})")
            vals = []
            for c in s["channels"]:
                w = store.window(c["id"], m["t"] - 5, m["t"] + 5)
                if w:
                    before = [r["v"] for r in w if r["t"] <= m["t"]]
                    after = [r["v"] for r in w if r["t"] > m["t"]]
                    vals.append(f"{c['name']}: davor {_f(before[-1]) if before else '–'}, danach "
                                f"{_f(min(after)) if after else '–'} … {_f(max(after)) if after else '–'} {c['unit']}")
            if vals:
                lines.append("  - Werte um den Marker (5 s davor / 5 s danach min … max): " + "; ".join(vals))
    pts = {"kompakt": 12, "normal": 30, "ausführlich": 80}.get(detail, 30)
    if detail != "kompakt" and s["channels"]:
        lines += ["", f"### Verlauf (verdichtet auf ca. {pts} Zeitpunkte, Mittelwerte)", ""]
        series = {c["id"]: store.series(c["id"], points=pts) for c in s["channels"]}
        grid = sorted({round(p[0] - s["started"]) for ser in series.values() for p in ser})
        if len(grid) > pts:
            step = len(grid) / pts
            grid = [grid[int(i * step)] for i in range(pts)]
        header = "| t [s] | " + " | ".join(f"{c['name']} [{c['unit']}]" for c in s["channels"]) + " |"
        lines += [header, "|" + "---|" * (len(s["channels"]) + 1)]
        for g in grid:
            row = [str(g)]
            for c in s["channels"]:
                ser = series[c["id"]]
                near = min(ser, key=lambda p: abs(p[0] - s["started"] - g)) if ser else None
                row.append(_f(near[1]) if near and abs(near[0] - s["started"] - g) < max(5, dur / pts) else "")
            lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines) + "\n"


def session_csv(store, sid):
    s = store.session(sid)
    out = io.StringIO()
    w = csv.writer(out, delimiter=";")
    w.writerow(["zeit_unix", "zeit", "t_rel_s", "kanal", "einheit", "wert"])
    for c in s["channels"]:
        for r in store.window(c["id"], 0, 1e12):
            w.writerow([f"{r['t']:.3f}", _ts(r["t"]), f"{r['t'] - s['started']:.2f}", c["name"], c["unit"],
                        str(r["v"]).replace(".", ",")])
    return out.getvalue()


def full_report(store, vehicle, scans, session_id=None, snapshot=None, chat=None, detail="normal", mask=True):
    parts = [f"# Diagnosebericht – {vehicle.get('name', '') if vehicle else ''}", "",
             f"Erstellt am {_ts(time.time())} mit OBDriver.", "",
             vehicle_md(vehicle, mask), scans_md(scans)]
    if snapshot:
        parts.append(live_md(snapshot))
    if session_id:
        parts.append(session_md(store, session_id, detail))
    if chat:
        parts += ["## KI-Auswertung (Chat-Verlauf)", ""]
        for m in chat:
            who = "**Frage:**" if m["role"] == "user" else "**KI:**"
            parts += [who, "", m["content"], ""]
    parts += ["---", "_Hinweis: Automatisch erstellte Auswertung. Sicherheitsrelevante Arbeiten (Bremsen, Airbag, "
              "Lenkung) nur fachgerecht durchführen; KI-Aussagen sind Hinweise, keine Gewähr._"]
    return "\n".join(parts)
