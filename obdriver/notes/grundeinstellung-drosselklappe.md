# Grundeinstellung Drosselklappe (VAG, Steuergerät 01)
<!-- scope: all -->

Eigene Zusammenfassung aus öffentlichen Quellen (siehe unten). Keine Herstellerunterlage. Im Zweifel den Reparaturleitfaden befolgen.

## Wann nötig
- nach Abklemmen der Batterie, Aus- und Einbau oder Tausch des Motorsteuergeräts
- nach Reinigen oder Aus- und Einbau der Drosselklappe
- nach Aus- und Einbau des Gaspedals (E-Gas)

Ohne Anlernen laufen manche Motoren unrund, die Leerlaufdrehzahl schwankt, oder sie gehen aus.

## Vorbedingungen
- kein Fehler im Motorsteuergerät gespeichert. Nach dem Löschen die Zündung einmal aus- und wieder einschalten.
- Bordspannung mindestens 11,5 V. Bei schwacher Batterie besser ein Ladegerät anschließen.
- Drosselklappe sauber, nicht verkokt
- Kühlmitteltemperatur zwischen 5 und 95 °C. Für ältere Seilzug-Motoren wird in Foren oft > 80 °C empfohlen.
- **Zündung an, Motor aus.** Das Gaspedal während des Vorgangs nicht berühren.
- Stecker der Drosselklappe muss gesteckt sein, sonst ist keine Grundeinstellung möglich.

## Welche Gruppe?
| Ausführung | Gruppe |
|---|---|
| E-Gas (Drive-by-Wire), z. B. ME7.x ab ca. 2000 | **060** |
| Seilzug-Gas mit Drosselklappensteller | **098** |
| manche Magneti-Marelli- und Simos-Steuergeräte (z. B. Motoren ADY, AEE) | **001** statt 098 |
| Motor mit Leerlaufsteller (ISV) ohne Drosselklappensteller | keine Drosselklappen-Grundeinstellung |

## Ablauf (OBDriver)
1. Mit Steuergerät 01 verbinden, Fehlerspeicher lesen. Er sollte leer sein.
2. Live-Daten → **Grundeinstellung** → Gruppe wählen → Starten.
3. Die Klappe fährt hörbar. Die Anzeige wechselt typisch von „ADP. läuft“ zu „ADP. i.O.“ (bei Fehlschlag „ADP. ERROR“ o. ä.). Das dauert meist 10–30 s.
4. Beenden. Das Tool wechselt dabei zurück in die normale Messwertanzeige.
5. Zündung 10 s aus, dann Motor starten und den Leerlauf beobachten. Bei Seilzug-Motoren kann der Leerlauf nach dem Reinigen noch eine Weile unruhig sein, bis er sich im Fahrbetrieb nachadaptiert.

## Wenn es nicht klappt
- „wird nicht unterstützt“: falsche Gruppe (098 ↔ 060 ↔ 001 probieren) oder das Steuergerät kennt die Funktion nicht
- ADP-Fehler: Fehlerspeicher prüfen, Bordspannung prüfen, Drosselklappe reinigen, Stecker und Kabel prüfen
- Seilzug zu straff oder schwergängig: Das Anlernen schlägt fehl, oder der Tempomat funktioniert danach nicht
- KWP2000-Steuergeräte (z. B. viele ME7.5 ab 2002): Die Grundeinstellung ist in OBDriver **experimentell**. Im Zweifel VCDS(-Lite) nutzen.

## Quellen
- Ross-Tech Wiki: [Throttle Body Alignment (TBA)](https://wiki.ross-tech.com/wiki/index.php/Throttle_Body_Alignment_(TBA))
- Ross-Tech: [Basic Settings (Funktion 04)](https://www.ross-tech.com/vcds/tour/b-settings.php)
- motor-talk: [Polo 6N2 Drosselklappe anlernen](https://www.motor-talk.de/forum/drosselklappe-anlernen-t3249098.html), [Drosselklappe 1,4L](https://www.motor-talk.de/forum/drosselklappe-1-4l-t588607.html)
- Protokoll: [kw1281test](https://github.com/gmenounos/kw1281test) (KW1281 Blocktitel 0x28 = Grundeinstellung)
