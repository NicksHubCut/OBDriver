# OBDriver

Fahrzeugdiagnose am Laptop: Fehlerspeicher, Live-Werte, Langzeitaufnahmen mit Diagrammen und ein KI-Chat, der die Messdaten kennt. Läuft unter Linux, nur mit Python 3 (keine weiteren Pakete).

Gemacht für ältere VW/Audi mit K-Line (z. B. **Audi A6 C5 2.0 von 2004**, **VW Polo 6N2 1.4 von 2000**) mit einem günstigen **KKL-409.1-Kabel**. Generisches OBD-II geht auch mit anderen Marken.

## Start

1. Zip entpacken (oder Ordner kopieren).
2. Einmalig `./install.sh` ausführen. Das Skript fragt jeden Schritt einzeln ab:
   - Rechte für das USB-Kabel (Gruppe `dialout`, danach einmal ab- und wieder anmelden)
   - eine Regel, damit ModemManager das Kabel nicht stört
   - einen Eintrag im Startmenü und ein Desktop-Symbol
3. Starten über das Symbol **OBDriver** oder mit `./start.sh`. Das Dashboard öffnet sich im Browser (`http://127.0.0.1:8765`).

Ohne Auto ausprobieren: Unter **Verbindung → Adapter** den **Simulator** wählen. Er spielt typische Fehlerbilder durch: Falschluft beim Audi, Lambdasonde und Tankgeber beim Polo.

## Was das Tool kann

| Bereich | Funktion |
|---|---|
| Verbindung | KKL-Kabel: VAG KW1281 und KWP2000 (alle Steuergeräte), generisches OBD-II über K-Line. ELM327/OBDLink: generisches OBD-II inkl. CAN. Auto-Scan aller Steuergeräte des Fahrzeugprofils |
| Fehlerspeicher | Lesen mit Klartext (VAG-5-stellig und P-Code, Fehlerart, sporadisch). Vor dem Löschen wird automatisch gesichert, danach noch einmal gelesen. Verlauf aller Abfragen |
| Live-Daten | Bis zu 8 Messwertblöcke oder PIDs gleichzeitig. Kacheln mit Richtwert-Ampel, Verlaufsdiagramm, Vorlagen je Fahrzeug, Fahrmodus mit großen Anzeigen |
| Aufnahmen | Langzeit in SQLite, Marker per Leertaste, wenn ein Symptom auftritt. Diagramm mit Zoom bis zum Einzelwert, Statistik, Notizen. Standby wird während der Aufnahme gesperrt, auch beim Zuklappen |
| Export | Markdown (auch als Kontext für jede KI), CSV, Druckansicht und PDF mit Diagramm |
| Grundeinstellung | Assistent mit Vorlagen je Fahrzeug (z. B. Drosselklappe anlernen 060/098/001), Abfrage der Vorbedingungen, Prüfung des Fehlerspeichers, Live-Status („ADP. läuft/i.O.“), Zeitlimit, Stopp. KW1281 regulär, KWP2000 nur experimentell und nach ausdrücklicher Freigabe |
| Vorher/Nachher | Aufnahmen nach Datum und Text filtern, zwei markieren → überlagertes Diagramm (relative Zeit) und Differenz-Tabelle. Auch zwei Fehlerspeicher-Abfragen lassen sich vergleichen (behoben, neu, unverändert) |
| Eigene Unterlagen | PDF (Text über `pdftotext`), Markdown, Text, HTML, Links, Notizen je Fahrzeug oder für alle. Die KI bekommt automatisch die passenden Abschnitte zur Frage. Mitgeliefert: eigene Notizen mit Quellenlinks (Drosselklappe, Falschluft, Readiness, Notizen zu A6 und Polo) |
| Fahrzeug erkennen | Liest die FIN (OBD-II, viele KWP2000-Steuergeräte) und die Teilenummern von Motor und Kombiinstrument, entschlüsselt Hersteller, Typ und Modelljahr offline und schlägt das passende Profil vor |
| Werkstatt-Historie | Grundeinstellungen werden mit Ergebnis protokolliert und gehen in den KI-Kontext |
| KI-Chat | Seitenleiste mit wählbarem Kontext (Fehlerspeicher, Live-Werte, Aufnahme, Vergleich, Unterlagen) und Schnellaktionen: Diagnose, Werte erklären, Was messen?, Bericht |

Tastenkürzel: **Leertaste** = Marker, **R** = Aufnahme, **F** = Fahrmodus, **K** = Chat, **1–7** = Ansichten.

