"""SQLite-Speicher: Fahrzeuge, Fehlerspeicher-Scans, Aufnahmen (Langzeit), Marker."""
import json
import os
import sqlite3
import threading
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS vehicles(id TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS scans(id INTEGER PRIMARY KEY, vehicle_id TEXT, t REAL, module TEXT, module_name TEXT,
    protocol TEXT, ident TEXT, faults TEXT, status TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS sessions(id INTEGER PRIMARY KEY, vehicle_id TEXT, started REAL, ended REAL,
    title TEXT, info TEXT, notes TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS channels(id INTEGER PRIMARY KEY, session_id INTEGER, key TEXT, name TEXT, unit TEXT,
    UNIQUE(session_id, key));
CREATE TABLE IF NOT EXISTS samples(channel_id INTEGER, t REAL, v REAL);
CREATE INDEX IF NOT EXISTS samples_ct ON samples(channel_id, t);
CREATE TABLE IF NOT EXISTS markers(id INTEGER PRIMARY KEY, session_id INTEGER, t REAL, label TEXT);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, vehicle_id TEXT, t REAL, kind TEXT, title TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS docs(id INTEGER PRIMARY KEY, vehicle_id TEXT, title TEXT, filename TEXT, mime TEXT,
    added REAL, source TEXT, text TEXT, size INTEGER, use_ai INTEGER DEFAULT 1, builtin TEXT DEFAULT '');
"""


class Store:
    def __init__(self, path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        with self.lock:
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.execute("PRAGMA synchronous=NORMAL")
            self.db.executescript(SCHEMA)
            self.db.commit()

    def q(self, sql, args=(), one=False):
        with self.lock:
            cur = self.db.execute(sql, args)
            rows = [dict(r) for r in cur.fetchall()]
        return (rows[0] if rows else None) if one else rows

    def x(self, sql, args=()):
        with self.lock:
            cur = self.db.execute(sql, args)
            self.db.commit()
            return cur.lastrowid

    # ----------------------------------------------------------- vehicles
    def vehicles(self):
        return [json.loads(r["data"]) for r in self.q("SELECT data FROM vehicles ORDER BY id")]

    def vehicle(self, vid):
        r = self.q("SELECT data FROM vehicles WHERE id=?", (vid,), one=True)
        return json.loads(r["data"]) if r else None

    def save_vehicle(self, v):
        self.x("INSERT OR REPLACE INTO vehicles(id, data) VALUES(?, ?)", (v["id"], json.dumps(v, ensure_ascii=False)))

    def delete_vehicle(self, vid):
        self.x("DELETE FROM vehicles WHERE id=?", (vid,))

    # ----------------------------------------------------------- scans
    def add_scan(self, vehicle_id, module, module_name, protocol, ident, faults, status=None, note=""):
        return self.x("INSERT INTO scans(vehicle_id, t, module, module_name, protocol, ident, faults, status, note) "
                      "VALUES(?,?,?,?,?,?,?,?,?)",
                      (vehicle_id, time.time(), module, module_name, protocol, ident,
                       json.dumps(faults, ensure_ascii=False), json.dumps(status, ensure_ascii=False), note))

    def scans(self, vehicle_id=None, limit=200, ids=None):
        if ids:
            marks = ",".join("?" * len(ids))
            rows = self.q(f"SELECT * FROM scans WHERE id IN ({marks}) ORDER BY t DESC", tuple(ids))
        elif vehicle_id:
            rows = self.q("SELECT * FROM scans WHERE vehicle_id=? ORDER BY t DESC LIMIT ?", (vehicle_id, limit))
        else:
            rows = self.q("SELECT * FROM scans ORDER BY t DESC LIMIT ?", (limit,))
        for r in rows:
            r["faults"] = json.loads(r["faults"] or "[]")
            r["status"] = json.loads(r["status"] or "null")
        return rows

    def latest_scans(self, vehicle_id):
        """Letzter Scan je Steuergerät."""
        out = {}
        for s in self.scans(vehicle_id, limit=500):
            out.setdefault(s["module"], s)
        return list(out.values())

    # ----------------------------------------------------------- events (Werkstatt-Historie)
    def add_event(self, vehicle_id, kind, title, data=None):
        return self.x("INSERT INTO events(vehicle_id, t, kind, title, data) VALUES(?,?,?,?,?)",
                      (vehicle_id, time.time(), kind, title, json.dumps(data or {}, ensure_ascii=False)))

    def events(self, vehicle_id, limit=100):
        rows = self.q("SELECT * FROM events WHERE vehicle_id=? ORDER BY t DESC LIMIT ?", (vehicle_id, limit))
        for r in rows:
            r["data"] = json.loads(r["data"] or "{}")
        return rows

    # ----------------------------------------------------------- docs (eigene Unterlagen)
    def add_doc(self, vehicle_id, title, filename, mime, source, text, size, builtin=""):
        return self.x("INSERT INTO docs(vehicle_id, title, filename, mime, added, source, text, size, builtin) "
                      "VALUES(?,?,?,?,?,?,?,?,?)",
                      (vehicle_id, title, filename, mime, time.time(), source, text, size, builtin))

    def docs(self, vehicle_id=None, with_text=False, ai_only=False):
        cols = "*" if with_text else "id, vehicle_id, title, filename, mime, added, source, size, use_ai, builtin, " \
                                     "LENGTH(text) AS text_len"
        sql = f"SELECT {cols} FROM docs WHERE 1=1"
        args = []
        if vehicle_id is not None:
            sql += " AND (vehicle_id=? OR vehicle_id='')"
            args.append(vehicle_id)
        if ai_only:
            sql += " AND use_ai=1"
        return self.q(sql + " ORDER BY vehicle_id DESC, title", tuple(args))

    def doc(self, did):
        return self.q("SELECT * FROM docs WHERE id=?", (did,), one=True)

    def update_doc(self, did, **kw):
        for k in ("title", "use_ai", "vehicle_id", "text"):
            if k in kw and kw[k] is not None:
                self.x(f"UPDATE docs SET {k}=? WHERE id=?", (kw[k], did))

    def delete_doc(self, did):
        self.x("DELETE FROM docs WHERE id=?", (did,))

    def has_builtin(self, name):
        return bool(self.q("SELECT 1 FROM docs WHERE builtin=?", (name,), one=True))

    # ----------------------------------------------------------- sessions
    def start_session(self, vehicle_id, title, info):
        return self.x("INSERT INTO sessions(vehicle_id, started, title, info) VALUES(?,?,?,?)",
                      (vehicle_id, time.time(), title, json.dumps(info, ensure_ascii=False)))

    def end_session(self, sid):
        self.x("UPDATE sessions SET ended=? WHERE id=?", (time.time(), sid))

    def update_session(self, sid, title=None, notes=None):
        if title is not None:
            self.x("UPDATE sessions SET title=? WHERE id=?", (title, sid))
        if notes is not None:
            self.x("UPDATE sessions SET notes=? WHERE id=?", (notes, sid))

    def delete_session(self, sid):
        with self.lock:
            self.db.execute("DELETE FROM samples WHERE channel_id IN (SELECT id FROM channels WHERE session_id=?)", (sid,))
            self.db.execute("DELETE FROM channels WHERE session_id=?", (sid,))
            self.db.execute("DELETE FROM markers WHERE session_id=?", (sid,))
            self.db.execute("DELETE FROM sessions WHERE id=?", (sid,))
            self.db.commit()

    def channel_id(self, sid, key, name, unit):
        r = self.q("SELECT id FROM channels WHERE session_id=? AND key=?", (sid, key), one=True)
        if r:
            return r["id"]
        return self.x("INSERT INTO channels(session_id, key, name, unit) VALUES(?,?,?,?)", (sid, key, name, unit))

    def add_samples(self, rows):
        if not rows:
            return
        with self.lock:
            self.db.executemany("INSERT INTO samples(channel_id, t, v) VALUES(?,?,?)", rows)
            self.db.commit()

    def add_marker(self, sid, t, label):
        return self.x("INSERT INTO markers(session_id, t, label) VALUES(?,?,?)", (sid, t, label))

    def sessions(self, vehicle_id=None):
        sql = ("SELECT s.*, (SELECT COUNT(*) FROM channels c WHERE c.session_id=s.id) AS n_channels, "
               "(SELECT COUNT(*) FROM markers m WHERE m.session_id=s.id) AS n_markers FROM sessions s ")
        rows = self.q(sql + ("WHERE vehicle_id=? " if vehicle_id else "") + "ORDER BY started DESC",
                      (vehicle_id,) if vehicle_id else ())
        for r in rows:
            r["info"] = json.loads(r["info"] or "{}")
        return rows

    def session(self, sid):
        s = self.q("SELECT * FROM sessions WHERE id=?", (sid,), one=True)
        if not s:
            return None
        s["info"] = json.loads(s["info"] or "{}")
        s["channels"] = self.q(
            "SELECT c.id, c.key, c.name, c.unit, COUNT(x.v) AS n, MIN(x.v) AS min, MAX(x.v) AS max, AVG(x.v) AS avg, "
            "MIN(x.t) AS t0, MAX(x.t) AS t1 FROM channels c LEFT JOIN samples x ON x.channel_id=c.id "
            "WHERE c.session_id=? GROUP BY c.id ORDER BY c.id", (sid,))
        s["markers"] = self.q("SELECT id, t, label FROM markers WHERE session_id=? ORDER BY t", (sid,))
        return s

    def series(self, channel_id, t0=None, t1=None, points=800):
        """Downsampling per Min/Max/Mittel je Zeit-Bucket – auch bei Stunden-Aufnahmen schnell."""
        rng = self.q("SELECT MIN(t) a, MAX(t) b, COUNT(*) n FROM samples WHERE channel_id=? AND t>=? AND t<=?",
                     (channel_id, t0 or 0, t1 or 1e12), one=True)
        if not rng or not rng["n"]:
            return []
        a, b, n = rng["a"], rng["b"], rng["n"]
        if n <= points * 2:
            rows = self.q("SELECT t, v FROM samples WHERE channel_id=? AND t>=? AND t<=? ORDER BY t",
                          (channel_id, a, b))
            return [[r["t"], r["v"], r["v"], r["v"]] for r in rows]
        bucket = max((b - a) / points, 1e-3)
        rows = self.q("SELECT CAST((t-?)/? AS INTEGER) k, MIN(t) t, AVG(v) avg, MIN(v) mn, MAX(v) mx FROM samples "
                      "WHERE channel_id=? AND t>=? AND t<=? GROUP BY k ORDER BY k",
                      (a, bucket, channel_id, a, b))
        return [[r["t"], r["avg"], r["mn"], r["mx"]] for r in rows]

    def window(self, channel_id, t0, t1):
        return self.q("SELECT t, v FROM samples WHERE channel_id=? AND t>=? AND t<=? ORDER BY t", (channel_id, t0, t1))
