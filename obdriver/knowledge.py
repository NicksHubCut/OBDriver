"""Richtwerte für die Ampel-Anzeige im Dashboard und als Kontext für die KI.

Werte sind grobe Richtwerte für betriebswarme Benzinmotoren, keine Herstellervorgaben.
Schlüssel "Name@Leerlauf" gelten nur bei Leerlauf (Drehzahl < 1000/min).
"""

DEFAULT_RANGES = {
    "Kühlmitteltemperatur": [-30, 112],
    "Ansauglufttemperatur": [-30, 75],
    "Lambdaregelung": [-10, 10],
    "Adaption Leerlauf (add)": [-8, 8],
    "Adaption Teillast (mul)": [-8, 8],
    "Bordspannung": [12.8, 14.8],
    "Steuergerätespannung": [12.8, 14.8],
    "Kurzzeit-Gemischkorrektur B1": [-15, 15],
    "Langzeit-Gemischkorrektur B1": [-10, 10],
    "Kurzzeit-Gemischkorrektur B2": [-15, 15],
    "Langzeit-Gemischkorrektur B2": [-10, 10],
    "Aussetzer Zyl. 1": [0, 3], "Aussetzer Zyl. 2": [0, 3], "Aussetzer Zyl. 3": [0, 3], "Aussetzer Zyl. 4": [0, 3],
    "Öltemperatur": [-30, 130],
    "Drehzahl@Leerlauf": [700, 950],
}


def range_for(name, ranges, idle):
    if idle and f"{name}@Leerlauf" in ranges:
        return ranges[f"{name}@Leerlauf"]
    return ranges.get(name)


def judge(value, rng):
    if value is None or not rng:
        return ""
    lo, hi = rng
    if value < lo or value > hi:
        return "warn"
    return "ok"
