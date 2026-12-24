"""Ziehung und Sichtung (Präregistrierung, Abschnitt Grundgesamtheit und Stichprobe).

1. ziehe(): Verzeichnisse vereinigen, nach Domain deduplizieren, auf Deutschland und
   Schweiz beschränken, mit veröffentlichtem Startwert zufällig ordnen. Ausgegeben werden
   die interne Sichtungsliste und das Ziehungsprotokoll mit SHA-256 der Domainliste.
2. stand(): liest die ausgefüllte Sichtungsliste in Rangfolge, füllt je Geschäftsmodell
   100 Plätze, davon 70 aus Deutschland und 30 aus der Schweiz (Fassung 1.2), und schätzt
   aus allen bis zum Stopp gesichteten Domains die Anteile der sechs Zellen.
3. rahmen_hash(): Zähler und SHA-256 der Domainliste ohne Startwert, zum Veröffentlichen
   vor der Ziehung.
"""

from __future__ import annotations

import csv
import hashlib
import json
import platform
import random
import re
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from . import konfig

SCHICHTEN = ("serie", "produkt", "projekt")
QUOTE_LAND = {"DE": 70, "CH": 30}          # je Geschäftsmodell; zusammen 100 je Schicht
LAENDER = {"de": "DE", "deutschland": "DE", "germany": "DE",
           "ch": "CH", "schweiz": "CH", "switzerland": "CH", "suisse": "CH", "svizzera": "CH"}
SPALTEN_DOMAIN = ("domain", "website", "webseite", "url", "homepage", "internet")
SPALTEN_LAND = ("land", "country", "staat")
SPALTEN_NAME = ("name", "firma", "unternehmen", "company")


def normalisiere_domain(wert: str) -> str:
    wert = (wert or "").strip()
    if not wert:
        return ""
    if "://" not in wert:
        wert = "http://" + wert
    host = (urlsplit(wert).hostname or "").strip(".").lower()
    if host.startswith("www."):
        host = host[4:]
    try:
        ascii_host = host.encode("idna").decode("ascii") if host else ""
    except UnicodeError:                 # z. B. leeres Label wie in "www..beispiel.de"
        return ""
    if not re.fullmatch(r"[a-z0-9.-]+\.[a-z0-9-]{2,}", ascii_host):
        return ""
    return host


def _spalte(kopf: list[str], namen: tuple[str, ...]) -> str | None:
    for k in kopf:
        if k.strip().lower() in namen:
            return k
    return None


def lese_rahmen(dateien: list[str]) -> tuple[dict[str, dict], dict]:
    eintraege: dict[str, dict] = {}
    zaehler: dict[str, dict] = {}
    for datei in dateien:
        quelle = Path(datei).stem
        z = zaehler.setdefault(quelle, {"zeilen": 0, "ohne_domain": 0, "ausserhalb_de_ch": 0})
        with open(datei, encoding="utf-8-sig", newline="") as f:
            leser = csv.DictReader(f)
            kopf = leser.fieldnames or []
            sp_d, sp_l, sp_n = (_spalte(kopf, SPALTEN_DOMAIN), _spalte(kopf, SPALTEN_LAND),
                                _spalte(kopf, SPALTEN_NAME))
            if sp_d is None:
                raise SystemExit(f"{datei}: keine Spalte für die Website gefunden ({', '.join(SPALTEN_DOMAIN)})")
            for zeile in leser:
                z["zeilen"] += 1
                d = normalisiere_domain(zeile.get(sp_d, ""))
                if not d:
                    z["ohne_domain"] += 1
                    continue
                land = LAENDER.get((zeile.get(sp_l) or "").strip().lower(), "") if sp_l else ""
                if sp_l and land not in ("DE", "CH"):
                    z["ausserhalb_de_ch"] += 1
                    continue
                host = (urlsplit(zeile.get(sp_d, "") if "://" in zeile.get(sp_d, "")
                                 else "http://" + zeile.get(sp_d, "").strip()).hostname or d).strip(".").lower()
                e = eintraege.setdefault(d, {"domain": d, "host": host, "quellen": set(), "laender": set(),
                                             "name": (zeile.get(sp_n) or "").strip() if sp_n else ""})
                e["quellen"].add(quelle)
                if land:
                    e["laender"].add(land)
    # Land der Domain: eindeutig aus den Verzeichnissen, sonst "DE+CH". Bei "DE+CH" gilt der Sitz des
    # Websitebetreibers laut Impressum; er wird beim Sichten eingetragen (Fassung 1.2).
    for e in eintraege.values():
        e["land"] = "+".join(sorted(e["laender"], key=["DE", "CH"].index)) if e["laender"] else ""
    return eintraege, zaehler


def domain_hash(domains: list[str]) -> str:
    daten = "".join(d + "\n" for d in sorted(domains)).encode("utf-8")
    return hashlib.sha256(daten).hexdigest()


def rahmen_hash(dateien: list[str]) -> dict:
    """Zähler und Hash der Domainliste, ohne zu ordnen (vor Festlegung des Startwerts)."""
    eintraege, zaehler = lese_rahmen(dateien)
    domains = sorted(eintraege)
    laender: dict[str, int] = {}
    for e in eintraege.values():
        laender[e["land"]] = laender.get(e["land"], 0) + 1
    mehrere = sum(1 for e in eintraege.values() if len(e["quellen"]) > 1)
    return {
        "fassung": konfig.FASSUNG,
        "datum": date.today().isoformat(),
        "quellen": zaehler,
        "domains": len(domains),
        "domains_je_land": laender,
        "domains_in_mehreren_quellen": mehrere,
        "sha256_domainliste": domain_hash(domains),
        "hash_regel": "SHA-256 über die sortierten Domains, je Domain eine Zeile mit LF, UTF-8",
    }


