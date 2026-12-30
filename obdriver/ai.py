"""KI-Anbindung ohne Fremdpakete (urllib): Claude (Anthropic Messages API) oder
jeder OpenAI-kompatible Server (Ollama, LM Studio, llama.cpp, vLLM …, auch per Tailscale)."""
import json
import os
import re
import urllib.error
import urllib.request

ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2026-10-21"

SYSTEM = """Du bist der KI-Diagnoseassistent in „OBDriver“, einem Diagnose-Tool für Autos (K-Line/OBD-II), das auf einem Laptop im Fahrzeug läuft. Der Nutzer ist ein technisch versierter Hobbyschrauber, der selbst repariert.

## Was das Tool kann (damit deine Vorschläge umsetzbar sind)
- Fehlerspeicher je Steuergerät lesen und löschen (vor dem Löschen wird automatisch gesichert), Auto-Scan aller Steuergeräte
- Messwertblöcke (VAG-Gruppen 001–255) bzw. OBD-II-PIDs live anzeigen, bis zu 8 gleichzeitig, über K-Line etwa 3–6 Abfragen pro Sekunde
- Langzeit-Aufnahmen mit Markern, die der Fahrer bei einem Symptom setzt
- Noch NICHT: Grundeinstellung, Anpassung, Codierung, Stellglieddiagnose. Wenn so etwas nötig ist, nenne die Funktion (z. B. „Grundeinstellung Drosselklappe, Kanal 060“) und dass dafür z. B. VCDS(-Lite) nötig ist.

## Kontext
Unter „Kontext“ steht automatisch erzeugter Inhalt aus dem Tool: Fahrzeugdaten, Fehlerspeicher (VAG-5-stellig mit P-Code, Fehlerart, sporadisch), Live-Werte mit Richtwerten und/oder eine Aufnahme (Statistik, Marker, verdichteter Verlauf). Feldbeschriftungen der Messwertblöcke sind typische Belegungen und können je Steuergerät abweichen. Wenn Werte nicht zur Beschriftung passen, sag das. Richtwerte sind grob, keine Herstellervorgaben.

## Wie du antwortest
- Deutsch, präzise, Markdown. Zuerst ein Kurzfazit in 1–3 Sätzen, dann die Details.
- Trenne klar: **Befund** (was die Daten zeigen), **Vermutung** (mit Einschätzung hoch/mittel/gering), **Nächste Prüfschritte**.
- Prüfschritte konkret und in sinnvoller Reihenfolge, billig und schnell zuerst: was prüfen oder messen, welche Messwertblöcke im Tool in welchem Betriebszustand loggen, welche Werte zu erwarten sind, welches Werkzeug, welche Teile.
- Beziehe dich auf konkrete Werte, Zeitpunkte und Marker aus dem Kontext.
- Fehlen Daten, sag genau welche (z. B. „Block 032 bei warmem Motor im Leerlauf loggen“).
- Erfinde keine Messwerte, Teilenummern oder Sollwerte. Kennzeichne Unsicherheit.
- Sicherheit: Bei Bremsen, Airbag, Lenkung, Kraftstoffsystem oder Zündhochspannung einen Warnhinweis geben und bei Bedarf eine Werkstatt empfehlen.
- Keine Anleitungen zur Manipulation von Wegfahrsperre, Kilometerstand oder Abgasreinigung.
- Bei einem Berichtswunsch: ein strukturierter Diagnosebericht mit Fahrzeug, Symptomen, Fehlerspeicher, Auffälligkeiten der Messwerte, Bewertung, priorisierten Empfehlungen und offenen Punkten."""


def _modern_claude(model):
    return bool(re.match(r"claude-(opus-5|sonnet-5|fable|mythos|haiku-5)", model or ""))


def _clean(messages):
    out = []
    for m in messages:
        if m.get("role") not in ("user", "assistant") or not str(m.get("content", "")).strip():
            continue
        if out and out[-1]["role"] == m["role"]:
            out[-1]["content"] += "\n\n" + m["content"]
        else:
            out.append({"role": m["role"], "content": str(m["content"])})
    while out and out[0]["role"] != "user":
        out.pop(0)
    return out


def _sse_lines(resp):
    for raw in resp:
        line = raw.decode("utf-8", "replace").strip()
        if line.startswith("data:"):
            yield line[5:].strip()


def _http_error(e):
    try:
        body = e.read().decode("utf-8", "replace")
        msg = json.loads(body).get("error", {})
        msg = msg.get("message") if isinstance(msg, dict) else msg
    except Exception:  # noqa: BLE001
        msg = ""
    return f"\n\n**Fehler {e.code}:** {msg or e.reason}"


