"""VAG KW1281 (ältere VW/Audi bis ca. 2004, z. B. Polo 6N2, viele Steuergeräte im A6 C5).

Blockaufbau: [Länge][Zähler][Titel][Daten…][0x03]
Jedes Byte außer dem Blockende wird vom Empfänger mit seinem Komplement quittiert.
"""
import time

from .dtc import describe_vag
from .formulas import decode_triplets
from .kline import ProtocolError

ACK, NAK = 0x09, 0x0A
T_IDENT_ASCII = 0xF6
T_FAULTS = 0xFC
T_GROUP = 0xE7
T_GROUP_RAW = 0xF4
T_GROUP_TEXT = 0x02
C_READ_IDENT, C_CLEAR, C_END, C_READ_FAULTS, C_GROUP = 0x00, 0x05, 0x06, 0x07, 0x29
C_BASIC = 0x28  # Grundeinstellung (VAG 1551/1552 Funktion 04): Gruppe senden, Antwort wie Messwertblock


class KW1281:
    protocol = "KW1281"

    def __init__(self, kl, log=lambda m: None):
        self.k = kl
        self.counter = 0
        self.log = log
        self.last = time.monotonic()

    # ------------------------------------------------------------ blocks
    def recv_block(self, timeout=1.2):
        L = self.k.recv(timeout)
        if L < 3:
            raise ProtocolError(f"Ungültige Blocklänge {L}")
        self.k.send(L ^ 0xFF)
        data = []
        for i in range(L):
            b = self.k.recv(0.6)
            data.append(b)
            if i < L - 1:
                self.k.send(b ^ 0xFF)
        if data[-1] != 0x03:
            raise ProtocolError(f"Blockende fehlt (0x{data[-1]:02X})")
        self.counter = data[0]
        self.last = time.monotonic()
        return data[1], bytes(data[2:-1])

    def send_block(self, title, payload=b""):
        self.counter = (self.counter + 1) & 0xFF
        blk = [len(payload) + 3, self.counter, title, *payload]
        for b in blk:
            self.k.send(b)
            c = self.k.recv(0.6)
            if c != b ^ 0xFF:
                raise ProtocolError(f"Falsches Komplement: 0x{c:02X} für 0x{b:02X}")
        self.k.send(0x03)
        self.last = time.monotonic()

    def read_until_ack(self):
        blocks = []
        for _ in range(64):
            t, p = self.recv_block()
            if t == ACK:
                return blocks
            blocks.append((t, p))
            self.send_block(ACK)
        raise ProtocolError("Zu viele Antwortblöcke")

    # ------------------------------------------------------------ dialog
    def start(self):
        """Nach der Reizung: Identifikationsblöcke empfangen."""
        blocks = self.read_until_ack()
        parts = []
        for t, p in blocks:
            if t == T_IDENT_ASCII:
                s = "".join(chr(c) if 32 <= c < 127 else " " for c in p).strip()
                if s:
                    parts.append(s)
        self.ident = " | ".join(parts)
        self.log(f"Ident: {self.ident}")
        return self.ident

    def transact(self, title, payload=b""):
        self.send_block(title, payload)
        return self.read_until_ack()

    def read_faults(self):
        blocks = self.transact(C_READ_FAULTS)
        out = []
        for t, p in blocks:
            if t != T_FAULTS:
                continue
            for i in range(0, len(p) - 2, 3):
                code, st = (p[i] << 8) | p[i + 1], p[i + 2]
                if code == 0xFFFF and st == 0x88:
                    continue  # "Kein Fehler erkannt"
                out.append(describe_vag(code, st))
        return out

    def clear_faults(self):
        self.transact(C_CLEAR)

    def _group(self, title, group, what):
        self.send_block(title, bytes([group & 0xFF]))
        t, p = self.recv_block()
        if t == T_GROUP:
            return decode_triplets(p)
        if t in (ACK, NAK):
            raise ProtocolError(f"{what} {group:03d} wird von diesem Steuergerät nicht unterstützt")
        if t == T_GROUP_TEXT:
            s = "".join(chr(c) if 32 <= c < 127 else " " for c in p).strip()
            return [{"value": None, "unit": "", "text": s, "raw": list(p)}]
        if t == T_GROUP_RAW:
            return [{"value": None, "unit": "roh", "text": p.hex(" "), "raw": list(p)}]
        raise ProtocolError(f"Unerwartete Antwort 0x{t:02X} auf {what}")

    def read_group(self, group):
        return self._group(C_GROUP, group, "Messwertblock")

    def basic_setting(self, group):
        """Grundeinstellung: jede Abfrage hält sie aktiv. Beenden durch normale Messwertabfrage."""
        return self._group(C_BASIC, group, "Grundeinstellung")

    def basic_setting_exit(self, group):
        try:
            self.read_group(group)
        except ProtocolError:
            pass

    def keepalive(self):
        if time.monotonic() - self.last > 0.5:
            self.send_block(ACK)
            t, _ = self.recv_block()
            if t != ACK:
                self.log(f"Keepalive: unerwarteter Block 0x{t:02X}")

    def end(self):
        try:
            self.send_block(C_END)
        except Exception:
            pass
