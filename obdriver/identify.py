"""Fahrzeugerkennung: FIN dekodieren (offline) und VAG-Teilenummern auswerten."""
import re

WMI = {
    "WAU": "Audi", "WUA": "Audi (quattro GmbH)", "TRU": "Audi (Ungarn)", "WVW": "Volkswagen",
    "WV1": "VW Nutzfahrzeuge", "WV2": "VW Nutzfahrzeuge (Bus)", "TMB": "Škoda", "VSS": "SEAT",
    "WBA": "BMW", "WBS": "BMW M", "WDB": "Mercedes-Benz", "WDD": "Mercedes-Benz", "W0L": "Opel",
    "WF0": "Ford (Deutschland)", "VF1": "Renault", "VF3": "Peugeot", "VF7": "Citroën", "ZFA": "Fiat",
    "ZAR": "Alfa Romeo", "YV1": "Volvo", "YS3": "Saab", "JT2": "Toyota", "JTD": "Toyota", "SB1": "Toyota (UK)",
    "JHM": "Honda", "JMZ": "Mazda", "JN1": "Nissan", "SJN": "Nissan (UK)", "KMH": "Hyundai", "KNA": "Kia",
    "VF8": "Matra", "WP0": "Porsche", "SAJ": "Jaguar", "SAL": "Land Rover", "WME": "smart", "WMW": "MINI",
    "UU1": "Dacia", "TSM": "Suzuki", "JSA": "Suzuki", "JMB": "Mitsubishi", "XLR": "DAF",
}

# VAG: Stellen 7–8 der FIN bzw. die ersten zwei Zeichen vieler Teilenummern = Typ
VAG_TYPES = {
    "4B": "Audi A6 C5 / allroad", "4Z": "Audi allroad C5", "8E": "Audi A4 B6/B7", "8D": "Audi A4 B5",
    "8L": "Audi A3 8L", "8N": "Audi TT 8N", "4D": "Audi A8 D2", "4E": "Audi A8 D3", "4F": "Audi A6 C6",
    "8P": "Audi A3 8P", "8H": "Audi A4 Cabrio", "8Z": "Audi A2",
    "6N": "VW Polo 6N/6N2", "9N": "VW Polo 9N", "6Q": "VW Polo 9N (Teile auch Fabia/Ibiza)", "1J": "VW Golf 4 / Bora",
    "1H": "VW Golf 3 / Vento", "1E": "VW Golf 3 Cabrio", "3B": "VW Passat B5", "3C": "VW Passat B6",
    "1C": "VW New Beetle", "9C": "VW New Beetle", "6X": "VW Lupo / SEAT Arosa", "6E": "VW Lupo 3L",
    "7M": "VW Sharan / Ford Galaxy / SEAT Alhambra", "7D": "VW T4", "7H": "VW T5", "2D": "VW LT",
    "1K": "VW Golf 5 / Jetta", "1T": "VW Touran", "7L": "VW Touareg", "5Z": "VW Fox", "9K": "VW Caddy 2",
    "1U": "Škoda Octavia 1", "6Y": "Škoda Fabia 1", "3U": "Škoda Superb 1", "6K": "SEAT Ibiza/Córdoba 6K",
    "1M": "SEAT León/Toledo 1M", "6L": "SEAT Ibiza 6L",
}

YEAR = {c: y for c, y in zip("ABCDEFGHJKLMNPRSTVWXY123456789", list(range(1980, 2001)) + list(range(2001, 2010)))}
VIN_RE = re.compile(r"\b([A-HJ-NPR-Z0-9]{17})\b")
PART_RE = re.compile(r"\b(\d[A-Z0-9]{2})\s?(\d{3})\s?(\d{3})\s?([A-Z]{0,3})\b")
MODULE_FAMILY = {"906": "Motorsteuergerät", "907": "Steuergerät", "920": "Kombiinstrument", "919": "Kombi/Anzeige",
                 "959": "Komfort-/Zentralverriegelung", "927": "Getriebe", "614": "ABS/ESP", "655": "Airbag",
                 "035": "Radio", "953": "Lenksäule", "820": "Klima", "962": "Komfort", "997": "Motorsteuergerät"}


def decode_vin(vin):
    vin = (vin or "").strip().upper()
    if len(vin) != 17:
        return None
    wmi = vin[:3]
    out = {"vin": vin, "wmi": wmi, "make": WMI.get(wmi, ""), "year": None, "type": "", "type_code": ""}
    y = YEAR.get(vin[9])
    if y:
        out["year"] = y
        if vin[9].isalpha():  # Buchstaben wiederholen sich: 1980–2000 oder 2010–2030
            out["year_alt"] = y + 30
    if out["make"].startswith(("Audi", "Volkswagen", "VW", "Škoda", "SEAT")):
        code = vin[6:8]
        out["type_code"] = code
        out["type"] = VAG_TYPES.get(code, "")
    return out


def parts_from_text(text):
    out = []
    for m in PART_RE.finditer(text or ""):
        prefix, mid, _last, idx = m.groups()
        part = f"{prefix} {mid} {_last}{(' ' + idx) if idx else ''}"
        out.append({"part": part, "type_code": prefix[:2], "type": VAG_TYPES.get(prefix[:2], ""),
                    "module": MODULE_FAMILY.get(mid, "")})
    return out


def identify(sources):
    """sources: Liste von {"source", "ident", "vin"} -> Zusammenfassung mit Vorschlägen."""
    vins, parts = [], []
    for s in sources:
        for v in [s.get("vin") or ""] + VIN_RE.findall(s.get("ident") or ""):
            d = decode_vin(v)
            if d and d["vin"] not in {x["vin"] for x in vins} and (d["make"] or d["type"]):
                d["source"] = s.get("source", "")
                vins.append(d)
        for p in parts_from_text(s.get("ident")):
            p["source"] = s.get("source", "")
            parts.append(p)
    types = {}
    for p in parts:
        if p["type"]:
            # Kombiinstrument ist am aussagekräftigsten (modellspezifisch), Motorsteuergeräte werden geteilt
            w = 3 if p["module"] == "Kombiinstrument" else 1
            types[p["type"]] = types.get(p["type"], 0) + w
    for v in vins:
        if v["type"]:
            types[v["type"]] = types.get(v["type"], 0) + 5
    best = max(types, key=types.get) if types else ""
    make = next((v["make"] for v in vins if v["make"]), "")
    if not make and best:
        make = best.split()[0]
    year = next((v["year"] for v in vins if v.get("year")), None)
    return {"vins": vins, "parts": parts, "candidates": sorted(types.items(), key=lambda x: -x[1]),
            "best": best, "make": make, "year": year,
            "confidence": "hoch" if vins and best else ("mittel" if best else "gering")}


def match_profiles(result, vehicles):
    """Welche gespeicherten Fahrzeuge passen (über Typ-Code oder FIN)?"""
    out = []
    vin = next((v["vin"] for v in result["vins"]), "")
    for v in vehicles:
        score = 0
        if vin and v.get("vin", "").upper() == vin:
            score += 10
        txt = f"{v.get('make', '')} {v.get('model', '')} {v.get('name', '')}".lower()
        if result["best"]:
            words = [w for w in re.split(r"[\s/]+", result["best"].lower()) if len(w) > 1]
            score += sum(1 for w in words if w in txt)
        if score >= 2:
            out.append({"id": v["id"], "name": v["name"], "score": score})
    return sorted(out, key=lambda x: -x["score"])
