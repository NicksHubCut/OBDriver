"""Webserver (nur Standardbibliothek): JSON-API, Server-Sent-Events, statische Dateien."""
import argparse
import glob
import json
import mimetypes
import os
import queue
import re
import signal
import socket
import sys
import threading
import time
import traceback
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import ai, docs as docsmod, report
from .identify import match_profiles
from .config import Config
from .engine import Bus, Engine
from .hw.ports import list_ports
from .hw.obd2 import PIDS
from .storage import Store

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(HERE, "web")
PROFILES = os.path.join(HERE, "profiles")
NOTES = os.path.join(HERE, "notes")
VERSION = "0.2.0"
MAX_UPLOAD = 50 * 1024 * 1024


class App:
    def __init__(self, data_dir):
        self.data_dir = data_dir
        self.store = Store(os.path.join(data_dir, "obdriver.sqlite"))
        self.config = Config(os.path.join(data_dir, "config.json"))
        self.bus = Bus()
        self.engine = Engine(self.store, self.bus)
        self.docs_dir = os.path.join(data_dir, "docs")
        os.makedirs(self.docs_dir, exist_ok=True)
        self._seed_vehicles()
        self._seed_notes()

    def _seed_vehicles(self):
        have = {v["id"]: v for v in self.store.vehicles()}
        for path in sorted(glob.glob(os.path.join(PROFILES, "*.json"))):
            with open(path, encoding="utf-8") as f:
                p = json.load(f)
            p["profile"] = p["id"]
            if p["id"] not in have:
                self.store.save_vehicle(p)
                continue
            v, changed = have[p["id"]], False  # neue Profilinhalte ergänzen, Nutzerdaten behalten
            for k in ("procedures", "live_presets"):
                if k not in v and k in p:
                    v[k], changed = p[k], True
            for mod, groups in p.get("groups", {}).items():
                for g, d in groups.items():
                    if g not in v.setdefault("groups", {}).setdefault(mod, {}):
                        v["groups"][mod][g], changed = d, True
            if changed:
                self.store.save_vehicle(v)

    def _seed_notes(self):
        for path in sorted(glob.glob(os.path.join(NOTES, "*.md"))):
            name = os.path.basename(path)
            if self.store.has_builtin(name):
                continue
            with open(path, encoding="utf-8") as f:
                text = f.read()
            title = (text.splitlines() or [name])[0].lstrip("# ").strip()
            scope = re.search(r"<!--\s*scope:\s*([\w-]+)\s*-->", text)
            vid = "" if not scope or scope.group(1) == "all" else scope.group(1)
            self.store.add_doc(vid, title, name, "text/markdown", "OBDriver-Notiz", text, len(text), builtin=name)

    def profile(self, pid):
        path = os.path.join(PROFILES, f"{os.path.basename(pid)}.json")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        return None

    def context_md(self, ctx, query=""):
        cfg = self.config.get()
        vid = ctx.get("vehicle_id") or cfg.get("vehicle_id")
        v = self.store.vehicle(vid)
        scans = self.store.latest_scans(vid) if ctx.get("scans", True) else []
        snap = self.engine.snapshot() if ctx.get("live", True) else None
        sid = ctx.get("session_id")
        detail = ctx.get("detail") or cfg["ai"].get("detail", "normal")
        docs_part = ""
        if ctx.get("docs", True):
            alld = self.store.docs(vid, with_text=True, ai_only=True)
            q = " ".join([query, " ".join(f["code"] + " " + f.get("pcode", "") + " " + f.get("text", "")
                                          for s_ in scans for f in s_["faults"]),
                          " ".join(e["base"] for e in (snap or []))])
            budget = {"kompakt": 1500, "normal": 4000, "ausführlich": 9000}.get(detail, 4000)
            docs_part = report.docs_md(alld, docsmod.select(alld, q, budget, prefer=vid))
        return report.full_report(self.store, v, scans, session_id=int(sid) if sid else None, snapshot=snap,
                                  detail=detail, mask=cfg["ai"].get("mask_vin", True),
                                  compare=ctx.get("compare"), events=self.store.events(vid, 15) if v else None,
                                  docs=docs_part)


APP: App = None


