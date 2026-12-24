# Agentenlesbarkeit im Maschinenbau

Abruf- und Auswertungsskripte der Studie **Agentenlesbarkeit im Maschinenbau 2027**. Hypothesen, Schwellen, Prognosen, Codebuch und Abrufregeln stehen in der Präregistrierung: <https://leitstand.one/studie> (English: <https://leitstand.one/en/study>). Dieses Repository setzt die Fassung 1.1 um. Werte, die die Präregistrierung festlegt, stehen gesammelt in [`agentenlesbarkeit/konfig.py`](agentenlesbarkeit/konfig.py).

Veröffentlicht werden hier Code, Codebuch und später der aggregierte Datensatz. Domainlisten, Sichtung und Rohantworten bleiben intern (siehe [Datenhaltung](#datenhaltung)).

## Regeln des Agenten

- Kennung `leitstand-studie/1.0 (+https://leitstand.one/studie)` und Kopfzeile `From: studie@leitstand.one`, auch im gerenderten Abruf. Es wird nie eine Browser- oder Bot-Kennung vorgetäuscht.
- Vor jeder Anfrage wird die robots.txt des Ziel-Hosts nach RFC 9309 geprüft, auch nach jeder Weiterleitung. Ausgewertet wird sie mit [`robots.py`](agentenlesbarkeit/robots.py), ohne Fremdbibliothek.
  - 4xx bedeutet „fehlt“: alles ist frei.
  - 5xx und 429 bedeuten „Serverfehler“: alles gilt als gesperrt.
  - Ein Netzfehler bedeutet „unerreichbar“: alles gilt als gesperrt und wird als technischer Fehlschlag notiert.
- Höchstens eine Anfrage je Host alle 5 Sekunden ([`drossel.py`](agentenlesbarkeit/drossel.py)). Ein größerer `Crawl-delay` in der robots.txt wird eingehalten.
- Vorbehalte nach dem TDM Reservation Protocol werden respektiert: Datei, Header oder Meta-Element. Bei einem Vorbehalt werden nur Status und Header gespeichert, der Inhalt wird verworfen.
- Challenges und Sperren werden nicht umgangen, sondern als Abweisung notiert. Eine Abweisung wird frühestens nach 24 Stunden einmal wiederholt.
- Chromium lädt keine Bilder, Medien und Schriften.
- Nur der explorative Arm `roh_signiert` signiert per Web Bot Auth (RFC 9421, Ed25519, [`signatur.py`](agentenlesbarkeit/signatur.py)). Der Hauptabruf für H4 bleibt unsigniert und unverifiziert.

## Installation

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[test]"
python -m playwright install chromium
pytest -q
```

## Ablauf

Alle Ausgaben gehören nach `intern/`. Das Verzeichnis ist von Git ausgeschlossen.

```bash
# 0. Rahmen: öffentliches VDMA-Mitgliederverzeichnis (vdma.eu/de/mitglieder) laden,
#    eine Anfrage je 5 s, rund eine halbe Stunde. Nur Firma, Website, PLZ, Ort, Land.
python -m agentenlesbarkeit rahmen-vdma --aus intern/rahmen_vdma.csv
#    -> rahmen_vdma.csv (intern) und rahmen_vdma.csv.protokoll.json (Stand, Zähler, SHA-256)
#    Swissmem (swissmem.ch, Mitgliederverzeichnis): je Anfangsbuchstabe, bei mehr als 200
#    Treffern nach Kanton aufgeteilt, rund fünf Minuten. Liechtenstein (PLZ 9485-9498) = LI.
python -m agentenlesbarkeit rahmen-swissmem --aus intern/rahmen_swissmem.csv

# 1. Ziehung (Fassung 1.2)
# 1a. Vor der Ziehung: Zähler und SHA-256 der Domainliste, ohne Startwert (veröffentlichen)
python -m agentenlesbarkeit ziehung --rahmen intern/rahmen_vdma.csv intern/rahmen_swissmem.csv \
    --aus intern/ziehung
# 1b. Nach dem festgelegten Zeitpunkt: Startwert aus drand quicknet, von zwei Relays geprüft
python -m agentenlesbarkeit startwert --zeit 2026-12-23T12:00:00+00:00 --aus intern/ziehung/startwert.json
# 1c. Ordnen mit diesem Startwert
python -m agentenlesbarkeit ziehung --rahmen intern/rahmen_vdma.csv intern/rahmen_swissmem.csv \
    --startwert-datei intern/ziehung/startwert.json --aus intern/ziehung
#    -> sichtungsliste.csv (intern) und ziehungsprotokoll.json (veröffentlichen)

# 2. Sichtung von Hand in Rangfolge: Spalte geschaeftsmodell (serie, produkt, projekt) oder
#    ausschluss (haendler, holding, branchenfremd, nicht_erreichbar, auf_wunsch, ...).
#    Je Geschäftsmodell 70 Domains aus DE und 30 aus CH. Arbeitsblatt mit klickbaren Domains
#    und Auswahllisten (sichtung liest .xlsx und .csv):
python -m agentenlesbarkeit arbeitsblatt --liste intern/ziehung/sichtungsliste.csv --aus intern/ziehung/sichtung.xlsx
#    Stand, Gewichte und Stichprobe:
python -m agentenlesbarkeit sichtung --liste intern/ziehung/sichtungsliste.csv \
    --stichprobe intern/ziehung/stichprobe.csv

# 3. Vollerhebung Zugang (H1, H4): robots.txt und Startseite, primäre Bedingung
python -m agentenlesbarkeit zugang --domains intern/ziehung/sichtungsliste.csv \
    --modus vollerhebung --netz rechenzentrum --client roh --aus intern/laeufe/voll_rz

# 4. Stichprobe: TDM-Datei, llms.txt, ai.txt, roh und Chromium, in beiden Netzen
python -m agentenlesbarkeit zugang --domains intern/ziehung/stichprobe.csv --modus stichprobe \
    --netz rechenzentrum --client roh,chromium --aus intern/laeufe/stichprobe_rz
python -m agentenlesbarkeit zugang --domains intern/ziehung/stichprobe.csv --modus stichprobe \
    --netz geschaeftsanschluss --client roh,chromium --aus intern/laeufe/stichprobe_ga

# 5. Nach frühestens 24 Stunden: Abweisungen einmal wiederholen (je Lauf)
python -m agentenlesbarkeit wiederholung --aus intern/laeufe/voll_rz --netz rechenzentrum --client roh

# 6. Merkmale A1–A5 aus den gespeicherten Läufen
python -m agentenlesbarkeit merkmale-a --lauf intern/laeufe/stichprobe_rz intern/laeufe/stichprobe_ga \
    --aus intern/merkmale/a_stichprobe.csv
```

Für den Pretest an 20 Domains außerhalb der Stichprobe reicht eine Textdatei mit einer Domain je Zeile.

### Signierter Arm (explorativ)

```bash
# einmalig: Schlüssel erzeugen (Dateien mit Rechten 0600, keine Bildschirmausgabe des Schlüssels);
# intern/signatur/privat.jwk.json als Secret WEB_BOT_AUTH_JWK in Cloudflare Pages hinterlegen
python -m agentenlesbarkeit schluessel --aus intern/signatur
# nach der Freigabe durch Cloudflare: muss 200 statt 401 liefern
python -m agentenlesbarkeit signatur-test --schluessel intern/signatur/privat.pem
# Lauf, nur im Rechenzentrum und mit eigenem Laufverzeichnis
python -m agentenlesbarkeit zugang --domains intern/ziehung/stichprobe.csv --modus stichprobe \
    --netz rechenzentrum --client roh_signiert --schluessel intern/signatur/privat.pem \
    --aus intern/laeufe/stichprobe_rz_signiert
```

Das Schlüsselverzeichnis liefert leitstand.one unter `/.well-known/http-message-signatures-directory` aus. Bei Cloudflare ist es ohne User-Agent-Muster registriert, damit unsignierte Abrufe mit derselben Kennung nicht als Fälschung gelten.

## Module und Codebuch

| Modul | Codebuch | Hypothese |
|---|---|---|
| `robots.py` | A1 robots.txt, A2 KI-Regel (Typ, Herkunft), Content Signal | H1 |
| `abruf.py`, `schutz.py` | A4 Abrufbarkeit, Schutzanbieter, Challenge | H4 |
| `zugang.py` | Ablauf je Domain, TDM-Vorbehalt, Wiederholung | H1, H4 |
| `merkmale_a.py` | A1–A5 je Domain, A5 Anteil ohne JavaScript | H1, H2, H4 |
| `rahmen.py` | Auswahlrahmen aus den Verzeichnissen von VDMA und Swissmem | alle |
| `ziehung.py` | Ziehung, Hash, Sichtung, Quoten je Geschäftsmodell und Land, Gewichte | alle |
| `arbeitsblatt.py` | Sichtungsliste als Excel mit Links, Auswahllisten und Prüfspalte | alle |
| `startwert.py` | Startwert aus drand quicknet, Prüfung über zwei Relays | alle |
| `signatur.py` | Web Bot Auth für den explorativen Arm `roh_signiert` | H4 (explorativ) |

Noch nicht enthalten: Seitenauswahl aus der Sitemap, Bereich B (Kenngrößen, PDF, Texterkennung, strukturierte Daten), der Codierbogen für Bereich C und die Auswertung (Wilson, Newcombe, Cluster-Bootstrap).

## Datenhaltung

- `intern/` und alle Domainlisten, WARC-Dateien und Indizes sind per `.gitignore` ausgeschlossen. Veröffentlicht werden nur der Hash der Domainliste, die Ziehungsregel und aggregierte Anteile.
- Rohantworten liegen als WARC (ISO 28500) vor. Sie können personenbezogene Angaben enthalten, die auf den abgerufenen Seiten stehen. Sie werden nicht ausgewertet, nicht weitergegeben und zwölf Monate nach Veröffentlichung der Ergebnisse gelöscht.
- Alle Merkmale werden aus den gespeicherten Antworten berechnet, nicht live. Jede Auswertung ist damit wiederholbar.

## Lizenz

Code: MIT (siehe `LICENSE`). Aggregierter Datensatz bei Veröffentlichung: CC BY 4.0.

---

**English.** Fetch and analysis scripts for the preregistered study *Agent Readability in Machinery 2027* (<https://leitstand.one/en/study>). The agent identifies as `leitstand-studie/1.0`, follows RFC 9309 for every host and redirect, makes at most one request per host every 5 seconds, respects TDM reservations, and never circumvents blocks. Domain lists and raw responses stay internal; only hashes and aggregate shares are published. Code under MIT, aggregated data under CC BY 4.0.
