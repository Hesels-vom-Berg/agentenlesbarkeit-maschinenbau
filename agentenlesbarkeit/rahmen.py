"""Auswahlrahmen aus dem öffentlichen Mitgliederverzeichnis des VDMA.

Quelle: https://www.vdma.eu/de/mitglieder (öffentlich, ohne Anmeldung). Die Seite lädt das
Verzeichnis seitenweise über einen Liferay-Ressourcenaufruf (getPage, 10 Einträge je Seite).
Übernommen werden nur Firma, Website, PLZ, Ort, Land und die Verzeichnisnummer. Telefon,
E-Mail und Kurzname bleiben weg (Datensparsamkeit, Präregistrierung Abschnitt Datenschutz).

Abruf mit dem Studien-User-Agent, Kopfzeile From, nach robots.txt und mit dem Mindestabstand
der Studie je Anfrage. Ausgabe: CSV für `ziehung` und ein Protokoll mit Stand, Zählern und
SHA-256 der CSV. Die CSV bleibt intern; veröffentlicht werden Protokoll und Hash.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

from . import konfig, robots

VDMA_SEITE = "https://www.vdma.eu/de/mitglieder"
VDMA_ROBOTS = "https://www.vdma.eu/robots.txt"
PORTLET = re.compile(r"org_vdma_publicusers_portlet_PublicUsersPortlet_INSTANCE_([A-Za-z0-9]+)")
SPALTEN = ["vdma_id", "firma", "website", "plz", "ort", "land"]
VERSUCHE = 3


def _ressource_url(instanz: str) -> str:
    pid = f"org_vdma_publicusers_portlet_PublicUsersPortlet_INSTANCE_{instanz}"
    return (f"{VDMA_SEITE}?p_p_id={pid}&p_p_lifecycle=2&p_p_state=normal&p_p_mode=view"
            f"&p_p_resource_id=getPage&p_p_cacheability=cacheLevelPage")


def _text(wert) -> str:
    return re.sub(r"\s+", " ", str(wert or "")).strip()


def _eintrag(roh: dict) -> list[str]:
    return [_text(roh.get("id")),
            _text(roh.get("companyName") or roh.get("name1")),
            _text(roh.get("webAddr")),
            _text(roh.get("plz")),
            _text(roh.get("city")),
            _text(roh.get("country"))]


class Fehler(RuntimeError):
    pass


def lade_vdma(ausgabe: str, abstand_s: float = konfig.ABSTAND_S,
              transport: httpx.BaseTransport | None = None, schlafen=time.sleep) -> dict:
    kopf = {"User-Agent": konfig.USER_AGENT, "From": konfig.KONTAKT}
    with httpx.Client(headers=kopf, transport=transport, follow_redirects=True,
                      timeout=httpx.Timeout(konfig.TIMEOUT_GESAMT_S,
                                            connect=konfig.TIMEOUT_VERBINDUNG_S)) as client:
        def warten():
            schlafen(abstand_s)

        r = client.get(VDMA_ROBOTS)
        if r.status_code >= 500 or r.status_code == 429:
            raise Fehler(f"robots.txt: HTTP {r.status_code}, Abruf nach RFC 9309 gesperrt")
        rb = robots.parse(r.text) if r.status_code == 200 else robots.fehlt()
        if not rb.erlaubt(konfig.PRODUKT, VDMA_SEITE):
            raise Fehler("robots.txt sperrt das Mitgliederverzeichnis für leitstand-studie")
        verzoegerung = rb.crawl_delay(konfig.PRODUKT)
        if verzoegerung and verzoegerung > abstand_s:
            abstand_s = verzoegerung
        warten()

        r = client.get(VDMA_SEITE)
        r.raise_for_status()
        treffer = PORTLET.search(r.text)
        if not treffer:
            raise Fehler("Verzeichnis-Portlet auf der Seite nicht gefunden (Seitenaufbau geändert?)")
        instanz = treffer.group(1)
        url = _ressource_url(instanz)
        feld = f"_org_vdma_publicusers_portlet_PublicUsersPortlet_INSTANCE_{instanz}_"

        eintraege: dict[str, list[str]] = {}
        seiten = gesamt = None
        seite = 1
        while seiten is None or seite <= seiten:
            warten()
            for versuch in range(1, VERSUCHE + 1):
                try:
                    r = client.post(url, data={feld + "query": "", feld + "s": "", feld + "page": str(seite)},
                                    headers={"X-Requested-With": "XMLHttpRequest"})
                    if r.status_code in (429, 503):
                        pause = float(r.headers.get("Retry-After", "60") or 60)
                        raise Fehler(f"HTTP {r.status_code}, Pause {pause:.0f} s")
                    r.raise_for_status()
                    daten = json.loads(r.json()["publicUserList"])
                    break
                except (httpx.HTTPError, Fehler, KeyError, ValueError) as exc:
                    if versuch == VERSUCHE:
                        raise Fehler(f"Seite {seite}: {exc}") from exc
                    schlafen(max(30.0, abstand_s * 6))
            if seiten is None:
                seiten, gesamt = int(daten["totalPages"]), int(daten["totalRecords"])
            for roh in daten.get("content") or []:
                e = _eintrag(roh)
                eintraege[e[0]] = e
            seite += 1

    ziel = Path(ausgabe)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    zeilen = sorted(eintraege.values(), key=lambda e: (e[1].casefold(), e[0]))
    with open(ziel, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(SPALTEN)
        w.writerows(zeilen)
    laender: dict[str, int] = {}
    for e in zeilen:
        laender[e[5] or "(leer)"] = laender.get(e[5] or "(leer)", 0) + 1
    protokoll = {
        "fassung": konfig.FASSUNG,
        "quelle": VDMA_SEITE,
        "stand_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "seiten": seiten,
        "eintraege_laut_verzeichnis": gesamt,
        "eintraege_geschrieben": len(zeilen),
        "vollstaendig": gesamt == len(zeilen),
        "ohne_website": sum(1 for e in zeilen if not e[2]),
        "laender": dict(sorted(laender.items(), key=lambda kv: -kv[1])),
        "spalten": SPALTEN,
        "sha256_csv": hashlib.sha256(ziel.read_bytes()).hexdigest(),
    }
    Path(str(ziel) + ".protokoll.json").write_text(json.dumps(protokoll, ensure_ascii=False, indent=2),
                                                     encoding="utf-8")
    return protokoll
