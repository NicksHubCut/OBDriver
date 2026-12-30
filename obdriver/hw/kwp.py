"""KWP2000 (ISO 14230) und ISO 9141-2 Rahmen über die K-Line.

- VagKWP: VAG-Diagnose über KWP2000 nach 5-Baud-Reizung (z. B. Motor ME7.5 im A6 C5)
- Iso9141 / Iso14230: Transport für generisches OBD-II (Adresse 0x33)
"""
import time

from .dtc import describe_vag
from .formulas import decode_triplets
from .kline import ProtocolError

NRC = {0x10: "allgemein abgelehnt", 0x11: "Dienst nicht unterstützt", 0x12: "Unterfunktion nicht unterstützt",
       0x21: "beschäftigt, später wiederholen", 0x22: "Bedingungen nicht erfüllt", 0x31: "Wert außerhalb des Bereichs",
       0x33: "Zugriff verweigert (Login nötig)", 0x78: "Antwort folgt"}


def _cs(data):
    return sum(data) & 0xFF


class Iso14230:
    """Rahmen: [Fmt][Ziel][Quelle]([Len])[Daten][CS]"""

    def __init__(self, kl, target, source=0xF1, functional=False):
        self.k = kl
        self.target, self.source, self.functional = target, source, functional
        self.last = time.monotonic()

    def _frame(self, data):
        n = len(data)
        mode = 0xC0 if self.functional else 0x80
        hdr = [mode | n, self.target, self.source] if n < 64 else [mode, self.target, self.source, n]
        msg = hdr + list(data)
        return msg + [_cs(msg)]

    def _recv_frame(self, timeout):
        fmt = self.k.recv(timeout)
        hdr = [fmt]
        if fmt & 0x80:
            hdr += [self.k.recv(0.1), self.k.recv(0.1)]
        n = fmt & 0x3F
        if n == 0:
            n = self.k.recv(0.1)
            hdr.append(n)
        data = [self.k.recv(0.1) for _ in range(n)]
        cs = self.k.recv(0.1)
        if cs != _cs(hdr + data):
            raise ProtocolError("Prüfsummenfehler in KWP2000-Antwort")
        return bytes(data)

    def request(self, data, timeout=1.0):
        wait = 0.055 - (time.monotonic() - self.last)  # P3min
        if wait > 0:
            time.sleep(wait)
        self.k.send_bytes(self._frame(data))
        sid = data[0]
        end = time.monotonic() + 6.0
        while True:
            resp = self._recv_frame(timeout)
            self.last = time.monotonic()
            if resp and resp[0] == 0x7F and len(resp) >= 3 and resp[1] == sid:
                if resp[2] == 0x78 and time.monotonic() < end:
                    timeout = 5.0
                    continue
                raise ProtocolError(f"Negative Antwort auf 0x{sid:02X}: {NRC.get(resp[2], hex(resp[2]))}")
            if resp and resp[0] == (sid | 0x40):
                return resp
            if time.monotonic() > end:
                raise ProtocolError("Keine passende Antwort")

    def query(self, data):
        """Für generisches OBD: Liste der Antworten (hier ein Steuergerät)."""
        return [self.request(data)]


class Iso9141:
    """ISO 9141-2: [0x68 0x6A 0xF1][Daten][CS], Antworten [0x48 0x6B Src][Daten][CS]."""

    def __init__(self, kl):
        self.k = kl
        self.last = time.monotonic()

    def query(self, data):
        wait = 0.055 - (time.monotonic() - self.last)
        if wait > 0:
            time.sleep(wait)
        msg = [0x68, 0x6A, 0xF1] + list(data)
        self.k.send_bytes(msg + [_cs(msg)], inter_byte=0.005)
        raw = list(self.k.port.read_until_idle(gap=0.06, timeout=1.0))
        if self.k._pending:
            raw = self.k._pending + raw
            self.k._pending = []
        self.last = time.monotonic()
        frames, i = [], 0
        while i < len(raw):
            found = False
            for L in range(5, 12):
                if i + L <= len(raw) and raw[i] == 0x48 and _cs(raw[i:i + L - 1]) == raw[i + L - 1]:
                    frames.append(bytes(raw[i + 3:i + L - 1]))
                    i += L
                    found = True
                    break
            if not found:
                i += 1
        if not frames:
            raise ProtocolError("Keine gültige ISO-9141-Antwort")
        return [f for f in frames if f and f[0] == (data[0] | 0x40)] or frames


class VagKWP:
    protocol = "KWP2000"

    def __init__(self, kl, address, log=lambda m: None):
        self.t = Iso14230(kl, target=address)
        self.log = log

    def start(self):
        try:
            self.t.request([0x10, 0x89])
        except ProtocolError as e:
            self.log(f"StartDiagnosticSession: {e}")
        ident = ""
        for opt in (0x9B, 0x91):
            try:
                r = self.t.request([0x1A, opt])
                s = "".join(chr(c) if 32 <= c < 127 else " " for c in r[2:])
                ident = " ".join(s.split())
                if ident:
                    break
            except ProtocolError:
                continue
        try:  # FIN, falls das Steuergerät sie kennt (nur lesen)
            r = self.t.request([0x1A, 0x90])
            vin = "".join(chr(c) for c in r[2:] if 48 <= c < 91)
            self.vin = vin if len(vin) == 17 else ""
        except ProtocolError:
            self.vin = ""
        self.ident = ident
        self.log(f"Ident: {ident}" + (f" · FIN {self.vin}" if self.vin else ""))
        return ident

    def read_faults(self):
        r = self.t.request([0x18, 0x02, 0xFF, 0x00])
        out = []
        p = r[2:]
        for i in range(0, len(p) - 2, 3):
            code, st = (p[i] << 8) | p[i + 1], p[i + 2]
            d = describe_vag(code, None)
            d["type"] = f"Status 0x{st:02X}"
            d["sporadic"] = False  # Bedeutung der KWP-Statusbits ist steuergeräteabhängig: roh anzeigen
            d["raw_status"] = st
            out.append(d)
        return out

    def clear_faults(self):
        self.t.request([0x14, 0xFF, 0x00])

    def read_group(self, group):
        r = self.t.request([0x21, group & 0xFF])
        return decode_triplets(r[2:])

    # Grundeinstellung über startRoutineByLocalIdentifier – EXPERIMENTELL.
    # Bytes nach dem offenen Projekt kw1281test (Mitschnitt): 31 B8 00 <grp> starten,
    # 31 BA 00 <grp> lesen, 32 B8 00 <grp> beenden. Nicht an jedem Steuergerät geprüft.
    def basic_setting(self, group):
        g = group & 0xFF
        if getattr(self, "_basic_group", None) != g:
            self.t.request([0x31, 0xB8, 0x00, g])
            self._basic_group = g
        r = self.t.request([0x31, 0xBA, 0x00, g])
        data = r[2:]
        skip = len(data) % 3  # führende Bytes (z. B. 00 <grp>) vor den Tripeln überspringen
        return decode_triplets(data[skip:])

    def basic_setting_exit(self, group):
        try:
            self.t.request([0x32, 0xB8, 0x00, group & 0xFF])
        except ProtocolError:
            pass
        self._basic_group = None

    def keepalive(self):
        if time.monotonic() - self.t.last > 1.5:
            self.t.request([0x3E])

    def end(self):
        try:
            self.t.request([0x82])
        except Exception:
            pass
