"""Simulator: verhält sich wie eine echte Verbindung, damit Dashboard, Aufnahmen und
KI-Chat ohne Auto getestet werden können.

Szenarien (bewusst diagnostisch interessant):
- Audi A6 2.0: Falschluft (Gemisch im Leerlauf mager, Adaption add stark positiv), P1136 sporadisch
- Polo 1.4: Lambdasonde träge/ohne Aktivität (P0134), Tankgeber Kurzschluss im Kombi
"""
import math
import random
import time

from .dtc import describe_sae, describe_vag
from .kline import ProtocolError
from .formulas import _fmt
from .obd2 import PIDS

SCENARIOS = {
    "audi_a6_c5_20_alt": {
        "faults": {"01": [(17544, 0x89)], "03": [], "15": [], "17": [], "08": [(797, 0x83)]},
        "idle_lambda_offset": 7.5, "adapt_add": 9.4, "adapt_mul": 2.1, "o2_dead": False,
        "ident": {"01": "4B0906018AP 2.0l R4/5V ME7.5 | 0030 | Coding 00031", "17": "4B0920932E  KOMBI+WEGFAHRS. VDO",
                  "08": "4B0820043AF  A6 Klimavollautomat"},
        "vin": "WAUZZZ4B04N000123", "basic": {60}, "proto01": "KWP2000",
    },
    "vw_polo_6n2_14": {
        "faults": {"01": [(16518, 0x83)], "17": [(771, 0x1D)], "03": [], "15": []},
        "idle_lambda_offset": 0.5, "adapt_add": 1.2, "adapt_mul": -0.8, "o2_dead": True,
        "ident": {"01": "036906014AM MARELLI 4LV 1.4 | Coding 00031", "17": "6N0920802B  KOMBI+WEGFAHRSP VDO"},
        "vin": "WVWZZZ6NZYW000456", "basic": {98, 1}, "proto01": "KW1281",
    },
}
DEFAULT = SCENARIOS["audi_a6_c5_20_alt"]


class SimEngine:
    def __init__(self, sc):
        self.sc = sc
        self.t0 = time.monotonic()
        self.misfire = [0, 0, 0, 0]

    def state(self):
        t = time.monotonic() - self.t0
        ph = t % 120
        if ph < 30:
            rpm, thr = 800, 0
        elif ph < 45:
            k = (ph - 30) / 15
            rpm, thr = 800 + 2400 * k, 35
        elif ph < 75:
            rpm, thr = 2200, 18
        elif ph < 90:
            k = (ph - 75) / 15
            rpm, thr = 2200 + 2000 * k, 70
        else:
            k = (ph - 90) / 30
            rpm, thr = 4200 - 3400 * min(1, k * 2), 0
        rpm += random.uniform(-15, 15) + (20 * math.sin(t * 2.1) if thr == 0 else 0)
        load = max(18, min(95, 15 + thr * 0.9 + random.uniform(-1.5, 1.5)))
        speed = 0 if ph < 30 else max(0, (rpm - 800) / 30)
        cool = 20 + 70 * (1 - math.exp(-t / 200))
        if self.sc is SCENARIOS["vw_polo_6n2_14"] and int(t) % 90 == 45:
            cool = -40.0  # sporadischer Aussetzer des Temperaturgebers
        iat = 22 + 10 * (1 - math.exp(-t / 400)) + random.uniform(-0.3, 0.3)
        idle = thr == 0
        lam_off = self.sc["idle_lambda_offset"] * (1.0 if idle else 0.25)
        lam_ctrl = lam_off + 3 * math.sin(t * 6.0) + random.uniform(-0.5, 0.5)
        o2 = 0.45 if self.sc["o2_dead"] else 0.45 + 0.4 * math.copysign(1, math.sin(t * 6.0))
        maf = rpm * load * 0.00016
        inj = load * 0.1
        ign = (8 if idle else 18 + thr * 0.2) + random.uniform(-1, 1)
        batt = 14.1 + random.uniform(-0.06, 0.06)
        if not idle and random.random() < 0.03:
            self.misfire[2] += 1
        return dict(t=t, rpm=rpm, thr=thr * 0.85, load=load, speed=speed, cool=cool, iat=iat, lam=lam_ctrl,
                    o2=o2, maf=maf, inj=inj, ign=ign, batt=batt, idle=idle)


