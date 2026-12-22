"""Auswahlrahmen aus den öffentlichen Mitgliederverzeichnissen von VDMA und Swissmem.

VDMA: https://www.vdma.eu/de/mitglieder (öffentlich, ohne Anmeldung). Die Seite lädt das
Verzeichnis seitenweise über einen Liferay-Ressourcenaufruf (getPage, 10 Einträge je Seite).

Swissmem: https://www.swissmem.ch/de/mehrwert-fuer-ihr-unternehmen/mitgliederverzeichnis.html
(öffentlich). Die Suche liefert je Anfrage höchstens 200 Einträge. Abgefragt wird je
Anfangsbuchstabe; erreicht ein Buchstabe die Grenze, wird er nach Kanton aufgeteilt.

Übernommen werden nur Firma, Website, PLZ, Ort und Land (VDMA zusätzlich die Verzeichnis-
nummer). Telefon, E-Mail, Strasse und Kurzname bleiben weg (Datensparsamkeit).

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


def _client(transport) -> httpx.Client:
    return httpx.Client(headers={"User-Agent": konfig.USER_AGENT, "From": konfig.KONTAKT},
                        transport=transport, follow_redirects=True,
                        timeout=httpx.Timeout(konfig.TIMEOUT_GESAMT_S, connect=konfig.TIMEOUT_VERBINDUNG_S))


def _robots_abstand(client: httpx.Client, robots_url: str, seite: str, abstand_s: float) -> float:
    """Prüft robots.txt nach RFC 9309 und gibt den einzuhaltenden Abstand zurück."""
    r = client.get(robots_url)
    if r.status_code >= 500 or r.status_code == 429:
        raise Fehler(f"robots.txt: HTTP {r.status_code}, Abruf nach RFC 9309 gesperrt")
    rb = robots.parse(r.text) if r.status_code == 200 else robots.fehlt()
    if not rb.erlaubt(konfig.PRODUKT, seite):
        raise Fehler(f"robots.txt sperrt {seite} für {konfig.PRODUKT}")
    verzoegerung = rb.crawl_delay(konfig.PRODUKT)
    return max(abstand_s, verzoegerung or 0.0)


def lade_vdma(ausgabe: str, abstand_s: float = konfig.ABSTAND_S,
              transport: httpx.BaseTransport | None = None, schlafen=time.sleep) -> dict:
    with _client(transport) as client:
        abstand_s = _robots_abstand(client, VDMA_ROBOTS, VDMA_SEITE, abstand_s)

        def warten():
            schlafen(abstand_s)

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

    zeilen = sorted(eintraege.values(), key=lambda e: (e[1].casefold(), e[0]))
    return _schreibe(ausgabe, SPALTEN, zeilen, land_index=5, website_index=2, kopf={
        "quelle": VDMA_SEITE,
        "seiten": seiten,
        "eintraege_laut_verzeichnis": gesamt,
        "eintraege_geschrieben": len(zeilen),
        "vollstaendig": gesamt == len(zeilen),
    })


def _schreibe(ausgabe: str, spalten: list[str], zeilen: list[list[str]], land_index: int,
              website_index: int, kopf: dict) -> dict:
    ziel = Path(ausgabe)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    with open(ziel, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(spalten)
        w.writerows(zeilen)
    laender: dict[str, int] = {}
    for e in zeilen:
        laender[e[land_index] or "(leer)"] = laender.get(e[land_index] or "(leer)", 0) + 1
    protokoll = {"fassung": konfig.FASSUNG,
                 "stand_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(), **kopf,
                 "ohne_website": sum(1 for e in zeilen if not e[website_index]),
                 "laender": dict(sorted(laender.items(), key=lambda kv: -kv[1])),
                 "spalten": spalten,
                 "sha256_csv": hashlib.sha256(ziel.read_bytes()).hexdigest()}
    Path(str(ziel) + ".protokoll.json").write_text(json.dumps(protokoll, ensure_ascii=False, indent=2),
                                                     encoding="utf-8")
    return protokoll


SWISSMEM_SEITE = "https://www.swissmem.ch/de/mehrwert-fuer-ihr-unternehmen/mitgliederverzeichnis.html"
SWISSMEM_ROBOTS = "https://www.swissmem.ch/robots.txt"
SWISSMEM_FORM = "ajaxCompanySearch"
SWISSMEM_FELD = "tx_swissmemmembers_companylist"
SWISSMEM_GRENZE = 200
SPALTEN_SWISSMEM = ["firma", "website", "plz", "ort", "land"]


def _land_ch_li(plz: str) -> str:
    """Liechtenstein nutzt Schweizer Postleitzahlen 9485 bis 9498."""
    return "LI" if plz.isdigit() and 9485 <= int(plz) <= 9498 else "CH"


def _swissmem_karten(html: str) -> list[list[str]]:
    from lxml import html as lhtml

    if not html.strip():
        return []
    karten = []
    for k in lhtml.fromstring(f"<div>{html}</div>").xpath('//*[contains(@class, "members-result-card")]'):
        name = " ".join(t for t in (_text(k.get("data-name")), _text(k.get("data-name-extension"))) if t)
        plz = _text(k.get("data-zip"))
        karten.append([name, _text(k.get("data-url")), plz, _text(k.get("data-city")), _land_ch_li(plz)])
    return karten


def lade_swissmem(ausgabe: str, abstand_s: float = konfig.ABSTAND_S,
                  transport: httpx.BaseTransport | None = None, schlafen=time.sleep) -> dict:
    from urllib.parse import urljoin

    from lxml import html as lhtml

    with _client(transport) as client:
        abstand_s = _robots_abstand(client, SWISSMEM_ROBOTS, SWISSMEM_SEITE, abstand_s)
        schlafen(abstand_s)
        r = client.get(SWISSMEM_SEITE)
        r.raise_for_status()
        formulare = lhtml.fromstring(r.text).xpath(f'//form[@id="{SWISSMEM_FORM}"]')
        if not formulare:
            raise Fehler("Suchformular des Mitgliederverzeichnisses nicht gefunden (Seitenaufbau geändert?)")
        form = formulare[0]
        url = urljoin(SWISSMEM_SEITE, form.get("action"))
        felder = [(e.get("name"), "" if e.tag == "select" else (e.get("value") or ""))
                  for e in form.xpath(".//input[@name] | .//select[@name]")]

        def optionen(name: str) -> list[str]:
            werte = form.xpath(f'.//select[@name="{SWISSMEM_FELD}[{name}]"]/option/@value')
            return [w for w in werte if w and w != "all"]

        buchstaben, kantone = optionen("letter"), optionen("canton")
        if not buchstaben or not kantone:
            raise Fehler("Auswahl für Buchstabe oder Kanton nicht gefunden")

        anfragen = 0

        def suche(buchstabe: str, kanton: str = "") -> list[list[str]]:
            nonlocal anfragen
            daten = dict(felder)
            daten.update({f"{SWISSMEM_FELD}[letter]": buchstabe, f"{SWISSMEM_FELD}[canton]": kanton,
                          f"{SWISSMEM_FELD}[search-word]": ""})
            for versuch in range(1, VERSUCHE + 1):
                schlafen(abstand_s)
                anfragen += 1
                try:
                    antwort = client.post(url, data=daten, headers={"X-Requested-With": "XMLHttpRequest"})
                    if antwort.status_code in (429, 503):
                        raise Fehler(f"HTTP {antwort.status_code}")
                    antwort.raise_for_status()
                    return _swissmem_karten(antwort.text)
                except (httpx.HTTPError, Fehler) as exc:
                    if versuch == VERSUCHE:
                        raise Fehler(f"Buchstabe {buchstabe} {kanton}: {exc}") from exc
                    schlafen(max(30.0, abstand_s * 6))
            return []

        eintraege: dict[tuple, list[str]] = {}
        aufgeteilt = []
        for b in buchstaben:
            treffer = suche(b)
            if len(treffer) >= SWISSMEM_GRENZE:
                aufgeteilt.append(b)          # gekappte Treffer behalten, Kantone ergänzen
                for k in kantone:
                    teil = suche(b, k)
                    if len(teil) >= SWISSMEM_GRENZE:
                        raise Fehler(f"Buchstabe {b}, Kanton {k}: Grenze von {SWISSMEM_GRENZE} erreicht")
                    treffer.extend(teil)
            for e in treffer:
                eintraege[tuple(e[:4])] = e

    zeilen = sorted(eintraege.values(), key=lambda e: (e[0].casefold(), e[2], e[1]))
    return _schreibe(ausgabe, SPALTEN_SWISSMEM, zeilen, land_index=4, website_index=1, kopf={
        "quelle": SWISSMEM_SEITE,
        "anfragen": anfragen,
        "grenze_je_anfrage": SWISSMEM_GRENZE,
        "nach_kanton_aufgeteilt": aufgeteilt,
        "eintraege_geschrieben": len(zeilen),
        "vollstaendig": True,
        "hinweis_vollstaendigkeit": "Das Verzeichnis nennt keine Gesamtzahl; vollständig heisst: keine Anfrage "
                                    "hat die Grenze erreicht.",
    })
