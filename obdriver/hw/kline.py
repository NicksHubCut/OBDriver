"""K-Line Grundlagen: Echo-Behandlung, 5-Baud-Reizung, Fast-Init (ISO 9141 / ISO 14230)."""
import time

from .serialport import SerialError


class ProtocolError(Exception):
    pass


class KLine:
    """Byteweiser Zugriff auf die K-Line. KKL-Kabel spiegeln jedes gesendete Byte (Echo)."""

    def __init__(self, port):
        self.port = port
        self.echo = True
        self._pending = []

    def send(self, b):
        self.port.write(bytes([b]))
        if self.echo:
            e = self.port.read_byte(0.3)
            if e is None:
                raise ProtocolError(f"Kein Echo für 0x{b:02X} (Kabel defekt oder Zündung aus?)")
            if e != b:
                raise ProtocolError(f"Falsches Echo: gesendet 0x{b:02X}, gelesen 0x{e:02X}")

    def send_bytes(self, data, inter_byte=0.0):
        for b in data:
            self.send(b)
            if inter_byte:
                time.sleep(inter_byte)

    def recv(self, timeout=1.0):
        if self._pending:
            return self._pending.pop(0)
        b = self.port.read_byte(timeout)
        if b is None:
            raise ProtocolError("Zeitüberschreitung: Steuergerät antwortet nicht")
        return b

    def unread(self, b):
        self._pending.insert(0, b)

    def flush(self):
        self._pending.clear()
        self.port.flush_input()


def _odd_parity_byte(addr7):
    ones = bin(addr7 & 0x7F).count("1")
    return (addr7 & 0x7F) | (0x80 if ones % 2 == 0 else 0)


def five_baud_init(kl, address, log=lambda m: None):
    """Sendet die Adresse mit 5 Baud über Break-Bitbanging.

    Gibt (kw1, kw2) zurück. Danach muss der Aufrufer ~kw2 senden (mit `finish_init`).
    """
    port = kl.port
    byte = _odd_parity_byte(address)
    bits = [0] + [(byte >> i) & 1 for i in range(8)]  # Startbit + 7 Daten + Parität
    port.set_break(False)
    time.sleep(0.35)  # W0/W5: Bus muss vorher ruhig sein
    kl.flush()
    log(f"5-Baud-Reizung Adresse 0x{address:02X} bei {port.baud} Baud")
    t0 = time.monotonic()
    for i, bit in enumerate(bits):
        port.set_break(bit == 0)
        target = t0 + (i + 1) * 0.2
        while True:
            left = target - time.monotonic()
            if left <= 0:
                break
            time.sleep(min(left, 0.02))
    port.set_break(False)  # Stoppbit, Leitung bleibt high
    port.flush_input()
    # Sync-Byte 0x55 abwarten (W1 = 20..300 ms nach dem Stoppbit)
    end = time.monotonic() + 1.2
    sync = None
    while time.monotonic() < end:
        b = port.read_byte(end - time.monotonic())
        if b is None:
            break
        if b == 0x55:
            sync = b
            break
    if sync is None:
        raise ProtocolError(f"Kein Sync-Byte (0x55) bei {port.baud} Baud. Zündung an? Adresse richtig?")
    kw1 = kl.recv(0.5)
    kw2 = kl.recv(0.5)
    log(f"Sync OK, Keywords 0x{kw1:02X} 0x{kw2:02X}")
    return kw1, kw2


def finish_init(kl, kw2):
    """Sendet ~KW2 (nach W4 ≈ 25..50 ms) und erkennt dabei, ob das Kabel ein Echo liefert."""
    time.sleep(0.03)
    inv = kw2 ^ 0xFF
    kl.port.write(bytes([inv]))
    b = kl.port.read_byte(0.15)
    if b == inv:
        kl.echo = True
    else:
        kl.echo = False
        if b is not None:
            kl.unread(b)


def fast_init(kl, log=lambda m: None):
    """ISO 14230 Fast-Init: 25 ms low, 25 ms high. Danach StartCommunication senden."""
    port = kl.port
    port.set_break(False)
    time.sleep(0.35)
    kl.flush()
    log("Fast-Init (ISO 14230)")
    port.set_break(True)
    time.sleep(0.025)
    port.set_break(False)
    time.sleep(0.025)
    port.flush_input()


def classify_keywords(kw1, kw2):
    k1, k2 = kw1 & 0x7F, kw2 & 0x7F
    if kw1 == 0x01 and kw2 == 0x8A:
        return "KW1281"
    if k2 == 0x0F and k1 in (0x69, 0x6B, 0x6D, 0x6F, 0x65, 0x67, 0x6A):  # 0xE9/EB/ED/EF ...
        return "KWP2000"
    if (kw1, kw2) in ((0x08, 0x08), (0x94, 0x94)):
        return "ISO9141"
    if k2 == 0x0F:
        return "KWP2000"
    raise ProtocolError(f"Unbekannte Keywords 0x{kw1:02X} 0x{kw2:02X}")


__all__ = ["KLine", "ProtocolError", "SerialError", "five_baud_init", "finish_init", "fast_init",
           "classify_keywords"]