def _v(value, unit, text=None):
    value = round(float(value), 3)
    return {"value": value, "unit": unit, "text": text or _fmt(value, unit), "raw": []}


def _t(text):
    return {"value": None, "unit": "", "text": text, "raw": []}


class SimConnection:
    def __init__(self, cfg, profile_id, log=lambda m: None):
        self.sc = SCENARIOS.get(profile_id, DEFAULT)
        self.mode = cfg.get("mode", "vag")
        self.address = int(str(cfg.get("address", "01")), 16)
        self.addr = f"{self.address:02X}"
        self.log = log
        self.engine = SimEngine(self.sc)
        self.cleared_at = {}
        time.sleep(0.8)
        if self.mode == "vag" and self.addr not in self.sc["faults"] and self.addr not in self.sc["ident"]:
            raise ProtocolError(f"Simulator: Steuergerät 0x{self.addr} nicht verbaut")
        proto = self.sc.get("proto01", "KW1281") if self.addr == "01" else "KW1281"
        self.protocol = "Simulator " + (proto if self.mode == "vag" else "OBD-II")
        self.ident = self.sc["ident"].get(self.addr, f"SIM-Steuergerät {self.addr}") if self.mode == "vag" \
            else "Simulator ISO 9141-2"
        self.vin = self.sc.get("vin", "") if (self.mode == "obd2" or proto == "KWP2000") else ""
        self.basic_t0 = None
        self.supported = sorted(PIDS) if self.mode == "obd2" else None
        log(f"Simulator verbunden ({self.protocol}) – {self.ident}")

    @property
    def info(self):
        return {"adapter": "sim", "mode": self.mode, "address": self.addr, "protocol": self.protocol,
                "ident": self.ident, "baud": None, "supported": self.supported, "vin": self.vin,
                "basic": "" if self.mode == "obd2" else ("experimentell" if "KWP" in self.protocol else "ok")}

    def basic_setting(self, group):
        time.sleep(0.25)
        if self.mode != "vag" or self.addr != "01" or group not in self.sc.get("basic", set()):
            raise ProtocolError(f"Grundeinstellung {group:03d} wird von diesem Steuergerät nicht unterstützt")
        if self.basic_t0 is None:
            self.basic_t0 = time.monotonic()
        dt = time.monotonic() - self.basic_t0
        done = dt > 8
        angle = 2.4 + (0 if done else 20 * abs(math.sin(dt * 1.5)))
        return [_v(angle, "%"), _v(angle * 0.98 + 1.1, "%"), _v(min(8, int(dt)), ""),
                _t("ADP. i.O." if done else "ADP. läuft")]

    def basic_setting_exit(self, group):
        self.basic_t0 = None

    def read_faults(self):
        time.sleep(0.4)
        cl = self.cleared_at.get(self.addr)
        if self.mode == "obd2":
            if cl and time.monotonic() - cl < 90:
                return []
            out = []
            for code, st in self.sc["faults"].get("01", []):
                d = describe_sae(describe_vag(code)["pcode"] or "P0000")
                d["type"] = "gespeichert"
                out.append(d)
            return out
        if cl and time.monotonic() - cl < 90:
            return []
        return [describe_vag(c, s) for c, s in self.sc["faults"].get(self.addr, [])]

    def clear_faults(self):
        time.sleep(0.3)
        self.cleared_at[self.addr] = time.monotonic()

    def read_status(self):
        if self.mode != "obd2":
            return None
        return {"mil": False, "dtc_count": len(self.read_faults()),
                "readiness": [{"name": "Katalysator", "ready": True}, {"name": "Lambdasonde", "ready": not self.sc["o2_dead"]},
                              {"name": "Tankentlüftung", "ready": True}]}

    def keepalive(self):
        pass

    def close(self):
        pass

    def read_item(self, item):
        time.sleep(0.18 if self.mode == "vag" else 0.07)
        s = self.engine.state()
        if self.mode == "obd2":
            return self._pid(item, s)
        if self.addr == "01":
            return self._engine_group(item, s)
        if self.addr == "17":
            return self._cluster_group(item, s)
        raise ProtocolError(f"Messwertblock {item:03d} wird nicht unterstützt")

    def _engine_group(self, g, s):
        rpm = _v(round(s["rpm"] / 40) * 40, "/min")
        m = self.engine.misfire
        groups = {
            1: [rpm, _v(s["cool"], "°C"), _v(s["lam"], "%"), _t("11111111")],
            2: [rpm, _v(s["load"], "%"), _v(s["inj"], "ms"), _v(s["maf"], "g/s")],
            3: [rpm, _v(s["maf"], "g/s"), _v(s["thr"], "°"), _v(s["ign"], "° v.OT")],
            4: [rpm, _v(s["batt"], "V"), _v(s["cool"], "°C"), _v(s["iat"], "°C")],
            5: [rpm, _v(s["load"], "%"), _v(s["speed"], "km/h"), _t("Leerlauf" if s["idle"] else "Teillast")],
            15: [_v(m[0], ""), _v(m[1], ""), _v(m[2], ""), _t("Zündaussetzererkennung aktiv")],
            16: [_v(m[3], ""), _v(0, ""), _v(0, ""), _t("Zündaussetzererkennung aktiv")],
            32: [_v(self.sc["adapt_add"], "%"), _v(self.sc["adapt_mul"], "%")],
            33: [_v(s["lam"], "%"), _v(s["o2"], "V")],
        }
        if g not in groups:
            raise ProtocolError(f"Messwertblock {g:03d} wird nicht unterstützt")
        return groups[g]

    def _cluster_group(self, g, s):
        groups = {
            1: [_v(s["speed"], "km/h"), _v(round(s["rpm"]), "/min"), _t("Öldruck OK"), _t(time.strftime("%H:%M"))],
            2: [_v(s["speed"], "km/h"), _v(31 if self.sc["o2_dead"] else 42, "l"), _v(0 if self.sc["o2_dead"] else 120, "Ω"), _v(4.5, "°C")],
            3: [_v(s["cool"], "°C"), _t("Ölstand OK"), _v(s["cool"] - 5, "°C"), _v(0, "")],
        }
        if g not in groups:
            raise ProtocolError(f"Messwertblock {g:03d} wird nicht unterstützt")
        return groups[g]

    def _pid(self, pid, s):
        vals = {0x04: s["load"], 0x05: s["cool"], 0x06: s["lam"] * 0.6, 0x07: self.sc["adapt_add"] * 0.8,
                0x0B: 30 + s["load"] * 0.7, 0x0C: s["rpm"], 0x0D: s["speed"], 0x0E: s["ign"], 0x0F: s["iat"],
                0x10: s["maf"], 0x11: s["thr"], 0x14: s["o2"], 0x15: 0.65, 0x1F: s["t"], 0x42: s["batt"],
                0x33: 101, 0x46: 5}
        if pid not in PIDS:
            raise ProtocolError(f"PID 0x{pid:02X} nicht unterstützt")
        name = PIDS[pid][0]
        unit = {0x04: "%", 0x05: "°C", 0x06: "%", 0x07: "%", 0x0B: "kPa", 0x0C: "/min", 0x0D: "km/h",
                0x0E: "° v.OT", 0x0F: "°C", 0x10: "g/s", 0x11: "%", 0x14: "V", 0x15: "V", 0x1F: "s",
                0x42: "V", 0x33: "kPa", 0x46: "°C"}.get(pid, "")
        d = _v(vals.get(pid, 0), unit)
        d["name"] = name
        return [d]
