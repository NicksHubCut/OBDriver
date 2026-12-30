"""Umrechnung der VAG-Messwertblöcke (KW1281 / KWP2000, Gruppen 1..255).

Jeder Messwert kommt als Tripel (Formel, a, b). Die Tabelle entspricht den
verbreiteten offenen Formel-Tabellen. Unbekannte Formeln werden roh angezeigt
(z. B. "[43] 12/200"), damit nichts verloren geht und die KI die Rohwerte sieht.
"""


def _timing(a, b, mid):
    v = abs(b - mid) * 0.01 * a
    return v, "° n.OT" if b > mid else "° v.OT"


def _num(fn, unit):
    return lambda a, b: (fn(a, b), unit)


F = {
    1: _num(lambda a, b: 0.2 * a * b, "/min"),
    2: _num(lambda a, b: 0.002 * a * b, "%"),
    3: _num(lambda a, b: 0.002 * a * b, "°"),
    4: lambda a, b: _timing(a, b, 127),
    5: _num(lambda a, b: a * (b - 100) * 0.1, "°C"),
    6: _num(lambda a, b: 0.001 * a * b, "V"),
    7: _num(lambda a, b: 0.01 * a * b, "km/h"),
    8: _num(lambda a, b: 0.1 * a * b, ""),
    9: _num(lambda a, b: (b - 127) * 0.02 * a, "°"),
    11: _num(lambda a, b: 0.0001 * a * (b - 128) + 1, "λ"),
    12: _num(lambda a, b: 0.001 * a * b, "Ω"),
    13: _num(lambda a, b: (b - 127) * 0.001 * a, "mm"),
    14: _num(lambda a, b: 0.005 * a * b, "bar"),
    15: _num(lambda a, b: 0.01 * a * b, "ms"),
    18: _num(lambda a, b: 0.04 * a * b, "mbar"),
    19: _num(lambda a, b: 0.01 * a * b, "l"),
    20: _num(lambda a, b: a * (b - 128) / 128, "%"),
    21: _num(lambda a, b: 0.001 * a * b, "V"),
    22: _num(lambda a, b: 0.001 * a * b, "ms"),
    23: _num(lambda a, b: b / 256 * a, "%"),
    24: _num(lambda a, b: 0.001 * a * b, "A"),
    25: _num(lambda a, b: b * 1.421 + a / 182, "g/s"),
    26: _num(lambda a, b: b - a, "°C"),
    27: lambda a, b: _timing(a, b, 128),
    33: _num(lambda a, b: 100 * b / a if a else float(b), "%"),
    34: _num(lambda a, b: (b - 128) * 0.01 * a, "kW"),
    35: _num(lambda a, b: 0.01 * a * b, "l/h"),
    36: _num(lambda a, b: a * 2560 + b * 10, "km"),
    39: _num(lambda a, b: b / 256 * a, "mg/h"),
    45: _num(lambda a, b: 0.1 * a * b / 100, ""),
    47: _num(lambda a, b: (b - 128) * a, "ms"),
    48: _num(lambda a, b: b + a * 255, ""),
    49: _num(lambda a, b: (b / 4) * a * 0.1, "mg/h"),
    50: _num(lambda a, b: (b - 128) / (0.01 * a) if a else 0.0, "mbar"),
    51: _num(lambda a, b: (b - 128) / 255 * a, "mg/h"),
    52: _num(lambda a, b: b * 0.02 * a - a, "Nm"),
    53: _num(lambda a, b: (b - 128) * 1.4222 + 0.006 * a, "g/s"),
    54: _num(lambda a, b: a * 256 + b, ""),
    55: _num(lambda a, b: a * b / 200, "s"),
    56: _num(lambda a, b: a * 256 + b, "WSC"),
    59: _num(lambda a, b: (a * 256 + b) / 32768, "g/s"),
    60: _num(lambda a, b: (a * 256 + b) * 0.01, "s"),
    62: _num(lambda a, b: 0.256 * a * b, "S"),
    64: _num(lambda a, b: a + b, "Ω"),
    65: _num(lambda a, b: 0.01 * a * (b - 127), "mm"),
    66: _num(lambda a, b: a * b / 511.12, "V"),
    67: _num(lambda a, b: 640 * a + b * 2.5, "°"),
    68: _num(lambda a, b: (256 * a + b) / 7.365, "°/s"),
    69: _num(lambda a, b: (256 * a + b) * 0.3254, "bar"),
    70: _num(lambda a, b: (256 * a + b) * 0.192, "m/s²"),
}


def decode(f, a, b):
    """-> dict(value=float|None, unit=str, text=str)"""
    if f == 10:
        return {"value": float(1 if b else 0), "unit": "", "text": "WARM" if b else "KALT"}
    if f == 16:
        bits = "".join("1" if (b >> (7 - i)) & 1 else "0" for i in range(8))
        return {"value": None, "unit": "bin", "text": bits}
    if f == 17:
        return {"value": None, "unit": "", "text": (chr(a) + chr(b)).strip()}
    if f == 37:
        return {"value": float(b), "unit": "", "text": f"Status {b}"}
    if f == 44:
        return {"value": None, "unit": "", "text": f"{a:02d}:{b:02d}"}
    fn = F.get(f)
    if fn is None:
        return {"value": None, "unit": "roh", "text": f"[{f}] {a}/{b}"}
    try:
        v, unit = fn(a, b)
    except ZeroDivisionError:
        return {"value": None, "unit": "roh", "text": f"[{f}] {a}/{b}"}
    v = round(float(v), 4)
    return {"value": v, "unit": unit, "text": _fmt(v, unit)}


def _fmt(v, unit):
    if abs(v) >= 100:
        s = f"{v:.0f}"
    elif abs(v) >= 10:
        s = f"{v:.1f}"
    else:
        s = f"{v:.2f}" if abs(v) >= 1 else f"{v:.3f}"
    return f"{s} {unit}".strip()


def decode_triplets(data):
    out = []
    for i in range(0, len(data) - 2, 3):
        f, a, b = data[i], data[i + 1], data[i + 2]
        d = decode(f, a, b)
        d["raw"] = [f, a, b]
        out.append(d)
    return out
