# Gemischadaption verstehen und Falschluft finden
<!-- scope: all -->

Eigene Zusammenfassung, keine Herstellerunterlage.

## Was die Werte bedeuten
- **Lambdaregelung (kurzfristig, %):** schwankt im Betrieb um 0. Dauerhaft deutlich positiv heißt: Das Steuergerät muss anfetten, weil das Gemisch zu mager ist.
- **Adaption Leerlauf (additiv, %):** wirkt vor allem bei wenig Luftdurchsatz (Leerlauf). Ein hoher positiver Wert ist der klassische Hinweis auf **Falschluft**, also ungemessene Luft hinter dem Luftmassenmesser.
- **Adaption Teillast (multiplikativ, %):** wirkt über den ganzen Lastbereich. Ein hoher Wert deutet eher auf einen Messfehler des Luftmassenmessers, falschen Kraftstoffdruck oder Einspritzventile hin.
- Faustregel: Werte innerhalb von ±5 % sind unauffällig, ab etwa ±8 bis 10 % wird es kritisch. Am Anschlag kommt ein Fehlereintrag (z. B. VAG 17544/P1136 = Leerlauf zu mager).

## Typisches Bild bei Falschluft
- additive Adaption im Leerlauf stark positiv, unter Last fast normal
- Lambdaregelung im Leerlauf positiv, bei höherer Drehzahl kleiner
- Luftmasse im Leerlauf eher niedrig, Leerlauf eventuell unruhig

## Wo suchen (billig und schnell zuerst)
1. Schläuche der Kurbelgehäuseentlüftung und Unterdruckschläuche auf Risse prüfen (Sichtprüfung, Biegen)
2. Ansaugschlauch zwischen Luftmassenmesser und Drosselklappe (Schellen, Risse auf der Unterseite)
3. Dichtungen am Saugrohr und an der Drosselklappe, Bremskraftverstärker-Schlauch
4. Öleinfülldeckel und Ölmessstab (Dichtung)
5. Rauchtest (Smoke-Test) in der Werkstatt: findet auch versteckte Lecks

Vorsicht mit dem „Bremsenreiniger-Trick“: Er ist brennbar und darf nicht an heiße Teile oder Zündkabel kommen.

## Nach der Reparatur
- Adaptionswerte zurücksetzen (Fehlerspeicher löschen oder Grundeinstellung, je nach Steuergerät). Alternativ eine Weile fahren und erneut loggen.
- In OBDriver: dieselben Blöcke vorher und nachher aufnehmen und unter **Aufnahmen → Vergleichen** gegenüberstellen.

## Quellen
- Ross-Tech Wiki: [Common Procedures](https://wiki.ross-tech.com/wiki/index.php/Common_Procedures)
