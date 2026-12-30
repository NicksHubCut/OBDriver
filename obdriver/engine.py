"""Arbeits-Thread: Alle Zugriffe auf das Kabel laufen seriell über eine Job-Queue.

Live-Abfrage, Aufnahme, Marker, Auto-Scan, automatisches Wiederverbinden.
"""
import queue
import shutil
import subprocess
import threading
import time
import traceback
from collections import deque

from .hw.connection import Connection
from .hw.sim import SimConnection
from .identify import identify
from .knowledge import DEFAULT_RANGES, judge, range_for


class Bus:
    def __init__(self):
        self.subs = []
        self.lock = threading.Lock()

    def subscribe(self):
        q = queue.Queue(maxsize=2000)
        with self.lock:
            self.subs.append(q)
        return q

    def unsubscribe(self, q):
        with self.lock:
            if q in self.subs:
                self.subs.remove(q)

    def publish(self, event, data):
        with self.lock:
            for q in self.subs:
                try:
                    q.put_nowait((event, data))
                except queue.Full:
                    pass


class Engine:
    def __init__(self, store, bus):
        self.store = store
        self.bus = bus
        self.jobs = queue.Queue()
        self.conn = None
        self.cfg = None
        self.vehicle = None
        self.state = "getrennt"
        self.error = ""
        self.live_items = []
        self.live_idx = 0
        self.latest = {}
        self.rec = None
        self.reconnect_at = None
        self.logs = deque(maxlen=3000)
        self._trace_cur = None
        self.rate = 0.0
        self._reads = 0
        self._rate_t = time.monotonic()
        self.inhibit = None
        self.scan_cancel = False
        self.busy = ""
        self.basic = None
        threading.Thread(target=self._run, daemon=True, name="engine").start()

    # ------------------------------------------------------------ logging
    def log(self, msg):
        line = time.strftime("%H:%M:%S ") + msg
        self.logs.append(line)
        self.bus.publish("log", line)

    def trace(self, direction, data):
        now = time.monotonic()
        cur = self._trace_cur
        if cur and cur[0] == direction and now - cur[1] < 0.03 and len(cur[2]) < 64:
            cur[2].extend(data)
            cur[1] = now
            self.logs[-1] = cur[3] + f"{direction} " + cur[2].hex(" ").upper()
            return
        prefix = time.strftime("%H:%M:%S") + f".{int((time.time() % 1) * 1000):03d} "
        self._trace_cur = [direction, now, bytearray(data), prefix]
        self.logs.append(prefix + f"{direction} " + bytes(data).hex(" ").upper())

    # ------------------------------------------------------------ jobs
    def call(self, fn, timeout=300):
        ev, box = threading.Event(), {}

        def job():
            try:
                box["r"] = fn()
            except Exception as e:  # noqa: BLE001
                box["e"] = e
            finally:
                ev.set()

        self.jobs.put(job)
        if not ev.wait(timeout):
            raise TimeoutError("Zeitüberschreitung")
        if "e" in box:
            raise box["e"]
        return box.get("r")

    def _run(self):
        while True:
            live = bool(self.conn and (self.live_items or self.basic))
            try:
                job = self.jobs.get_nowait() if live else self.jobs.get(timeout=0.2)
            except queue.Empty:
                job = None
            if job:
                job()
                continue
            try:
                if self.conn:
                    if self.basic:
                        self._poll_basic()
                    elif self.live_items:
                        self._poll_one()
                    else:
                        self.conn.keepalive()
                elif self.reconnect_at and time.monotonic() >= self.reconnect_at:
                    self._reconnect()
            except Exception as e:  # noqa: BLE001
                self._comm_error(e)
            self._flush_rec()
            self._update_rate()

    # ------------------------------------------------------------ status
    def status(self):
        return {"state": self.state, "error": self.error, "busy": self.busy,
                "connection": self.conn.info if self.conn else None,
                "cfg": self.cfg, "vehicle_id": self.vehicle["id"] if self.vehicle else None,
                "live_items": self.live_items, "rate": round(self.rate, 1),
                "basic": {k: self.basic[k] for k in ("group", "started", "max_s", "last_text", "error")}
                if self.basic else None,
                "recording": {"session_id": self.rec["sid"], "started": self.rec["started"],
                              "samples": self.rec["count"]} if self.rec else None}

    def _publish_status(self):
        self.bus.publish("status", self.status())

    def _update_rate(self):
        now = time.monotonic()
        if now - self._rate_t >= 1.0:
            self.rate = self._reads / (now - self._rate_t)
            self._reads = 0
            self._rate_t = now
            self._publish_status()

    # ------------------------------------------------------------ connect
    def _open(self, cfg):
        if cfg.get("adapter") == "sim":
            profile = (self.vehicle or {}).get("profile") or (self.vehicle or {}).get("id", "")
            return SimConnection(cfg, profile, log=self.log)
        return Connection(cfg, log=self.log, trace=self.trace)

    def module_name(self, address):
        for m in (self.vehicle or {}).get("modules", []):
            if m["address"].upper() == str(address).upper():
                return m["name"]
        return "OBD-II Motor" if address == "33" else f"Steuergerät {address}"

    def connect(self, cfg):
        def job():
            self._close()
            self.vehicle = self.store.vehicle(cfg.get("vehicle_id")) or self.vehicle
            self.state, self.error, self.busy = "verbinde", "", "Verbinde …"
            self._publish_status()
            self.log(f"Verbinde: {cfg.get('adapter')} {cfg.get('port', '')} Modus {cfg.get('mode')} "
                     f"Adresse {cfg.get('address', '')}")
            try:
                self.conn = self._open(cfg)
            except Exception as e:
                self.state, self.error, self.busy = "fehler", str(e), ""
                self.log(f"Fehler: {e}")
                self._publish_status()
                raise
            self.cfg = dict(cfg)
            self.state, self.busy = "verbunden", ""
            self.reconnect_at = None
            self.log(f"Verbunden: {self.conn.info['protocol']} – {self.conn.ident}")
            self._publish_status()
            return self.conn.info
        return self.call(job)

    def disconnect(self):
        def job():
            self.live_items = []
            self.reconnect_at = None
            self._close()
            self.state = "getrennt"
            self._publish_status()
        self.call(job)

    def _close(self):
        if self.conn:
            try:
                self.conn.close()
            except Exception:  # noqa: BLE001
                pass
            self.conn = None

    def _comm_error(self, e):
        if self.basic:
            self._basic_finish(f"abgebrochen: {e}")
        self.log(f"Kommunikationsfehler: {e}")
        if not isinstance(e, (OSError,)) and "Zeitüberschreitung" not in str(e):
            self.log(traceback.format_exc().strip().splitlines()[-1])
        self._close()
        self.error = str(e)
        if self.live_items or self.rec:
            self.state = "wiederverbinden"
            self.reconnect_at = time.monotonic() + 3
        else:
            self.state = "fehler"
        self._publish_status()

    def _reconnect(self):
        self.reconnect_at = None
        try:
            self.log("Versuche Wiederverbindung …")
            self.conn = self._open(self.cfg)
            self.state, self.error = "verbunden", ""
            self.log("Wieder verbunden")
        except Exception as e:  # noqa: BLE001
            self.log(f"Wiederverbindung fehlgeschlagen: {e}")
            self.reconnect_at = time.monotonic() + 5
        self._publish_status()

    def _need_conn(self):
        if not self.conn:
            raise RuntimeError("Nicht verbunden")

    # ------------------------------------------------------------ faults
    def read_faults(self, note=""):
        def job():
            self._need_conn()
            self.busy = "Lese Fehlerspeicher …"
            self._publish_status()
            try:
                faults = self.conn.read_faults()
                status = self.conn.read_status()
            finally:
                self.busy = ""
            info = self.conn.info
            sid = self.store.add_scan(self.vehicle["id"] if self.vehicle else "", info["address"],
                                      self.module_name(info["address"]), info["protocol"], info["ident"],
                                      faults, status, note)
            self.log(f"Fehlerspeicher {info['address']}: {len(faults)} Einträge")
            self._publish_status()
            return {"scan_id": sid, "faults": faults, "status": status, "module": info["address"],
                    "module_name": self.module_name(info["address"]), "ident": info["ident"]}
        return self.call(job)

    def clear_faults(self):
        before = self.read_faults(note="vor dem Löschen")

        def job():
            self._need_conn()
            self.conn.clear_faults()
            self.log("Fehlerspeicher gelöscht")
        self.call(job)
        time.sleep(0.5)
        after = self.read_faults(note="nach dem Löschen")
        return {"before": before, "after": after}

    def autoscan(self, cfg_base):
        """Alle Steuergeräte des Profils nacheinander abfragen (Live wird dabei beendet)."""
        def job():
            self.live_items = []
            self._close()
            self.vehicle = self.store.vehicle(cfg_base.get("vehicle_id")) or self.vehicle
            modules = (self.vehicle or {}).get("modules", [])
            self.scan_cancel = False
            results = []
            for i, m in enumerate(modules):
                if self.scan_cancel:
                    break
                self.busy = f"Auto-Scan {i + 1}/{len(modules)}: {m['address']} {m['name']}"
                self.bus.publish("scan", {"i": i, "n": len(modules), "module": m, "state": "läuft"})
                self._publish_status()
                cfg = dict(cfg_base, mode="vag", address=m["address"])
                res = {"module": m["address"], "name": m["name"]}
                try:
                    self.conn = self._open(cfg)
                    faults = self.conn.read_faults()
                    res.update(ok=True, ident=self.conn.ident, protocol=self.conn.info["protocol"], faults=faults)
                    res["scan_id"] = self.store.add_scan(self.vehicle["id"], m["address"], m["name"],
                                                         res["protocol"], res["ident"], faults, None, "Auto-Scan")
                except Exception as e:  # noqa: BLE001
                    res.update(ok=False, error=str(e))
                finally:
                    self._close()
                results.append(res)
                self.bus.publish("scan", {"i": i, "n": len(modules), "module": m, "state": "fertig", "result": res})
                time.sleep(0.5)
            self.busy = ""
            self.state = "getrennt"
            self._publish_status()
            return results
        return self.call(job, timeout=1800)

    # ------------------------------------------------------------ live
    def set_live(self, items):
        def job():
            self._need_conn()
            self.live_items = [int(x) for x in items][:8]
            self.live_idx = 0
            self.latest = {}
            self.log(f"Live: {', '.join(self._item_label(i) for i in self.live_items) or 'aus'}")
            self._publish_status()
        self.call(job)

    def _item_label(self, item):
        return f"PID {item:02X}" if self.cfg and self.cfg.get("mode") == "obd2" else f"Block {item:03d}"

    def _labels(self, module, item):
        g = (self.vehicle or {}).get("groups", {}).get(module, {}).get(str(item), {})
        return g.get("labels", [])

    def _ranges(self):
        r = dict(DEFAULT_RANGES)
        r.update((self.vehicle or {}).get("ranges", {}))
        return r

    def _poll_one(self):
        item = self.live_items[self.live_idx % len(self.live_items)]
        self.live_idx += 1
        vals = self.conn.read_item(item)
        self._reads += 1
        out = self._decorate(vals, item)
        self.bus.publish("samples", {"t": time.time(), "item": item, "values": out})

    def _decorate(self, vals, item, basic=False):
        t = time.time()
        obd = self.cfg.get("mode") == "obd2"
        module = "OBD" if obd else self.conn.info["address"]
        labels = [] if obd else self._labels(module, item)
        rpm = next((v["value"] for k, v in self.latest.items() if v["name"].startswith("Drehzahl")
                    and v["value"] is not None), None)
        idle = rpm is not None and rpm < 1000
        ranges = self._ranges()
        out = []
        for i, v in enumerate(vals):
            label = labels[i] if i < len(labels) else ""
            if label == "-":
                continue
            name = v.get("name") or label or f"Feld {i + 1}"
            key = f"{module}:{'GE' if basic else ''}{item}:{i}"
            disp = name if obd else f"{name} [{'GE ' if basic else ''}{item:03d}]"
            rng = range_for(name, ranges, idle)
            prev = self.latest.get(key)
            entry = {"key": key, "name": disp, "base": name, "unit": v.get("unit", ""), "value": v.get("value"),
                     "text": v.get("text", ""), "t": t, "range": rng, "status": judge(v.get("value"), rng),
                     "item": item, "raw": v.get("raw")}
            if entry["value"] is not None:
                entry["min"] = min(entry["value"], prev.get("min", entry["value"])) if prev else entry["value"]
                entry["max"] = max(entry["value"], prev.get("max", entry["value"])) if prev else entry["value"]
            self.latest[key] = entry
            out.append(entry)
            if self.rec and entry["value"] is not None:
                cid = self.rec["chan"].get(key)
                if cid is None:
                    cid = self.store.channel_id(self.rec["sid"], key, disp, entry["unit"])
                    self.rec["chan"][key] = cid
                self.rec["buf"].append((cid, t, entry["value"]))
        return out

    # ------------------------------------------------------------ Grundeinstellung
    def start_basic(self, group, max_s=60, allow_experimental=False):
        def job():
            self._need_conn()
            info = self.conn.info
            if not info.get("basic"):
                raise RuntimeError("Grundeinstellung ist mit dieser Verbindung nicht möglich (nur VAG KW1281/KWP2000).")
            if info["basic"] == "experimentell" and not allow_experimental:
                raise RuntimeError("Dieses Steuergerät spricht KWP2000 – Grundeinstellung ist dort experimentell und "
                                   "muss ausdrücklich freigegeben werden.")
            g = int(group)
            if not 0 < g < 256:
                raise ValueError("Gruppe 1–255")
            self.basic = {"group": g, "started": time.time(), "t0": time.monotonic(),
                          "max_s": max(10, min(int(max_s or 60), 300)), "last_text": "", "error": "", "history": [],
                          "saved_items": self.live_items}
            self.live_items = []
            self.latest = {}
            self.log(f"Grundeinstellung Gruppe {g:03d} gestartet (max. {self.basic['max_s']} s)")
            self._publish_status()
        self.call(job)

    def stop_basic(self, reason="beendet"):
        def job():
            if self.basic:
                self._basic_finish(reason)
        self.call(job)

    def _poll_basic(self):
        b = self.basic
        if time.monotonic() - b["t0"] > b["max_s"]:
            self._basic_finish("Zeitlimit erreicht")
            return
        try:
            vals = self.conn.basic_setting(b["group"])
        except Exception as e:  # noqa: BLE001
            if "nicht unterstützt" in str(e):
                b["error"] = str(e)
                self._basic_finish("abgelehnt")
                return
            raise
        self._reads += 1
        texts = [v.get("text", "") for v in vals if v.get("value") is None and v.get("text")]
        if texts:
            b["last_text"] = " · ".join(texts)
        entries = self._decorate(vals, b["group"], basic=True)
        snap = {"t": time.time(), "values": [{"name": e["base"], "text": e["text"], "value": e["value"],
                                               "unit": e["unit"]} for e in entries]}
        if not b["history"] or b["history"][-1]["values"] != snap["values"]:
            b["history"].append(snap)
            b["history"] = b["history"][-40:]
        self.bus.publish("samples", {"t": time.time(), "item": b["group"], "values": entries, "basic": True})

    def _basic_finish(self, reason):
        b, self.basic = self.basic, None
        try:
            if self.conn:
                self.conn.basic_setting_exit(b["group"])
        except Exception as e:  # noqa: BLE001
            self.log(f"Beenden der Grundeinstellung: {e}")
        dur = time.time() - b["started"]
        result = b["last_text"] or b["error"] or ""
        ok = "i.o" in result.lower() or "ok" == result.lower().strip()
        self.log(f"Grundeinstellung {b['group']:03d} {reason} nach {dur:.0f} s – {result}")
        if self.vehicle:
            self.store.add_event(self.vehicle["id"], "grundeinstellung",
                                 f"Grundeinstellung Gruppe {b['group']:03d}: {reason}",
                                 {"group": b["group"], "module": self.conn.info["address"] if self.conn else "",
                                  "duration_s": round(dur), "result": result, "ok": ok, "reason": reason,
                                  "verlauf": b["history"][-12:]})
        self.live_items = b.get("saved_items") or []
        self.bus.publish("basic_done", {"group": b["group"], "reason": reason, "result": result, "ok": ok,
                                        "duration_s": round(dur)})
        self._publish_status()

    # ------------------------------------------------------------ Fahrzeugerkennung
    def identify_vehicle(self, cfg_base, probe=True):
        """Liest FIN (OBD-II, KWP2000) und Teilenummern (Motor 01, Kombi 17) und wertet sie aus."""
        def job():
            sources = []
            self.vehicle = self.store.vehicle(cfg_base.get("vehicle_id")) or self.vehicle
            if self.conn:
                i = self.conn.info
                sources.append({"source": f"aktuelle Verbindung {i['address']}", "ident": i["ident"], "vin": i.get("vin")})
            if probe:
                self.live_items = []
                self._close()
                steps = [("obd2", "33", "OBD-II"), ("vag", "01", "Motor"), ("vag", "17", "Kombiinstrument")]
                if cfg_base.get("adapter") == "elm327":
                    steps = steps[:1]
                for i, (mode, addr, label) in enumerate(steps):
                    self.busy = f"Erkenne Fahrzeug {i + 1}/{len(steps)}: {label} …"
                    self._publish_status()
                    try:
                        self.conn = self._open(dict(cfg_base, mode=mode, address=addr))
                        inf = self.conn.info
                        sources.append({"source": label, "ident": inf["ident"], "vin": inf.get("vin")})
                    except Exception as e:  # noqa: BLE001
                        sources.append({"source": label, "error": str(e)})
                    finally:
                        self._close()
                    time.sleep(0.4)
                self.busy = ""
                self.state = "getrennt"
                self._publish_status()
            res = identify([s for s in sources if not s.get("error")])
            res["sources"] = sources
            return res
        return self.call(job, timeout=180)

    # ------------------------------------------------------------ recording
    def start_recording(self, title=""):
        def job():
            if self.rec:
                return self.rec["sid"]
            info = {"connection": self.conn.info if self.conn else None, "items": self.live_items,
                    "vehicle": (self.vehicle or {}).get("name")}
            title2 = title or time.strftime("Aufnahme %d.%m.%Y %H:%M")
            sid = self.store.start_session(self.vehicle["id"] if self.vehicle else "", title2, info)
            self.rec = {"sid": sid, "chan": {}, "buf": [], "flush": time.monotonic(), "started": time.time(),
                        "count": 0}
            self._inhibit(True)
            self.log(f"Aufnahme gestartet (#{sid})")
            self._publish_status()
            return sid
        return self.call(job)

    def stop_recording(self):
        def job():
            if not self.rec:
                return None
            self._flush_rec(force=True)
            sid = self.rec["sid"]
            self.store.end_session(sid)
            self.rec = None
            self._inhibit(False)
            self.log(f"Aufnahme beendet (#{sid})")
            self._publish_status()
            return sid
        return self.call(job)

    def _flush_rec(self, force=False):
        if not self.rec or not self.rec["buf"]:
            return
        if force or time.monotonic() - self.rec["flush"] > 1.0:
            buf, self.rec["buf"] = self.rec["buf"], []
            self.store.add_samples(buf)
            self.rec["count"] += len(buf)
            self.rec["flush"] = time.monotonic()

    def add_marker(self, label):
        t = time.time()
        label = label or "Marker"
        sid = self.rec["sid"] if self.rec else None
        if sid:
            self.store.add_marker(sid, t, label)
        self.log(f"Marker: {label}")
        self.bus.publish("marker", {"t": t, "label": label, "session_id": sid})
        return {"t": t, "label": label, "session_id": sid}

    def _inhibit(self, on):
        if on and not self.inhibit and shutil.which("systemd-inhibit"):
            try:
                self.inhibit = subprocess.Popen(
                    ["systemd-inhibit", "--what=sleep:idle:handle-lid-switch", "--who=OBDriver",
                     "--why=Aufnahme läuft", "sleep", "infinity"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError:
                self.inhibit = None
        elif not on and self.inhibit:
            self.inhibit.terminate()
            self.inhibit = None

    def snapshot(self):
        return sorted(self.latest.values(), key=lambda e: e["key"])

    def shutdown(self):
        try:
            if self.rec:
                self.stop_recording()
            self.disconnect()
        except Exception:  # noqa: BLE001
            pass