def stream_chat(cfg, context_md, messages):
    """Generator: liefert Text-Stücke der Antwort."""
    ai = cfg["ai"]
    system = SYSTEM + "\n\n# Kontext (automatisch vom Tool erzeugt)\n\n" + (context_md or "(kein Kontext ausgewählt)")
    msgs = _clean(messages)
    if not msgs:
        yield "Bitte eine Frage eingeben."
        return
    provider = ai.get("provider")
    if provider == "anthropic":
        yield from _anthropic(ai["anthropic"], system, msgs)
    elif provider == "openai":
        yield from _openai(ai["openai"], system, msgs)
    else:
        yield ("Keine KI konfiguriert. Unter **Einstellungen → KI** Claude oder einen lokalen/OpenAI-kompatiblen "
               "Server eintragen. Alternativ: **Export → Markdown** und die Datei in einen beliebigen KI-Chat ziehen.")


def _anthropic(c, system, msgs):
    key = c.get("api_key") or os.environ.get("ANTHROPIC_API_KEY", "")
    if not key:
        yield "Kein Anthropic-API-Schlüssel eingetragen (Einstellungen → KI) und ANTHROPIC_API_KEY nicht gesetzt."
        return
    model = c.get("model") or "claude-opus-5-6"
    body = {"model": model, "max_tokens": 64000, "stream": True, "system": system, "messages": msgs}
    headers = {"x-api-key": key, "anthropic-version": ANTHROPIC_VERSION, "content-type": "application/json"}
    if _modern_claude(model):
        body["output_config"] = {"effort": c.get("effort") or "medium"}
        if not model.startswith("claude-haiku"):
            body["fallbacks"] = "default"
            headers["anthropic-beta"] = "server-side-fallback-2026-07-01"
    req = urllib.request.Request(ANTHROPIC_URL, data=json.dumps(body).encode(), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            for data in _sse_lines(resp):
                try:
                    ev = json.loads(data)
                except ValueError:
                    continue
                t = ev.get("type")
                if t == "content_block_delta" and ev.get("delta", {}).get("type") == "text_delta":
                    yield ev["delta"]["text"]
                elif t == "message_delta":
                    sr = ev.get("delta", {}).get("stop_reason")
                    if sr == "refusal":
                        yield "\n\n_(Die Anfrage wurde vom Modell abgelehnt.)_"
                    elif sr == "max_tokens":
                        yield "\n\n_(Antwort wegen Längenbegrenzung abgeschnitten.)_"
                elif t == "error":
                    yield f"\n\n**Fehler:** {ev.get('error', {}).get('message', '')}"
    except urllib.error.HTTPError as e:
        yield _http_error(e)
    except (urllib.error.URLError, OSError) as e:
        yield f"\n\n**Keine Verbindung zur Anthropic-API:** {getattr(e, 'reason', e)} (Internet/Hotspot?)"


def _openai(c, system, msgs):
    base = (c.get("base_url") or "http://localhost:11434/v1").rstrip("/")
    body = {"model": c.get("model") or "", "stream": True,
            "messages": [{"role": "system", "content": system}] + msgs}
    headers = {"content-type": "application/json"}
    if c.get("api_key"):
        headers["authorization"] = f"Bearer {c['api_key']}"
    if os.environ.get("EARL_GPU_BELEGUNG"):  # GPU-Disponent: Aufruf der eigenen Belegung zuordnen
        headers["X-Disponent-Belegung"] = os.environ["EARL_GPU_BELEGUNG"]
    req = urllib.request.Request(base + "/chat/completions", data=json.dumps(body).encode(), headers=headers,
                                 method="POST")
    try:
        with urllib.request.urlopen(req, timeout=600) as resp:
            for data in _sse_lines(resp):
                if data == "[DONE]":
                    break
                try:
                    ev = json.loads(data)
                except ValueError:
                    continue
                for ch in ev.get("choices", []):
                    txt = (ch.get("delta") or {}).get("content")
                    if txt:
                        yield txt
    except urllib.error.HTTPError as e:
        yield _http_error(e)
    except (urllib.error.URLError, OSError) as e:
        yield f"\n\n**Keine Verbindung zu {base}:** {getattr(e, 'reason', e)} (Server an? Tailscale verbunden?)"


def list_models(cfg):
    ai = cfg["ai"]
    if ai.get("provider") == "openai":
        c = ai["openai"]
        base = (c.get("base_url") or "").rstrip("/")
        headers = {"authorization": f"Bearer {c['api_key']}"} if c.get("api_key") else {}
        req = urllib.request.Request(base + "/models", headers=headers)
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read())
        return sorted(m.get("id", "") for m in data.get("data", []))
    if ai.get("provider") == "anthropic":
        return ["claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5", "claude-fable-5-2"]
    return []


def test(cfg):
    out = "".join(stream_chat(cfg, "", [{"role": "user", "content": "Antworte nur mit: OK, verbunden."}]))
    return out.strip()
