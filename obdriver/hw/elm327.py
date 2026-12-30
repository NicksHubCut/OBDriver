"""ELM327-kompatible Adapter (z. B. OBDLink SX/EX, USB-ELM327). Nur generisches OBD-II,
dafür alle Protokolle inkl. CAN (für neuere Autos und andere Marken)."""
import re
import time

from .kline import ProtocolError
from .serialport import SerialPort, SerialError


class ELM327:
    def __init__(self, path, baud=None, log=lambda m: None, trace=None):
        self.log = log
        last = None
        for b in ([baud] if baud else [38400, 115200, 9600, 230400, 500000]):
            try:
                self.port = SerialPort(path, baud=b, dtr=True, rts=True, trace=trace)
            except SerialError:
                raise
            try:
                self.port.write(b"\r")
                time.sleep(0.1)
                self.port.flush_input()
                r = self.cmd("ATZ", timeout=3.0)
                if "ELM" in r or "OBD" in r.upper():
                    self.version = r.strip().splitlines()[-1] if r.strip() else "ELM327"
                    self.log(f"Adapter: {self.version} @ {b} Baud")
                    break
                last = f"keine ELM-Antwort bei {b} Baud"
            except ProtocolError as e:
                last = str(e)
            self.port.close()
            self.port = None
        if not self.port:
            raise ProtocolError(f"ELM327 nicht gefunden ({last})")
        for c in ("ATE0", "ATL0", "ATS0", "ATH0", "ATAT1", "ATSP0"):
            self.cmd(c)
        r = self.cmd("0100", timeout=12.0)
        if "UNABLE" in r or "NO DATA" in r or "ERROR" in r:
            raise ProtocolError(f"Kein OBD-Steuergerät gefunden: {r.strip()} (Zündung an?)")
        dp = self.cmd("ATDPN").strip().lstrip("A")
        self.proto_num = dp[:1]
        self.can = self.proto_num in "6789ABC" and self.proto_num != ""
        self.desc = self.cmd("ATDP").strip()
        self.log(f"Protokoll: {self.desc}")

    def cmd(self, c, timeout=2.0):
        self.port.write((c + "\r").encode())
        buf = b""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            chunk = self.port.read(256, 0.05)
            buf += chunk
            if buf.endswith(b">") or b">" in buf[-3:]:
                break
        else:
            raise ProtocolError(f"Zeitüberschreitung bei '{c}'")
        return buf.decode("ascii", "replace").replace(">", "").replace("\r", "\n")

    def query(self, data):
        r = self.cmd(data.hex().upper(), timeout=5.0)
        lines = [l.strip() for l in r.split("\n") if l.strip()]
        lines = [l for l in lines if not l.startswith("SEARCHING")]
        if not lines or any(x in lines[0] for x in ("NO DATA", "ERROR", "UNABLE", "STOPPED", "?")):
            raise ProtocolError(f"Keine Daten ({lines[0] if lines else 'leer'})")
        frames, multi = [], bytearray()
        for l in lines:
            m = re.match(r"^([0-9A-F]):(.*)$", l)
            if m:  # CAN Mehrfachrahmen
                multi += bytes.fromhex(re.sub(r"[^0-9A-F]", "", m.group(2)))
                continue
            h = re.sub(r"[^0-9A-F]", "", l)
            if len(h) <= 3 and multi == b"":  # Längenzeile vor Mehrfachrahmen
                continue
            if len(h) % 2 == 0 and h:
                frames.append(bytes.fromhex(h))
        if multi:
            frames.insert(0, bytes(multi))
        want = data[0] | 0x40
        good = [f for f in frames if f and f[0] == want]
        if not good:
            raise ProtocolError(f"Unerwartete Antwort: {' '.join(lines)}")
        return good

    def close(self):
        if self.port:
            self.port.close()
