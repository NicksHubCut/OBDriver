"""Protokolltests gegen ein simuliertes Steuergerät auf Byte-Ebene (ohne Hardware).

Aufruf:  python3 -m unittest discover -s tests
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from obdriver.hw import kline  # noqa: E402
from obdriver.hw.dtc import decode_sae, vag_to_pcode  # noqa: E402
from obdriver.hw.formulas import decode  # noqa: E402
from obdriver.hw.kline import KLine, classify_keywords, finish_init, five_baud_init  # noqa: E402
from obdriver.hw.kw1281 import KW1281  # noqa: E402
from obdriver.hw.kwp import Iso14230  # noqa: E402

kline.time.sleep = lambda s: None  # Tests nicht ausbremsen


class FakeKW1281ECU:
    """Simuliert ein KW1281-Steuergerät inklusive Komplement-Quittung."""

    def __init__(self, port):
        self.port = port
        self.counter = 0
        self.tx = []        # Block, den das ECU gerade sendet
        self.tx_i = 0
        self.rx = []        # Block, den das ECU gerade empfängt
        self.queue = []     # weitere Blöcke, die nach ACK gesendet werden
        self.state = "init"
        self.faults = [(0x40, 0x86, 0x23), (0x02, 0x14, 0x81)]  # 16518, 00532

    def block(self, title, payload=b""):
        self.counter = (self.counter + 1) & 0xFF
        return [len(payload) + 3, self.counter, title, *payload, 0x03]

    def start_send(self, blk):
        self.tx, self.tx_i, self.state = blk, 0, "send"
        self.port.rx.append(blk[0])

    def on_byte(self, b):
        if self.state == "await_kw2inv":
            assert b == 0x75, hex(b)
            self.queue = [self.block(0xF6, b"036906014AM "), self.block(0xF6, b"MARELLI 4LV ")]
            self.start_send(self.queue.pop(0))
        elif self.state == "send":
            expect = self.tx[self.tx_i] ^ 0xFF
            assert b == expect, f"Komplement falsch: {b:02X} != {expect:02X}"
            self.tx_i += 1
            self.port.rx.append(self.tx[self.tx_i])
            if self.tx_i == len(self.tx) - 1:  # Blockende gesendet, ohne Quittung
                self.state, self.rx = "recv", []
        elif self.state == "recv":
            self.rx.append(b)
            L = self.rx[0]
            if len(self.rx) < L + 1:
                self.port.rx.append(b ^ 0xFF)
            if len(self.rx) == L + 1:
                assert self.rx[-1] == 0x03
                self.counter = self.rx[1]
                self.handle(self.rx[2], bytes(self.rx[3:-1]))

    def handle(self, title, payload):
        if title == 0x09:  # ACK
            nxt = self.queue.pop(0) if self.queue else self.block(0x09)
            return self.start_send(nxt)
        if title == 0x07:
            data = b"".join(bytes(f) for f in self.faults)
            self.queue = []
            return self.start_send(self.block(0xFC, data))
        if title == 0x05:
            self.faults = []
            return self.start_send(self.block(0x09))
        if title == 0x28:  # Grundeinstellung
            if payload[0] != 98:
                return self.start_send(self.block(0x0A))
            return self.start_send(self.block(0xE7, bytes([3, 10, 12, 21, 1, 125, 8, 1, 1, 37, 0, 5])))
        if title == 0x29:
            # Block 001: Drehzahl 800, Kühlmittel 90 °C, Lambda, Bits
            return self.start_send(self.block(0xE7, bytes([1, 200, 20, 5, 10, 190, 20, 128, 128, 16, 255, 0b10110000])))
        raise AssertionError(f"unbekannter Titel {title:02X}")


class FakePort:
    def __init__(self, echo=True):
        self.rx = []
        self.echo = echo
        self.baud = 10400
        self.breaks = 0
        self.ecu = FakeKW1281ECU(self)
        self.sync_pending = False

    def set_baud(self, b):
        self.baud = b

    def set_break(self, on):
        if on:
            self.breaks += 1
        elif self.breaks >= 5:
            self.sync_pending = True

    def flush_input(self):
        self.rx.clear()

    def write(self, data):
        for b in data:
            if self.echo:
                self.rx.append(b)
            if self.ecu.state == "init":
                continue
            # Das ECU sieht das Byte erst, nachdem das Echo gelesen wurde – hier vereinfacht sofort
            self._pending_for_ecu = b
            self.ecu.on_byte(b)

    def read_byte(self, timeout):
        if not self.rx and self.sync_pending:
            self.sync_pending = False
            self.rx += [0x55, 0x01, 0x8A]
            self.ecu.state = "await_kw2inv"
        return self.rx.pop(0) if self.rx else None

    def read(self, n, timeout):
        out = bytes(self.rx[:n])
        del self.rx[:n]
        return out


class KW1281Test(unittest.TestCase):
    def _connect(self, echo=True):
        port = FakePort(echo=echo)
        kl = KLine(port)
        kw1, kw2 = five_baud_init(kl, 0x01)
        self.assertEqual(classify_keywords(kw1, kw2), "KW1281")
        # Reihenfolge wie im echten Ablauf: ECU-Zustand vor finish_init setzen
        finish_init(kl, kw2)
        self.assertEqual(kl.echo, echo)
        dev = KW1281(kl)
        return port, dev

    def test_session(self):
        for echo in (True, False):
            port, dev = self._connect(echo)
            self.assertIn("036906014AM", dev.start())
            faults = dev.read_faults()
            self.assertEqual([f["code"] for f in faults], ["16518", "00532"])
            self.assertEqual(faults[0]["pcode"], "P0134")
            self.assertEqual(faults[1]["type"], "Kurzschluss nach Plus")
            self.assertTrue(faults[1]["sporadic"])
            vals = dev.read_group(1)
            self.assertEqual(vals[0]["value"], 800.0)
            self.assertEqual(vals[1]["value"], 90.0)
            self.assertEqual(vals[3]["text"], "10110000")
            vals = dev.basic_setting(98)
            self.assertEqual(vals[3]["text"], "Status 5")
            with self.assertRaises(Exception):
                dev.basic_setting(60)
            dev.basic_setting_exit(98)
            dev.keepalive()
            dev.clear_faults()
            self.assertEqual(dev.read_faults(), [])


class DecodeTest(unittest.TestCase):
    def test_vag_pcode(self):
        self.assertEqual(vag_to_pcode(16486), "P0102")
        self.assertEqual(vag_to_pcode(17544), "P1136")
        self.assertEqual(vag_to_pcode(17965), "P1557")
        self.assertIsNone(vag_to_pcode(532))

    def test_sae(self):
        self.assertEqual(decode_sae(0x01, 0x33), "P0133")
        self.assertEqual(decode_sae(0x44, 0x20), "C0420")

    def test_formulas(self):
        self.assertEqual(decode(5, 10, 190)["value"], 90.0)
        self.assertEqual(decode(6, 100, 141)["value"], 14.1)
        self.assertEqual(decode(10, 0, 1)["text"], "WARM")
        self.assertEqual(decode(99, 1, 2)["unit"], "roh")


class IdentifyDocsTest(unittest.TestCase):
    def test_vin(self):
        from obdriver.identify import decode_vin, identify
        d = decode_vin("WAUZZZ4B04N000123")
        self.assertEqual((d["make"], d["year"], d["type_code"]), ("Audi", 2004, "4B"))
        self.assertEqual(decode_vin("WVWZZZ6NZYW000456")["year"], 2000)
        r = identify([{"source": "Kombi", "ident": "6N0920802B  KOMBI+WEGFAHRSP VDO"}])
        self.assertEqual(r["best"], "VW Polo 6N/6N2")

    def test_docs_select(self):
        from obdriver import docs
        d = [{"title": "Kerzen", "text": "Zündkerzen wechseln alle 60000 km.\n\nDrehmoment 25 Nm."},
             {"title": "Drosselklappe", "text": "Drosselklappe reinigen und Grundeinstellung Gruppe 098 durchführen."}]
        out = docs.select(d, "Leerlauf schwankt nach Drosselklappe reinigen")
        self.assertEqual(out[0]["title"], "Drosselklappe")


class KWPFrameTest(unittest.TestCase):
    def test_frame_roundtrip(self):
        class P(FakePort):
            pass
        port = P(echo=False)
        kl = KLine(port)
        kl.echo = False
        t = Iso14230(kl, target=0x01)
        frame = t._frame([0x21, 0x01])
        self.assertEqual(frame[:3], [0x82, 0x01, 0xF1])
        self.assertEqual(frame[-1], sum(frame[:-1]) & 0xFF)
        resp = [0x84, 0xF1, 0x01, 0x61, 0x01, 0x01, 0xC8]
        port.rx = resp + [sum(resp) & 0xFF]
        self.assertEqual(t._recv_frame(0.1), bytes([0x61, 0x01, 0x01, 0xC8]))


if __name__ == "__main__":
    unittest.main()