class Handler(BaseHTTPRequestHandler):
    server_version = "OBDriver/" + VERSION

    def log_message(self, fmt, *args):  # ruhig bleiben
        pass

    # ------------------------------------------------------------ helpers
    def _send(self, code, body, ctype="application/json; charset=utf-8", headers=None):
        if isinstance(body, (dict, list)) or body is None:
            body = json.dumps(body, ensure_ascii=False, default=str)
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self):
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        return json.loads(self.rfile.read(n).decode("utf-8"))

    def _static(self, rel):
        path = os.path.normpath(os.path.join(WEB, rel))
        if not path.startswith(WEB) or not os.path.isfile(path):
            return self._send(404, {"error": "nicht gefunden"})
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype.endswith("javascript"):
            ctype += "; charset=utf-8"
        with open(path, "rb") as f:
            self._send(200, f.read(), ctype)

    def _check_origin(self):
        """Schutz gegen fremde Webseiten, die die lokale API aufrufen."""
        origin = self.headers.get("Origin")
        if not origin:
            return True
        host = self.headers.get("Host", "")
        return urllib.parse.urlparse(origin).netloc == host

    # ------------------------------------------------------------ routing
    def do_GET(self):
        self._route("GET")

    def do_POST(self):
        self._route("POST")

    def do_DELETE(self):
        self._route("DELETE")

    def _route(self, method):
        u = urllib.parse.urlparse(self.path)
        path, qs = u.path, {k: v[-1] for k, v in urllib.parse.parse_qs(u.query).items()}
        try:
            if method != "GET" and not self._check_origin():
                return self._send(403, {"error": "Fremder Ursprung"})
            if method == "GET" and not path.startswith("/api/"):
                if path in ("/", "/index.html"):
                    return self._static("index.html")
                return self._static(path.lstrip("/"))
            parts = path.strip("/").split("/")[1:]
            fn = getattr(self, f"api_{method.lower()}_{parts[0] if parts else ''}", None)
            if not fn:
                return self._send(404, {"error": f"Unbekannt: {method} {path}"})
            return fn(parts[1:], qs)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:  # noqa: BLE001
            APP.engine.log(f"API-Fehler {path}: {e}")
            if not isinstance(e, (RuntimeError, ValueError, TimeoutError)) and "ProtocolError" not in type(e).__name__ \
                    and "SerialError" not in type(e).__name__:
                traceback.print_exc()
            try:
                self._send(400, {"error": str(e)})
            except Exception:  # noqa: BLE001
                pass

    # ------------------------------------------------------------ status/config
    def api_get_status(self, p, qs):
        self._send(200, {"version": VERSION, "engine": APP.engine.status(), "config": APP.config.public(),
                         "data_dir": APP.data_dir, "pids": {f"{k:02X}": v[0] for k, v in PIDS.items()}})

    def api_get_ports(self, p, qs):
        self._send(200, list_ports())

    def api_get_config(self, p, qs):
        self._send(200, APP.config.public())

    def api_post_config(self, p, qs):
        APP.config.update(self._json())
        self._send(200, APP.config.public())

    def api_post_clientlog(self, p, qs):
        b = self._json()
        APP.engine.log(f"Browser-Fehler: {str(b.get('msg', ''))[:500]}")
        self._send(200, {"ok": True})

    def api_get_log(self, p, qs):
        lines = list(APP.engine.logs)
        if qs.get("dl"):
            return self._send(200, "\n".join(lines), "text/plain; charset=utf-8",
                              {"Content-Disposition": "attachment; filename=obdriver-log.txt"})
        self._send(200, lines[-int(qs.get("n", 500)):])

    # ------------------------------------------------------------ vehicles
    def api_get_vehicles(self, p, qs):
        self._send(200, APP.store.vehicles())

    def api_post_vehicles(self, p, qs):
        v = self._json()
        if p and p[0] == "reset":
            prof = APP.profile(v.get("profile") or v.get("id"))
            if not prof:
                raise ValueError("Kein Originalprofil vorhanden")
            keep = {k: v.get(k, "") for k in ("vin", "mileage", "notes", "engine_code")}
            prof.update({k: x for k, x in keep.items() if x})
            prof["profile"] = prof["id"]
            v = prof
        if not v.get("id"):
            base = "".join(c if c.isalnum() else "_" for c in (v.get("name") or "fahrzeug").lower())
            v["id"] = f"{base}_{int(time.time())}"
            v.setdefault("modules", [])
            v.setdefault("groups", {})
            v.setdefault("ranges", {})
            v.setdefault("weak_points", [])
            v.setdefault("live_presets", [])
            v.setdefault("default_mode", "obd2")
        APP.store.save_vehicle(v)
        self._send(200, v)

    def api_delete_vehicles(self, p, qs):
        APP.store.delete_vehicle(p[0])
        self._send(200, {"ok": True})

    # ------------------------------------------------------------ connection
    def api_post_connect(self, p, qs):
        cfg = self._json()
        APP.config.update({"connection": {k: cfg.get(k, "") for k in ("adapter", "port", "mode", "address", "baud")},
                           "vehicle_id": cfg.get("vehicle_id")})
        self._send(200, APP.engine.connect(cfg))

    def api_post_disconnect(self, p, qs):
        APP.engine.disconnect()
        self._send(200, {"ok": True})

    def api_post_faults(self, p, qs):
        if p and p[0] == "clear":
            body = self._json()
            if not body.get("confirm"):
                raise ValueError("Löschen nicht bestätigt")
            return self._send(200, APP.engine.clear_faults())
        self._send(200, APP.engine.read_faults())

    def api_post_autoscan(self, p, qs):
        if p and p[0] == "cancel":
            APP.engine.scan_cancel = True
            return self._send(200, {"ok": True})
        self._send(200, APP.engine.autoscan(self._json()))

    def api_post_live(self, p, qs):
        APP.engine.set_live(self._json().get("items", []))
        self._send(200, APP.engine.status())

    def api_get_live(self, p, qs):
        self._send(200, APP.engine.snapshot())

    def api_post_record(self, p, qs):
        if p and p[0] == "stop":
            return self._send(200, {"session_id": APP.engine.stop_recording()})
        self._send(200, {"session_id": APP.engine.start_recording(self._json().get("title", ""))})

    def api_post_marker(self, p, qs):
        self._send(200, APP.engine.add_marker(self._json().get("label", "")))

    # ------------------------------------------------------------ history
    def api_get_scans(self, p, qs):
        self._send(200, APP.store.scans(qs.get("vehicle")))

    def api_get_sessions(self, p, qs):
        if not p:
            return self._send(200, APP.store.sessions(qs.get("vehicle")))
        sid = int(p[0])
        if len(p) > 1 and p[1] == "series":
            ids = [int(x) for x in qs.get("ch", "").split(",") if x]
            t0, t1 = float(qs.get("t0") or 0) or None, float(qs.get("t1") or 0) or None
            pts = min(4000, int(qs.get("points") or 800))
            return self._send(200, {str(c): APP.store.series(c, t0, t1, pts) for c in ids})
        if len(p) > 1 and p[1] == "csv":
            return self._send(200, report.session_csv(APP.store, sid), "text/csv; charset=utf-8",
                              {"Content-Disposition": f"attachment; filename=aufnahme-{sid}.csv"})
        s = APP.store.session(sid)
        self._send(200 if s else 404, s or {"error": "nicht gefunden"})

    def api_post_sessions(self, p, qs):
        b = self._json()
        APP.store.update_session(int(p[0]), b.get("title"), b.get("notes"))
        self._send(200, {"ok": True})

    def api_delete_sessions(self, p, qs):
        APP.store.delete_session(int(p[0]))
        self._send(200, {"ok": True})

    def api_get_report(self, p, qs):
        cmp_ = [x for x in qs.get("compare", "").split(",") if x]
        md = APP.context_md({"vehicle_id": qs.get("vehicle"), "session_id": qs.get("session"),
                             "live": qs.get("live") == "1", "scans": qs.get("scans", "1") == "1",
                             "detail": qs.get("detail", "ausführlich"), "docs": qs.get("docs") == "1",
                             "compare": cmp_ if len(cmp_) == 2 else None})
        headers = {}
        if qs.get("dl"):
            name = time.strftime("diagnose-%Y%m%d-%H%M.md")
            headers["Content-Disposition"] = f"attachment; filename={name}"
        self._send(200, md, "text/markdown; charset=utf-8", headers)

    # ------------------------------------------------------------ Grundeinstellung / Erkennung
    def api_post_basic(self, p, qs):
        if p and p[0] == "stop":
            APP.engine.stop_basic("vom Nutzer beendet")
            return self._send(200, APP.engine.status())
        b = self._json()
        if not b.get("confirm"):
            raise ValueError("Grundeinstellung nicht bestätigt")
        APP.engine.start_basic(b.get("group"), b.get("max_s", 60), bool(b.get("experimental")))
        self._send(200, APP.engine.status())

    def api_post_identify(self, p, qs):
        b = self._json()
        res = APP.engine.identify_vehicle(b, probe=b.get("probe", True))
        res["matches"] = match_profiles(res, APP.store.vehicles())
        self._send(200, res)

    def api_get_history(self, p, qs):
        self._send(200, APP.store.events(qs.get("vehicle", ""), int(qs.get("n", 100))))

    def api_get_compare(self, p, qs):
        md = report.compare_md(APP.store, int(qs["a"]), int(qs["b"]))
        h = {"Content-Disposition": f"attachment; filename=vergleich-{qs['a']}-{qs['b']}.md"} if qs.get("dl") else {}
        self._send(200, md, "text/markdown; charset=utf-8", h)

    def api_get_scandiff(self, p, qs):
        a, b = APP.store.scans(ids=[int(qs["a"]), int(qs["b"])])[::-1]
        self._send(200, report.scan_diff_md(a, b), "text/markdown; charset=utf-8")

    # ------------------------------------------------------------ Unterlagen
    def api_get_docs(self, p, qs):
        if not p:
            return self._send(200, APP.store.docs(qs.get("vehicle")))
        d = APP.store.doc(int(p[0]))
        if not d:
            return self._send(404, {"error": "nicht gefunden"})
        if len(p) > 1 and p[1] == "file":
            path = os.path.join(APP.docs_dir, d["filename"])
            if d["builtin"] or not os.path.isfile(path):
                return self._send(200, d["text"] or "", "text/markdown; charset=utf-8")
            with open(path, "rb") as f:
                return self._send(200, f.read(), d["mime"] or "application/octet-stream",
                                  {"Content-Disposition": "inline"})
        self._send(200, d)

    def api_post_docs(self, p, qs):
        if p and p[0] == "url":
            b = self._json()
            url, title = b.get("url", "").strip(), b.get("title", "").strip()
            text, note = "", ""
            if b.get("fetch", True):
                try:
                    text, t2 = docsmod.fetch_url(url)
                    title = title or t2
                except Exception as e:  # noqa: BLE001
                    note = f"Seite nicht geladen: {e}"
            did = APP.store.add_doc(b.get("vehicle_id", ""), title or url, "", "text/uri-list", url, text, len(text))
            return self._send(200, {"id": did, "note": note, "text_len": len(text)})
        if p and p[0] == "note":
            b = self._json()
            text = b.get("text", "")
            did = APP.store.add_doc(b.get("vehicle_id", ""), b.get("title") or "Notiz", "", "text/markdown",
                                    "eigene Notiz", text, len(text))
            return self._send(200, {"id": did})
        if p:  # Eigenschaften ändern
            b = self._json()
            APP.store.update_doc(int(p[0]), title=b.get("title"), use_ai=b.get("use_ai"),
                                 vehicle_id=b.get("vehicle_id"), text=b.get("text"))
            return self._send(200, {"ok": True})
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_UPLOAD:
            raise ValueError("Datei zu groß (max. 50 MB)")
        name = urllib.parse.unquote(self.headers.get("X-Filename", "datei"))
        safe = re.sub(r"[^\w.\-äöüÄÖÜß ]", "_", os.path.basename(name))[:120] or "datei"
        stored = f"{int(time.time() * 1000)}_{safe}"
        path = os.path.join(APP.docs_dir, stored)
        left = n
        with open(path, "wb") as f:
            while left > 0:
                chunk = self.rfile.read(min(65536, left))
                if not chunk:
                    break
                f.write(chunk)
                left -= len(chunk)
        mime = self.headers.get("Content-Type") or mimetypes.guess_type(safe)[0] or ""
        text, note = docsmod.extract(path, mime)
        title = urllib.parse.unquote(self.headers.get("X-Title", "")) or os.path.splitext(name)[0]
        did = APP.store.add_doc(urllib.parse.unquote(self.headers.get("X-Vehicle", "")), title, stored, mime,
                                name, text, n)
        self._send(200, {"id": did, "note": note, "text_len": len(text)})

    def api_delete_docs(self, p, qs):
        d = APP.store.doc(int(p[0]))
        if d and d["filename"] and not d["builtin"]:
            try:
                os.remove(os.path.join(APP.docs_dir, d["filename"]))
            except OSError:
                pass
        APP.store.delete_doc(int(p[0]))
        self._send(200, {"ok": True})

    # ------------------------------------------------------------ ai
    def api_post_chat(self, p, qs):
        b = self._json()
        last_q = next((m.get("content", "") for m in reversed(b.get("messages", [])) if m.get("role") == "user"), "")
        ctx_md = APP.context_md(b.get("context") or {}, last_q)
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        self.close_connection = True
        try:
            for chunk in ai.stream_chat(APP.config.get(), ctx_md, b.get("messages", [])):
                self.wfile.write(chunk.encode("utf-8"))
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass

    def api_get_ai(self, p, qs):
        if p and p[0] == "models":
            return self._send(200, ai.list_models(APP.config.get()))
        if p and p[0] == "context":
            cmp_ = [x for x in qs.get("compare", "").split(",") if x]
            return self._send(200, APP.context_md(
                {"session_id": qs.get("session"), "live": qs.get("live") == "1", "vehicle_id": qs.get("vehicle"),
                 "scans": qs.get("scans", "1") == "1", "docs": qs.get("docs", "1") == "1",
                 "compare": cmp_ if len(cmp_) == 2 else None}, qs.get("q", "")), "text/markdown; charset=utf-8")
        self._send(404, {"error": "unbekannt"})

    def api_post_ai(self, p, qs):
        if p and p[0] == "test":
            return self._send(200, {"answer": ai.test(APP.config.get())})
        self._send(404, {"error": "unbekannt"})

    # ------------------------------------------------------------ events
    def api_get_events(self, p, qs):
        q = APP.bus.subscribe()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.close_connection = True
        try:
            self._sse("status", APP.engine.status())
            while True:
                try:
                    ev, data = q.get(timeout=15)
                    self._sse(ev, data)
                except queue.Empty:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            APP.bus.unsubscribe(q)

    def _sse(self, ev, data):
        self.wfile.write(f"event: {ev}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n".encode())
        self.wfile.flush()


