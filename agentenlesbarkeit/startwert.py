"""Startwert der Ziehung aus dem öffentlichen Zufallsdienst drand (Präregistrierung, Fassung 1.2).

Netz quicknet der League of Entropy: alle 3 Sekunden eine Runde, jede einzeln signiert.
Festgelegt ist die Runde, die zu einem Zeitpunkt nach der Veröffentlichung der Fassung fällig
ist. Startwert ist deren Zufallswert (randomness, 32 Byte hexadezimal) als ganze Zahl.

Prüfungen ohne eigene BLS-Bibliothek: Der Zufallswert muss SHA-256 der Signatur sein, und
mindestens zwei unabhängige Relays müssen dieselbe Runde liefern. Wer die Signatur selbst
prüfen will, nutzt den öffentlichen Schlüssel aus /info mit einem drand-Client.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone

import httpx

from . import konfig

QUICKNET = "52db9ba70e0cc0f6eaf7803dd07447a1f5477735fd3f661792ba94600c84e971"
GENESIS = 1692803367
PERIODE_S = 3
RELAYS = ("https://api.drand.sh", "https://drand.cloudflare.com", "https://api2.drand.sh")


class Fehler(RuntimeError):
    pass


def runde_zu(zeitpunkt: datetime) -> int:
    """Erste Runde, die zum Zeitpunkt fällig ist (Runde 1 zur Genesis)."""
    if zeitpunkt.tzinfo is None:
        raise ValueError("Zeitpunkt mit Zeitzone angeben, z. B. 2026-12-23T12:00:00+00:00")
    t = int(zeitpunkt.timestamp())
    if t < GENESIS:
        raise ValueError("Zeitpunkt liegt vor der Genesis von quicknet")
    return (t - GENESIS) // PERIODE_S + 1


def zeit_der_runde(runde: int) -> datetime:
    return datetime.fromtimestamp(GENESIS + (runde - 1) * PERIODE_S, tz=timezone.utc)


def hole(runde: int, transport: httpx.BaseTransport | None = None, mindestens: int = 2) -> dict:
    antworten = {}
    fehler = {}
    with httpx.Client(headers={"User-Agent": konfig.USER_AGENT, "From": konfig.KONTAKT},
                      transport=transport, timeout=15.0) as client:
        info = None
        for relay in RELAYS:
            try:
                if info is None:
                    i = client.get(f"{relay}/{QUICKNET}/info").json()
                    if i.get("hash") != QUICKNET or int(i["genesis_time"]) != GENESIS or int(i["period"]) != PERIODE_S:
                        raise Fehler(f"Kettenangaben weichen ab: {i}")
                    info = i
                r = client.get(f"{relay}/{QUICKNET}/public/{runde}")
                r.raise_for_status()
                d = r.json()
                if int(d["round"]) != runde:
                    raise Fehler(f"falsche Runde {d['round']}")
                if hashlib.sha256(bytes.fromhex(d["signature"])).hexdigest() != d["randomness"].lower():
                    raise Fehler("randomness ist nicht SHA-256 der Signatur")
                antworten[relay] = d["randomness"].lower()
            except (httpx.HTTPError, ValueError, KeyError, Fehler) as exc:
                fehler[relay] = str(exc)
    werte = set(antworten.values())
    if len(werte) > 1:
        raise Fehler(f"Relays liefern verschiedene Werte: {antworten}")
    if len(antworten) < mindestens:
        raise Fehler(f"nur {len(antworten)} Relay(s) erreichbar: {fehler}")
    zufall = werte.pop()
    return {
        "netz": "quicknet",
        "chain_hash": QUICKNET,
        "runde": runde,
        "faellig_utc": zeit_der_runde(runde).isoformat(),
        "randomness": zufall,
        "startwert": int(zufall, 16),
        "relays": sorted(antworten),
        "regel": "Startwert = int(randomness, 16) der festgelegten quicknet-Runde",
    }
