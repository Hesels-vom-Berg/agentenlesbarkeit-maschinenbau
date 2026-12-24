"""Kommandozeile: python -m agentenlesbarkeit <befehl> ...

  rahmen-vdma   öffentliches VDMA-Mitgliederverzeichnis als Rahmen-CSV laden (intern)
  rahmen-swissmem  öffentliches Swissmem-Mitgliederverzeichnis als Rahmen-CSV laden (intern)
  arbeitsblatt  Sichtungsliste als Excel mit klickbaren Domains und Auswahllisten
  ziehung       Verzeichnisse vereinigen; ohne Startwert nur Hash, mit Startwert ordnen
  startwert     Startwert aus der festgelegten drand-Runde (quicknet) holen und prüfen
  sichtung      Stand der Sichtung, Schichtanteile, Stichprobenliste
  zugang        robots.txt und Startseite abrufen (Vollerhebung oder Stichprobe)
  wiederholung  Abweisungen nach 24 Stunden einmal wiederholen
  merkmale-a    Merkmale A1 bis A5 aus gespeicherten Läufen berechnen
  schluessel    Ed25519-Schlüssel für Web Bot Auth erzeugen (explorativer Arm)
  signatur-test eine signierte Anfrage an den Prüf-Endpunkt von Cloudflare senden
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

from . import arbeitsblatt, konfig, merkmale_a, rahmen, signatur, startwert, ziehung, zugang
from .abruf import Abrufer, Renderer
from .drossel import Drossel
from .speicher import Speicher


def _host(wert: str) -> str:
    wert = wert.strip()
    if not wert:
        return ""
    if "://" not in wert:
        wert = "http://" + wert
    return (urlsplit(wert).hostname or "").strip(".").lower()


def _domains(datei: str) -> list[str]:
    """Hosts zum Abruf. Bevorzugt die Spalte host (mit www., wie im Verzeichnis), sonst domain."""
    text = Path(datei).read_text(encoding="utf-8-sig")
    if datei.endswith(".csv"):
        import csv
        zeilen = list(csv.DictReader(text.splitlines()))
        roh = [z.get("host") or z.get("domain", "") for z in zeilen]
    else:
        roh = [z.split("#", 1)[0] for z in text.splitlines()]
    gesehen, liste = set(), []
    for r in roh:
        h = _host(r)
        schluessel = ziehung.normalisiere_domain(h) if h else ""
        if schluessel and schluessel not in gesehen:
            gesehen.add(schluessel)
            liste.append(h)
    return liste


async def _zugang(args, domains: list[str], versuch: int) -> None:
    speicher = Speicher(args.aus)
    drossel = Drossel()
    clients = {c.strip() for c in args.client.split(",")}
    if "roh_signiert" in clients:
        if clients != {"roh_signiert"} or not args.schluessel:
            raise SystemExit("roh_signiert läuft allein und braucht --schluessel (explorativer Arm)")
        async with Abrufer(speicher, drossel, args.netz,
                           signatur_schluessel=signatur.lade(args.schluessel)) as abrufer:
            await zugang.lauf(domains, abrufer, None, args.modus, args.parallel, versuch)
        return
    async with Abrufer(speicher, drossel, args.netz) as abrufer:
        if "chromium" in args.client:
            async with Renderer(speicher, drossel, args.netz, abrufer) as renderer:
                await zugang.lauf(domains, abrufer, renderer, args.modus, args.parallel, versuch)
        else:
            await zugang.lauf(domains, abrufer, None, args.modus, args.parallel, versuch)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="agentenlesbarkeit", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--version", action="version", version=f"Fassung {konfig.FASSUNG}")
    u = p.add_subparsers(dest="befehl", required=True)

    r = u.add_parser("rahmen-vdma", help="VDMA-Mitgliederverzeichnis als Rahmen-CSV laden")
    r.add_argument("--aus", default="intern/rahmen_vdma.csv", help="CSV (intern, nicht veröffentlichen)")
    rs = u.add_parser("rahmen-swissmem", help="Swissmem-Mitgliederverzeichnis als Rahmen-CSV laden")
    rs.add_argument("--aus", default="intern/rahmen_swissmem.csv", help="CSV (intern, nicht veröffentlichen)")

    z = u.add_parser("ziehung", help="Verzeichnisse vereinigen und ordnen")
    z.add_argument("--rahmen", nargs="+", required=True, help="CSV-Dateien der Verzeichnisse")
    zs = z.add_mutually_exclusive_group()
    zs.add_argument("--startwert", type=int, help="Startwert als ganze Zahl")
    zs.add_argument("--startwert-datei", help="JSON aus dem Befehl startwert")
    z.add_argument("--aus", required=True, help="Ausgabeverzeichnis (intern, nicht veröffentlichen)")

    sw = u.add_parser("startwert", help="Startwert aus drand quicknet holen")
    swz = sw.add_mutually_exclusive_group(required=True)
    swz.add_argument("--zeit", help="festgelegter Zeitpunkt mit Zeitzone, z. B. 2026-12-23T12:00:00+00:00")
    swz.add_argument("--runde", type=int, help="festgelegte Runde")
    sw.add_argument("--aus", help="JSON-Datei für Startwert und Nachweis")

    ab = u.add_parser("arbeitsblatt", help="Sichtungsliste als Excel-Arbeitsblatt mit klickbaren Domains")
    ab.add_argument("--liste", required=True, help="sichtungsliste.csv aus der Ziehung")
    ab.add_argument("--aus", required=True, help="Excel-Datei, z. B. intern/ziehung/sichtung.xlsx")
    ab.add_argument("--bis-rang", type=int, help="nur bis zu diesem Rang (z. B. 50 für die Doppelsichtung)")

    s = u.add_parser("sichtung", help="Stand der Sichtung")
    s.add_argument("--liste", required=True, help="ausgefüllte Sichtungsliste (.xlsx oder .csv)")
    s.add_argument("--stichprobe", help="Ausgabe der Stichprobenliste, sobald alle Schichten voll sind")

    for name, hilfe in (("zugang", "robots.txt und Startseite abrufen"),
                        ("wiederholung", "Abweisungen nach 24 Stunden wiederholen")):
        g = u.add_parser(name, help=hilfe)
        g.add_argument("--domains", required=(name == "zugang"), help="Textdatei oder CSV mit Spalte domain")
        g.add_argument("--aus", required=True, help="Laufverzeichnis (WARC und Index)")
        g.add_argument("--netz", required=True, choices=["rechenzentrum", "geschaeftsanschluss"])
        g.add_argument("--client", default="roh", help="roh, chromium oder roh,chromium")
        g.add_argument("--modus", default="vollerhebung", choices=["vollerhebung", "stichprobe"])
        g.add_argument("--parallel", type=int, default=20, help="gleichzeitige Domains (Hosts)")
        g.add_argument("--schluessel", help="privat.pem, nur für --client roh_signiert")

    k = u.add_parser("schluessel", help="Ed25519-Schlüssel für Web Bot Auth erzeugen")
    k.add_argument("--aus", required=True, help="Verzeichnis, z. B. intern/signatur (nie veröffentlichen)")

    t = u.add_parser("signatur-test", help="signierte Anfrage an einen Prüf-Endpunkt senden")
    t.add_argument("--schluessel", required=True, help="privat.pem")
    t.add_argument("--url", default="https://crawltest.com/cdn-cgi/web-bot-auth")

    m = u.add_parser("merkmale-a", help="Merkmale A1 bis A5 berechnen")
    m.add_argument("--lauf", nargs="+", required=True, help="ein oder mehrere Laufverzeichnisse")
    m.add_argument("--aus", required=True, help="CSV-Datei")
    m.add_argument("--primaer-netz", default="rechenzentrum")

    args = p.parse_args(argv)

    if args.befehl == "rahmen-vdma":
        print("Lade das VDMA-Verzeichnis, eine Anfrage je "
              f"{konfig.ABSTAND_S:.0f} s (rund eine halbe Stunde) ...", file=sys.stderr)
        prot = rahmen.lade_vdma(args.aus)
        print(json.dumps(prot, ensure_ascii=False, indent=2))
        if not prot["vollstaendig"]:
            print("Achtung: Zahl der Einträge weicht vom Verzeichnis ab", file=sys.stderr)
            return 1
    elif args.befehl == "rahmen-swissmem":
        print("Lade das Swissmem-Verzeichnis je Anfangsbuchstabe, eine Anfrage je "
              f"{konfig.ABSTAND_S:.0f} s (rund fünf Minuten) ...", file=sys.stderr)
        print(json.dumps(rahmen.lade_swissmem(args.aus), ensure_ascii=False, indent=2))
    elif args.befehl == "ziehung":
        wert = args.startwert
        if args.startwert_datei:
            wert = int(json.loads(Path(args.startwert_datei).read_text(encoding="utf-8"))["startwert"])
        if wert is None:
            prot = ziehung.rahmen_hash(args.rahmen)
            Path(args.aus).mkdir(parents=True, exist_ok=True)
            (Path(args.aus) / "rahmenprotokoll.json").write_text(
                json.dumps(prot, ensure_ascii=False, indent=2), encoding="utf-8")
        else:
            prot = ziehung.ziehe(args.rahmen, wert, args.aus)
        print(json.dumps(prot, ensure_ascii=False, indent=2))
    elif args.befehl == "startwert":
        from datetime import datetime, timezone
        runde = args.runde or startwert.runde_zu(datetime.fromisoformat(args.zeit))
        faellig = startwert.zeit_der_runde(runde)
        if faellig > datetime.now(timezone.utc):
            print(json.dumps({"runde": runde, "faellig_utc": faellig.isoformat(), "status": "noch nicht fällig"},
                             ensure_ascii=False, indent=2))
            return 0
        erg = startwert.hole(runde)
        if args.aus:
            Path(args.aus).parent.mkdir(parents=True, exist_ok=True)
            Path(args.aus).write_text(json.dumps(erg, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(erg, ensure_ascii=False, indent=2))
    elif args.befehl == "arbeitsblatt":
        n = arbeitsblatt.schreibe(args.liste, args.aus, args.bis_rang)
        print(f"{n} Zeilen nach {args.aus}")
    elif args.befehl == "sichtung":
        print(json.dumps(ziehung.stand(args.liste, args.stichprobe), ensure_ascii=False, indent=2))
    elif args.befehl == "zugang":
        domains = _domains(args.domains)
        print(f"{len(domains)} Domains, Netz {args.netz}, Client {args.client}, Modus {args.modus}",
              file=sys.stderr)
        asyncio.run(_zugang(args, domains, versuch=1))
    elif args.befehl == "wiederholung":
        eintraege = Speicher(args.aus).eintraege()
        faellig: set[str] = set()
        for c in args.client.split(","):
            faellig |= set(zugang.faellige_wiederholungen(
                [e for e in eintraege if e.get("netz") == args.netz], c.strip()))
        print(f"{len(faellig)} Domains zur Wiederholung", file=sys.stderr)
        if faellig:
            asyncio.run(_zugang(args, sorted(faellig), versuch=2))
    elif args.befehl == "schluessel":
        werte = signatur.erzeuge(args.aus)
        print(f"keyid (JWK-Thumbprint): {werte['keyid']}")
        print(f"Öffentlicher Schlüssel: {json.dumps(werte['oeffentlich'])}")
        print(f"\nPrivater Schlüssel (nur für dich lesbar): {werte['privat_pem']}")
        print(f"Inhalt für das Pages-Secret WEB_BOT_AUTH_JWK: {werte['privat_jwk']}")
        print("Übertragen ohne Bildschirmausgabe, z. B.:")
        print(f"  npx wrangler pages secret put WEB_BOT_AUTH_JWK --project-name <Pages-Projekt> < {werte['privat_jwk']}")
        print("oder im Dashboard: Datei öffnen, Inhalt als Secret einfügen. Beide Dateien nie weitergeben.")
    elif args.befehl == "signatur-test":
        import httpx
        kopf = {"User-Agent": konfig.USER_AGENT, "From": konfig.KONTAKT,
                **signatur.signiere(args.url, signatur.lade(args.schluessel))}
        r = httpx.get(args.url, headers=kopf, timeout=20)
        print(f"{r.status_code} {r.reason_phrase}")
        print(r.text[:500])
    elif args.befehl == "merkmale-a":
        n = merkmale_a.berechne(args.lauf, args.aus, args.primaer_netz)
        print(f"{n} Domains -> {args.aus}", file=sys.stderr)
    return 0