def _data_dir(arg):
    if arg:
        return os.path.abspath(arg)
    d = os.path.join(os.path.dirname(HERE), "data")
    try:
        os.makedirs(d, exist_ok=True)
        if os.access(d, os.W_OK):
            return d
    except OSError:
        pass
    return os.path.join(os.path.expanduser("~"), ".local", "share", "obdriver")


def main(argv=None):
    global APP
    ap = argparse.ArgumentParser(prog="obdriver", description="OBDriver – Fahrzeugdiagnose mit Dashboard")
    ap.add_argument("--host", default="127.0.0.1", help="0.0.0.0 = auch von Tablet/Handy im WLAN erreichbar")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--data", default="", help="Datenordner (Standard: ./data neben dem Programm)")
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args(argv)

    if sys.version_info < (3, 8):
        print("Python 3.8 oder neuer nötig.")
        return 1
    APP = App(_data_dir(args.data))
    port = args.port
    for _ in range(20):
        try:
            srv = ThreadingHTTPServer((args.host, port), Handler)
            break
        except OSError:
            port += 1
    else:
        print("Kein freier Port gefunden.")
        return 1
    srv.daemon_threads = True
    url = f"http://{'127.0.0.1' if args.host in ('0.0.0.0', '') else args.host}:{port}/"
    print(f"OBDriver {VERSION} läuft: {url}")
    print(f"Daten: {APP.data_dir}")
    if args.host == "0.0.0.0":
        print(f"Im Netz erreichbar unter http://{socket.gethostname()}:{port}/")
    print("Beenden mit Strg+C")
    if not args.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()

    def stop(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nBeende …")
    finally:
        APP.engine.shutdown()
        srv.server_close()
    return 0