def ziehe(dateien: list[str], startwert: int, ausgabe: str) -> dict:
    eintraege, zaehler = lese_rahmen(dateien)
    domains = sorted(eintraege)
    reihenfolge = domains[:]
    random.Random(startwert).shuffle(reihenfolge)
    ziel = Path(ausgabe)
    ziel.mkdir(parents=True, exist_ok=True)
    with open(ziel / "sichtungsliste.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["rang", "domain", "host", "quellen", "land", "name",
                    "geschaeftsmodell", "groesse", "ausschluss", "notiz"])
        for rang, d in enumerate(reihenfolge, 1):
            e = eintraege[d]
            w.writerow([rang, d, e["host"], "+".join(sorted(e["quellen"])), e["land"], e["name"],
                        "", "", "", ""])
    protokoll = {
        "fassung": konfig.FASSUNG,
        "datum": date.today().isoformat(),
        "startwert": str(startwert),
        "python": platform.python_version(),
        "verfahren": "Vereinigung der Verzeichnisse, Domain normalisiert (Kleinschreibung, ohne www., "
                     "ohne Pfad), dedupliziert, Sitz DE oder CH; sortiert und mit Python random.Random("
                     "startwert).shuffle geordnet; Sichtung in dieser Reihenfolge.",
        "quellen": zaehler,
        "domains": len(domains),
        "sha256_domainliste": domain_hash(domains),
        "hash_regel": "SHA-256 über die sortierten Domains, je Domain eine Zeile mit LF, UTF-8",
    }
    (ziel / "ziehungsprotokoll.json").write_text(json.dumps(protokoll, ensure_ascii=False, indent=2),
                                                 encoding="utf-8")
    return protokoll


def stand(sichtungsliste: str, ausgabe: str | None = None) -> dict:
    if str(sichtungsliste).lower().endswith(".xlsx"):          # Arbeitsblatt aus arbeitsblatt.py
        from .arbeitsblatt import lies
        zeilen = sorted(lies(sichtungsliste), key=lambda z: int(z["rang"]))
    else:
        # Auch aus Excel gespeichert: mit BOM (CSV UTF-8) und mit Semikolon als Trennzeichen
        with open(sichtungsliste, encoding="utf-8-sig", newline="") as f:
            kopf = f.readline()
            f.seek(0)
            trenner = ";" if kopf.count(";") > kopf.count(",") else ","
            zeilen = sorted(csv.DictReader(f, delimiter=trenner), key=lambda z: int(z["rang"]))
    zellen = [(s, l) for s in SCHICHTEN for l in QUOTE_LAND]
    plaetze: dict[tuple, list[dict]] = {c: [] for c in zellen}
    gesichtet = {c: 0 for c in zellen}
    ausgeschlossen: dict[str, int] = {}
    stopp = None
    luecke = None
    for z in zeilen:
        gm = z["geschaeftsmodell"].strip().lower()
        aus = z["ausschluss"].strip().lower()
        land = z.get("land", "").strip().upper()
        if not gm and not aus:
            luecke = int(z["rang"])
            break
        if aus:
            ausgeschlossen[aus] = ausgeschlossen.get(aus, 0) + 1
            continue
        if gm not in SCHICHTEN:
            raise SystemExit(f"Rang {z['rang']}: Geschäftsmodell '{gm}' unbekannt ({', '.join(SCHICHTEN)})")
        if land == "DE+CH":
            raise SystemExit(f"Rang {z['rang']}: Einträge aus DE und CH; Sitz laut Impressum als DE oder CH eintragen")
        if land not in QUOTE_LAND:
            raise SystemExit(f"Rang {z['rang']}: Land '{land}' unbekannt ({', '.join(QUOTE_LAND)})")
        zelle = (gm, land)
        gesichtet[zelle] += 1
        if len(plaetze[zelle]) < QUOTE_LAND[land]:
            plaetze[zelle].append(z)
        if all(len(plaetze[c]) >= QUOTE_LAND[c[1]] for c in zellen):
            stopp = int(z["rang"])
            break
    summe = sum(gesichtet.values())
    umfang = sum(QUOTE_LAND.values()) * len(SCHICHTEN)
    anteile = {c: (gesichtet[c] / summe if summe else None) for c in zellen}

    def name(c):
        return f"{c[0]}/{c[1]}"

    ergebnis = {
        "voll": stopp is not None,
        "stopp_rang": stopp,
        "erste_luecke_rang": luecke,
        "plaetze": {name(c): len(plaetze[c]) for c in zellen},
        "gesichtet_geeignet": {name(c): gesichtet[c] for c in zellen},
        "ausgeschlossen": ausgeschlossen,
        "zellanteile": {name(c): anteile[c] for c in zellen},
        "schichtanteile": {s: (sum(gesichtet[(s, l)] for l in QUOTE_LAND) / summe if summe else None)
                           for s in SCHICHTEN},
        # Gewicht je Domain einer Zelle: geschätzter Anteil im Rahmen / Anteil in der Stichprobe
        "gewichte": {name(c): (anteile[c] * umfang / QUOTE_LAND[c[1]] if anteile[c] is not None else None)
                     for c in zellen},
    }
    if ausgabe and stopp is not None:
        with open(ausgabe, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["domain", "host", "schicht", "rang", "land", "groesse", "gewicht"])
            for c in zellen:
                for z in plaetze[c]:
                    w.writerow([z["domain"], z.get("host") or z["domain"], c[0], z["rang"], c[1], z["groesse"],
                                f"{ergebnis['gewichte'][name(c)]:.6f}"])
    return ergebnis
