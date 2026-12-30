# VW Polo 6N2 1.4: Diagnose-Notizen
<!-- scope: vw_polo_6n2_14 -->

- **Motorsteuergerät zuerst identifizieren** (Ident in OBDriver): Beim AUD findet man sowohl **Magneti Marelli 4LV** als auch **Bosch ME7.5.10** (z. B. Teilenummer 030 906 032 …). Die Messwertblöcke und die Grundeinstellung hängen davon ab.
- Der 6N2 hat meist noch einen **Gaszug** (kein E-Gas). Drosselklappe anlernen mit **Gruppe 098**. Lehnt das Steuergerät ab, **001** probieren (bei manchen Marelli-Steuergeräten). Laut Foren ist Kühlmittel > 80 °C sinnvoll.
- Leerlaufprobleme sind beim 1.4 häufig eine **verschmutzte Drosselklappe**. Nach dem Reinigen ist die Grundeinstellung Pflicht.
- **Kühlmitteltemperaturgeber** (Doppelgeber): Springende Werte in Block 001/004 (z. B. kurz -40 °C) deuten auf Geber oder Stecker hin.
- **Kombiinstrument** (Adresse 17): Kalte Lötstellen führen zum Ausfall der Tank- oder Temperaturanzeige. Die Wegfahrsperre sitzt im Kombi, deshalb nicht leichtfertig tauschen.
- Generisches OBD-II ist beim Baujahr 2000 nicht sicher vorhanden. Den VAG-Modus (KW1281) nutzen.

Quellen: motor-talk [Drosselklappe anlernen](https://www.motor-talk.de/forum/drosselklappe-anlernen-t3249098.html), [6N mit Leerlaufproblemen](https://www.motor-talk.de/forum/6n-mit-leerlaufproblemen-t657251.html), [Standgas zu hoch – Drosselklappe](https://www.motor-talk.de/forum/standgas-zu-hoch-drosselklappe-t2549017.html), Ross-Tech Wiki [TBA](https://wiki.ross-tech.com/wiki/index.php/Throttle_Body_Alignment_(TBA)).
