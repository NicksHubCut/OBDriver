"""Fehlercodes: VAG-5-stellig (KW1281/KWP2000) und SAE (P0xxx …).

Die Tabellen sind bewusst klein gehalten (häufige Codes). Unbekannte Codes
werden trotzdem sauber angezeigt; die KI kennt in der Regel den Rest.
"""

# VAG-Fehlerart (Status-Byte & 0x7F), Bit 7 = sporadisch
ELABORATION = {
    0: "", 1: "Kurzschluss nach Plus", 2: "Kurzschluss nach Masse", 3: "kein Signal",
    4: "mechanischer Fehler", 5: "Eingang offen", 6: "Signal zu groß", 7: "Signal zu klein",
    8: "Regelgrenze überschritten", 9: "Adaptionsgrenze überschritten",
    10: "Adaptionsgrenze nicht erreicht", 11: "Regelgrenze nicht erreicht",
    12: "Adaptionsgrenze (mul) überschritten", 13: "Adaptionsgrenze (mul) nicht erreicht",
    14: "Adaptionsgrenze (add) überschritten", 15: "Adaptionsgrenze (add) nicht erreicht",
    16: "Signal außerhalb der Toleranz", 17: "Regeldifferenz", 18: "oberer Grenzwert",
    19: "unterer Grenzwert", 20: "Fehler in Grundeinstellung",
    21: "Druckaufbauzeit vorn zu lang", 22: "Druckabbauzeit vorn zu lang",
    23: "Druckaufbauzeit hinten zu lang", 24: "Druckabbauzeit hinten zu lang",
    25: "unbekannter Schaltzustand", 26: "Ausgang offen", 27: "unplausibles Signal",
    28: "Kurzschluss nach Plus", 29: "Kurzschluss nach Masse",
    30: "Unterbrechung/Kurzschluss nach Plus", 31: "Unterbrechung/Kurzschluss nach Masse",
    35: "Unterbrechung/Kurzschluss", 36: "Unterbrechung", 37: "Defekt", 39: "keine Kommunikation",
}

VAG = {
    532: "Versorgungsspannung B+", 668: "Versorgungsspannung Klemme 30",
    625: "Geschwindigkeitssignal", 849: "S-Kontakt am Zünd-/Anlassschalter (D)",
    1044: "Steuergerät falsch codiert", 1314: "Motorsteuergerät (keine Kommunikation)",
    1316: "ABS-Steuergerät (keine Kommunikation)", 1312: "Antriebs-Datenbus",
    1299: "Diagnose-Interface für Datenbus (J533)", 1128: "Wegfahrsperre",
    1176: "Schlüssel (Wegfahrsperre)", 1177: "Motorsteuergerät (Wegfahrsperre)",
    283: "Drehzahlfühler vorn links (G47)", 285: "Drehzahlfühler vorn rechts (G45)",
    287: "Drehzahlfühler hinten rechts (G44)", 290: "Drehzahlfühler hinten links (G46)",
    588: "Zünder Airbag Fahrerseite (N95)", 589: "Zünder Airbag Beifahrerseite (N131)",
    562: "Geber für Ölstand/Öltemperatur (G266)", 771: "Geber für Kraftstoffvorratsanzeige (G)",
    779: "Außentemperaturfühler (G17)", 797: "Geber für Sonneneinstrahlung (G107)",
    1272: "Stellmotor Temperaturklappe", 1086: "Motorkühlung (Kühlmittel)",
    65535: "Interner Speicherfehler im Steuergerät",
}

