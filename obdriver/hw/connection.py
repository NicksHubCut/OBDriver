"""Einheitliche Verbindung: KKL (VAG KW1281/KWP2000, generisches OBD über K-Line),
ELM327 (generisches OBD-II) oder Simulator."""
import time

from .elm327 import ELM327
from .kline import KLine, ProtocolError, classify_keywords, fast_init, finish_init, five_baud_init
from .kw1281 import KW1281
from .kwp import Iso9141, Iso14230, VagKWP
from .obd2 import OBD2
from .serialport import SerialPort

BAUDS_VAG = [10400, 9600, 4800, 1200]


class Connection:
    def __init__(self, cfg, log=lambda m: None, trace=None):
        self.cfg = cfg
        self.log = log
        self.port = None
        self.elm = None
        self.adapter = cfg.get("adapter", "kkl")
        self.mode = cfg.get("mode", "vag")
        self.address = int(str(cfg.get("address", "01")), 16)
        path = cfg.get("port", "/dev/ttyUSB0")
        try:
            if self.adapter == "elm327":
                self.elm = ELM327(path, baud=cfg.get("baud") or None, log=log, trace=trace)
                self.dev = OBD2(self.elm, name=self.elm.desc, can=self.elm.can, log=log)
                self.mode = "obd2"
            else:
                self.port = SerialPort(path, baud=10400, dtr=cfg.get("dtr", True), rts=cfg.get("rts", False),
                                       trace=trace)
                self.dev = self._kkl_vag() if self.mode == "vag" else self._kkl_obd()
            self.ident = self.dev.start()
        except Exception:
            if self.elm:
                self.elm.close()
            if self.port:
                self.port.close()
            raise
        self.protocol = self.dev.protocol
        if self.mode == "obd2" and hasattr(self.dev, "t"):
            self.protocol = f"OBD-II ({type(self.dev.t).__name__})" if not self.elm else f"OBD-II ({self.elm.desc})"

    # ---------------------------------------------------------- init
    def _kkl_vag(self):
        kl = KLine(self.port)
        bauds = [int(self.cfg["baud"])] if self.cfg.get("baud") else BAUDS_VAG
        err = None
        for i, b in enumerate(bauds):
            self.port.set_baud(b)
            try:
                kw1, kw2 = five_baud_init(kl, self.address, self.log)
            except ProtocolError as e:
                err = e
                self.log(str(e))
                time.sleep(0.6 if i < len(bauds) - 1 else 0)
                continue
            proto = classify_keywords(kw1, kw2)
            self.log(f"Protokoll: {proto} @ {b} Baud (Echo {'an' if kl.echo else 'aus'})")
            finish_init(kl, kw2)
            if proto == "KW1281":
                return KW1281(kl, self.log)
            if proto == "KWP2000":
                inv = kl.recv(0.5)
                if inv != (self.address ^ 0xFF):
                    self.log(f"Hinweis: erwartet ~Adresse 0x{self.address ^ 0xFF:02X}, erhalten 0x{inv:02X}")
                return VagKWP(kl, self.address, self.log)
            raise ProtocolError(f"Steuergerät meldet {proto} – bitte Modus 'Generisches OBD-II' wählen")
        raise ProtocolError(f"Steuergerät 0x{self.address:02X} antwortet nicht. Letzter Fehler: {err}")

    def _kkl_obd(self):
        kl = KLine(self.port)
        self.port.set_baud(10400)
        try:
            kw1, kw2 = five_baud_init(kl, 0x33, self.log)
            proto = classify_keywords(kw1, kw2)
            finish_init(kl, kw2)
            inv = kl.recv(0.5)
            if inv != 0xCC:
                self.log(f"Hinweis: erwartet 0xCC, erhalten 0x{inv:02X}")
            t = Iso9141(kl) if proto == "ISO9141" else Iso14230(kl, target=0x33, functional=True)
            return OBD2(t, name=proto, log=self.log)
        except ProtocolError as e:
            self.log(f"5-Baud-Init für OBD fehlgeschlagen ({e}), versuche Fast-Init")
        fast_init(kl, self.log)
        t = Iso14230(kl, target=0x33, functional=True)
        t.request([0x81])
        return OBD2(t, name="ISO14230 Fast-Init", log=self.log)

    # ---------------------------------------------------------- api
    @property
    def info(self):
        return {"adapter": self.adapter, "mode": self.mode, "address": f"{self.address:02X}",
                "protocol": self.protocol, "ident": self.ident,
                "baud": self.port.baud if self.port else None,
                "supported": getattr(self.dev, "supported", None), "vin": getattr(self.dev, "vin", "") or "",
                "basic": ("ok" if self.protocol == "KW1281" else "experimentell") if hasattr(self.dev, "basic_setting") else ""}

    def read_faults(self):
        return self.dev.read_faults()

    def clear_faults(self):
        return self.dev.clear_faults()

    def read_status(self):
        return self.dev.read_status() if hasattr(self.dev, "read_status") else None

    def read_item(self, item):
        return self.dev.read_group(item)

    @property
    def can_basic(self):
        return hasattr(self.dev, "basic_setting")

    def basic_setting(self, group):
        return self.dev.basic_setting(group)

    def basic_setting_exit(self, group):
        self.dev.basic_setting_exit(group)

    def keepalive(self):
        self.dev.keepalive()

    def close(self):
        try:
            self.dev.end()
        except Exception:
            pass
        if self.elm:
            self.elm.close()
        if self.port:
            self.port.close()