## Welche Autos?

| Kabel | Was geht | Fahrzeuge |
|---|---|---|
| KKL 409.1 (K-Line) | **Alle Steuergeräte** (Fehlerspeicher, Messwertblöcke, Grundeinstellung) | VW, Audi, Seat, Škoda mit K-Line-Diagnose, grob 1995 bis 2004/05. Ab Golf 5, A3 8P, Passat B6 kommt CAN, dafür reicht die K-Line nicht |
| KKL 409.1 (K-Line) | Generisches OBD-II: Motor- und Abgasdaten, P-Codes, Readiness | Andere Marken mit K-Line (ISO 9141-2 / 14230), typisch EU-Benziner ab 2001 (Diesel ab 2004) bis ca. 2008: z. B. viele Opel, Ford, Peugeot/Citroën, Renault, Fiat, Toyota, Honda |
| ELM327 / OBDLink | Generisches OBD-II inkl. CAN | Praktisch alle Pkw: EU-Benziner ab 2001, Diesel ab 2004, USA ab 1996 |

Herstellerspezifische Diagnose für andere Marken (z. B. Opel-Steuergeräte, BMW, Mercedes) ist nicht eingebaut.

## KI einrichten

Unter **Einstellungen → KI**:

- **Claude:** API-Schlüssel aus der Claude Console (platform.claude.com) eintragen oder `ANTHROPIC_API_KEY` setzen. Braucht Internet, im Auto z. B. über den Handy-Hotspot.
- **Lokal oder OpenAI-kompatibel:** Ollama, LM Studio, llama.cpp, vLLM. Server-URL z. B. `http://localhost:11434/v1`. Den Heimrechner erreichst du über Tailscale mit `http://<tailscale-name>:11434/v1`.
- **Ohne KI:** **Aufnahmen → Export Markdown** und die Datei in einen beliebigen Chat ziehen.

Bei kleinen lokalen Modellen den **Kontextumfang** auf „kompakt“ stellen. Die FIN wird im KI-Kontext standardmäßig unkenntlich gemacht. Mit „ansehen“ im Chat siehst du genau, was die KI bekommt.

## Daten

Alles liegt in `./data` neben dem Programm: `obdriver.sqlite` und `config.json`, in der auch der API-Schlüssel steht (Rechte 600). Zum Sichern den Ordner kopieren.

## Wenn es nicht verbindet

- **`./start.sh`: „Keine Berechtigung“:** Manche Entpacker übernehmen die Ausführrechte nicht. Dann `bash start.sh` und `bash install.sh` verwenden.

- **Kein `/dev/ttyUSB0`:** Oft hat brltty das Kabel übernommen (vor allem bei CH340). `./install.sh` bietet an, das abzuschalten.
- **„Keine Berechtigung“:** `./install.sh` ausführen, dann ab- und wieder anmelden.
- **„Kein Sync-Byte“:** Zündung an? Richtiges Steuergerät gewählt? Unter **Erweitert** eine feste Baudrate probieren (Motor oft 10400 oder 9600).
- **Polo von 2000:** Generisches OBD gibt es je nach Motor nicht. Dann den Modus **VAG-Steuergerät** nehmen.
- **Protokoll:** Die Ansicht zeigt jedes gesendete und empfangene Byte. Zur Fehlersuche herunterladen.

## Grenzen und Sicherheit

- Noch nicht eingebaut: Anpassung, Codierung, Stellglieddiagnose. Dafür z. B. VCDS-Lite nutzen.
- Grundeinstellung: Bei KW1281 folgt sie dem bekannten Protokoll. Bei KWP2000 (z. B. viele ME7.5 ab 2002) ist sie experimentell. Vorbedingungen immer einhalten.
- Richtwerte sind grobe Erfahrungswerte, keine Herstellervorgaben. Die Feldnamen der Messwertblöcke sind typische Belegungen und können je Steuergerät abweichen.
- Während der Fahrt bedient der Beifahrer das Tool. Für den Fahrer gibt es nur Marker per Leertaste und den Fahrmodus.
- KI-Antworten sind Hinweise. Arbeiten an Bremsen, Airbag und Lenkung nur fachgerecht ausführen.

## Entwicklung

```
python3 -m unittest discover -s tests     # Protokolltests gegen ein simuliertes Steuergerät
python3 build_release.py                  # erzeugt dist/OBDriver-<version>.zip
python3 -m obdriver --help                # --host 0.0.0.0 = Tablet/Handy im WLAN als zweites Display
```