# SAE-Codes (Auszug). Codes P0xxx sind herstellerübergreifend genormt.
SAE = {
    "P0100": "Luftmassenmesser – Fehlfunktion", "P0101": "Luftmassenmesser – unplausibles Signal",
    "P0102": "Luftmassenmesser – Signal zu klein", "P0103": "Luftmassenmesser – Signal zu groß",
    "P0105": "Saugrohrdruckgeber – Fehlfunktion", "P0106": "Saugrohrdruckgeber – unplausibel",
    "P0110": "Ansauglufttemperaturgeber – Fehlfunktion", "P0112": "Ansauglufttemperatur – Signal zu klein",
    "P0113": "Ansauglufttemperatur – Signal zu groß", "P0115": "Kühlmitteltemperaturgeber – Fehlfunktion",
    "P0116": "Kühlmitteltemperaturgeber – unplausibel", "P0117": "Kühlmitteltemperatur – Signal zu klein",
    "P0118": "Kühlmitteltemperatur – Signal zu groß", "P0120": "Drosselklappenpotentiometer – Fehlfunktion",
    "P0121": "Drosselklappenpotentiometer – unplausibel", "P0122": "Drosselklappenpoti – Signal zu klein",
    "P0123": "Drosselklappenpoti – Signal zu groß", "P0125": "Kühlmitteltemperatur für Lambdaregelung nicht erreicht",
    "P0128": "Kühlmitteltemperatur unter Thermostat-Regeltemperatur",
    "P0130": "Lambdasonde B1S1 – Fehlfunktion", "P0131": "Lambdasonde B1S1 – Spannung zu klein",
    "P0132": "Lambdasonde B1S1 – Spannung zu groß", "P0133": "Lambdasonde B1S1 – zu träge",
    "P0134": "Lambdasonde B1S1 – keine Aktivität", "P0135": "Lambdasonde B1S1 – Heizung Fehlfunktion",
    "P0136": "Lambdasonde B1S2 – Fehlfunktion", "P0137": "Lambdasonde B1S2 – Spannung zu klein",
    "P0138": "Lambdasonde B1S2 – Spannung zu groß", "P0140": "Lambdasonde B1S2 – keine Aktivität",
    "P0141": "Lambdasonde B1S2 – Heizung Fehlfunktion",
    "P0170": "Gemischaufbereitung Bank 1 – Fehlfunktion", "P0171": "System zu mager (Bank 1)",
    "P0172": "System zu fett (Bank 1)", "P0174": "System zu mager (Bank 2)", "P0175": "System zu fett (Bank 2)",
    "P0201": "Einspritzventil Zyl. 1 – Stromkreis", "P0202": "Einspritzventil Zyl. 2 – Stromkreis",
    "P0203": "Einspritzventil Zyl. 3 – Stromkreis", "P0204": "Einspritzventil Zyl. 4 – Stromkreis",
    "P0300": "Zufällige/mehrere Verbrennungsaussetzer", "P0301": "Verbrennungsaussetzer Zylinder 1",
    "P0302": "Verbrennungsaussetzer Zylinder 2", "P0303": "Verbrennungsaussetzer Zylinder 3",
    "P0304": "Verbrennungsaussetzer Zylinder 4", "P0320": "Drehzahlgeber – Fehlfunktion",
    "P0321": "Drehzahlgeber – unplausibel", "P0322": "Drehzahlgeber – kein Signal",
    "P0325": "Klopfsensor 1 – Fehlfunktion", "P0327": "Klopfsensor 1 – Signal zu klein",
    "P0330": "Klopfsensor 2 – Fehlfunktion", "P0335": "Kurbelwellensensor – Fehlfunktion",
    "P0340": "Nockenwellensensor (Hallgeber) – Fehlfunktion", "P0341": "Nockenwellensensor – unplausibel",
    "P0351": "Zündspule A – Stromkreis", "P0352": "Zündspule B – Stromkreis",
    "P0353": "Zündspule C – Stromkreis", "P0354": "Zündspule D – Stromkreis",
    "P0400": "Abgasrückführung – Fehlfunktion", "P0401": "Abgasrückführung – Durchfluss zu gering",
    "P0410": "Sekundärluftsystem – Fehlfunktion", "P0411": "Sekundärluftsystem – Durchfluss falsch",
    "P0420": "Katalysator Bank 1 – Wirkung unter Schwellwert",
    "P0440": "Tankentlüftung – Fehlfunktion", "P0441": "Tankentlüftung – Durchfluss falsch",
    "P0442": "Tankentlüftung – kleines Leck", "P0443": "Tankentlüftungsventil – Stromkreis",
    "P0455": "Tankentlüftung – großes Leck", "P0500": "Geschwindigkeitssignal – Fehlfunktion",
    "P0501": "Geschwindigkeitssignal – unplausibel", "P0505": "Leerlaufregelung – Fehlfunktion",
    "P0506": "Leerlaufdrehzahl zu niedrig", "P0507": "Leerlaufdrehzahl zu hoch",
    "P0560": "Bordnetzspannung – Fehlfunktion", "P0562": "Bordnetzspannung zu niedrig",
    "P0563": "Bordnetzspannung zu hoch", "P0600": "CAN/serielle Kommunikation", "P0601": "Steuergerät – Prüfsummenfehler",
    "P0604": "Steuergerät – RAM-Fehler", "P0605": "Steuergerät – ROM-Fehler",
    "P0638": "Drosselklappensteller – Regelbereich", "P0650": "MIL (Motorkontrollleuchte) – Stromkreis",
    "P1136": "Langzeitadaption Leerlauf (add) Bank 1 – System zu mager (VAG)",
    "P1137": "Langzeitadaption Leerlauf (add) Bank 1 – System zu fett (VAG)",
    "P1128": "Langzeitadaption Teillast (mul) Bank 1 – System zu mager (VAG)",
    "P1129": "Langzeitadaption Teillast (mul) Bank 1 – System zu fett (VAG)",
    "P1545": "Drosselklappensteuerung – Fehlfunktion (VAG)", "P1558": "Drosselklappenantrieb – elektrischer Fehler (VAG)",
    "P1559": "Drosselklappensteuerung – Grundeinstellung fehlerhaft (VAG)",
    "P1564": "Drosselklappe – Unterspannung bei Grundeinstellung (VAG)",
    "P1565": "Drosselklappe – unterer Anschlag nicht erreicht (VAG)",
    "P1570": "Motorsteuergerät gesperrt (Wegfahrsperre, VAG)",
    "P1602": "Spannungsversorgung Kl. 30 zu klein (VAG)",
}


def vag_to_pcode(code):
    """VAG 16384..17407 -> P0xxx, 17408.. -> P1xxx (dezimal), sonst None."""
    if 16384 <= code < 17408:
        return f"P{code - 16384:04d}"
    if 17408 <= code < 18432:
        return f"P{code - 16408:04d}"
    return None


def describe_vag(code, status=None):
    p = vag_to_pcode(code)
    text = VAG.get(code) or (SAE.get(p) if p else None) or ""
    d = {"code": f"{code:05d}", "pcode": p or "", "text": text, "raw_status": status}
    if status is not None:
        d["type"] = ELABORATION.get(status & 0x7F, f"Fehlerart {status & 0x7F}")
        d["sporadic"] = bool(status & 0x80)
    return d


def decode_sae(a, b):
    letter = "PCBU"[(a >> 6) & 3]
    return f"{letter}{(a >> 4) & 3}{a & 0xF:X}{(b >> 4) & 0xF:X}{b & 0xF:X}"


def describe_sae(code):
    return {"code": code, "pcode": code, "text": SAE.get(code, ""), "type": "", "sporadic": False}
