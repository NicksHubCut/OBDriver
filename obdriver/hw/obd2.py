"""Generisches OBD-II / EOBD (Mode 01/03/04/09), unabhängig vom Transport."""
import time

from .dtc import decode_sae, describe_sae
from .kline import ProtocolError

# pid: (Name, Funktion(datenbytes) -> [(wert, einheit), …])
PIDS = {
    0x04: ("Motorlast (berechnet)", lambda d: [(d[0] * 100 / 255, "%")]),
    0x05: ("Kühlmitteltemperatur", lambda d: [(d[0] - 40, "°C")]),
    0x06: ("Kurzzeit-Gemischkorrektur B1", lambda d: [((d[0] - 128) * 100 / 128, "%")]),
    0x07: ("Langzeit-Gemischkorrektur B1", lambda d: [((d[0] - 128) * 100 / 128, "%")]),
    0x08: ("Kurzzeit-Gemischkorrektur B2", lambda d: [((d[0] - 128) * 100 / 128, "%")]),
    0x09: ("Langzeit-Gemischkorrektur B2", lambda d: [((d[0] - 128) * 100 / 128, "%")]),
    0x0A: ("Kraftstoffdruck", lambda d: [(d[0] * 3, "kPa")]),
    0x0B: ("Saugrohrdruck", lambda d: [(d[0], "kPa")]),
    0x0C: ("Drehzahl", lambda d: [((d[0] * 256 + d[1]) / 4, "/min")]),
    0x0D: ("Geschwindigkeit", lambda d: [(d[0], "km/h")]),
    0x0E: ("Zündzeitpunkt", lambda d: [(d[0] / 2 - 64, "° v.OT")]),
    0x0F: ("Ansauglufttemperatur", lambda d: [(d[0] - 40, "°C")]),
    0x10: ("Luftmasse", lambda d: [((d[0] * 256 + d[1]) / 100, "g/s")]),
    0x11: ("Drosselklappe", lambda d: [(d[0] * 100 / 255, "%")]),
    0x1F: ("Laufzeit seit Start", lambda d: [(d[0] * 256 + d[1], "s")]),
    0x21: ("Strecke mit MIL an", lambda d: [(d[0] * 256 + d[1], "km")]),
    0x2F: ("Tankfüllstand", lambda d: [(d[0] * 100 / 255, "%")]),
    0x33: ("Luftdruck", lambda d: [(d[0], "kPa")]),
    0x42: ("Steuergerätespannung", lambda d: [((d[0] * 256 + d[1]) / 1000, "V")]),
    0x43: ("Absolute Last", lambda d: [((d[0] * 256 + d[1]) * 100 / 255, "%")]),
    0x44: ("Soll-Lambda", lambda d: [((d[0] * 256 + d[1]) * 2 / 65536, "λ")]),
    0x45: ("Relative Drosselklappe", lambda d: [(d[0] * 100 / 255, "%")]),
    0x46: ("Umgebungstemperatur", lambda d: [(d[0] - 40, "°C")]),
    0x5C: ("Öltemperatur", lambda d: [(d[0] - 40, "°C")]),
}
for _p in range(0x14, 0x1C):  # Lambdasonden (Sprungsonde): Spannung + Kurzzeitkorrektur
    _n = _p - 0x13
    PIDS[_p] = (f"Lambdasonde {_n} (B{1 if _n <= 4 else 2}S{(_n - 1) % 4 + 1})",
                lambda d: [(d[0] / 200, "V")] + ([((d[1] - 128) * 100 / 128, "%")] if d[1] != 0xFF else []))

READINESS = ["Verbrennungsaussetzer", "Kraftstoffsystem", "Bauteile",
             "Katalysator", "Kat-Heizung", "Tankentlüftung", "Sekundärluft", "Klimaanlage",
             "Lambdasonde", "Lambdasondenheizung", "Abgasrückführung"]


class OBD2:
    protocol = "OBD-II"

    def __init__(self, transport, name="", can=False, log=lambda m: None):
        self.t = transport
        self.name = name
        self.can = can
        self.log = log
        self.supported = []
        self.last = time.monotonic()

    def _q(self, data):
        r = self.t.query(bytes(data))
        self.last = time.monotonic()
        return r

    def start(self):
        sup = []
        for base in (0x00, 0x20, 0x40):
            if base and (base not in sup):
                break
            try:
                for resp in self._q([0x01, base]):
                    if len(resp) >= 6 and resp[1] == base:
                        bits = int.from_bytes(resp[2:6], "big")
                        for i in range(32):
                            if bits & (1 << (31 - i)):
                                sup.append(base + i + 1)
            except ProtocolError:
                break
        self.supported = sorted(set(sup))
        vin = ""
        try:
            vin = self.read_vin()
        except ProtocolError:
            pass
        self.vin = vin
        self.ident = f"{self.name} {('VIN ' + vin) if vin else ''}".strip()
        return self.ident

    def read_vin(self):
        r = self._q([0x09, 0x02])
        data = b"".join(x[2:] if len(x) > 2 else b"" for x in r)
        s = "".join(chr(c) for c in data if 48 <= c < 91)
        return s[-17:] if len(s) >= 17 else s

    def read_status(self):
        r = self._q([0x01, 0x01])[0]
        a, b, c, d = r[2], r[3], r[4], r[5]
        mil, count = bool(a & 0x80), a & 0x7F
        tests = []
        for i, name in enumerate(READINESS[:3]):
            if b & (1 << i):
                tests.append({"name": name, "ready": not bool(b & (1 << (i + 4)))})
        for i, name in enumerate(READINESS[3:]):
            if c & (1 << i):
                tests.append({"name": name, "ready": not bool(d & (1 << i))})
        return {"mil": mil, "dtc_count": count, "readiness": tests}

    def read_faults(self):
        out, seen = [], set()
        for mode in (0x03, 0x07):  # gespeicherte + anstehende (pending)
            try:
                resps = self._q([mode])
            except ProtocolError:
                continue
            for r in resps:
                p = r[2:] if self.can else r[1:]
                for i in range(0, len(p) - 1, 2):
                    if p[i] == 0 and p[i + 1] == 0:
                        continue
                    code = decode_sae(p[i], p[i + 1])
                    if code in seen:
                        continue
                    seen.add(code)
                    d = describe_sae(code)
                    d["type"] = "gespeichert" if mode == 0x03 else "anstehend (pending)"
                    out.append(d)
        return out

    def clear_faults(self):
        self._q([0x04])

    def read_group(self, pid):
        if pid not in PIDS:
            raise ProtocolError(f"PID 0x{pid:02X} unbekannt")
        name, fn = PIDS[pid]
        r = self._q([0x01, pid])[0]
        if len(r) < 3 or r[1] != pid:
            raise ProtocolError(f"PID 0x{pid:02X}: unerwartete Antwort")
        vals = []
        for i, (v, unit) in enumerate(fn(r[2:])):
            v = round(float(v), 3)
            vals.append({"value": v, "unit": unit, "text": f"{v:g} {unit}".strip(),
                         "name": name if i == 0 else f"{name} Korrektur", "raw": list(r[2:])})
        return vals

    def keepalive(self):
        if time.monotonic() - self.last > 2.5:
            self._q([0x01, 0x00])

    def end(self):
        pass
