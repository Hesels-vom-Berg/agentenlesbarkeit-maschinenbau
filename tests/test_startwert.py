import hashlib
import json
from datetime import datetime, timezone

import httpx
import pytest

from agentenlesbarkeit import cli, startwert

SIGNATUR = "a" * 96


def _transport(abweichend=False, kaputt=False, nur_eins=False):
    def antwort(req: httpx.Request) -> httpx.Response:
        if nur_eins and req.url.host != "api.drand.sh":
            return httpx.Response(503)
        if req.url.path.endswith("/info"):
            return httpx.Response(200, json={"hash": startwert.QUICKNET, "genesis_time": startwert.GENESIS,
                                             "period": 3})
        runde = int(req.url.path.rsplit("/", 1)[1])
        zufall = hashlib.sha256(bytes.fromhex(SIGNATUR)).hexdigest()
        if kaputt:
            zufall = "0" * 64
        if abweichend and req.url.host == "drand.cloudflare.com":
            sig = "b" * 96
            return httpx.Response(200, json={"round": runde, "signature": sig,
                                             "randomness": hashlib.sha256(bytes.fromhex(sig)).hexdigest()})
        return httpx.Response(200, json={"round": runde, "signature": SIGNATUR, "randomness": zufall})
    return httpx.MockTransport(antwort)


def test_runde_wie_drand_bibliothek():
    # Vergleichswert aus der Dokumentation des Ruby-Clients drand: 2026-04-20T00:00Z -> 27946612
    assert startwert.runde_zu(datetime(2026, 4, 20, tzinfo=timezone.utc)) == 27946612
    assert startwert.zeit_der_runde(27946612) == datetime(2026, 4, 20, tzinfo=timezone.utc)
    with pytest.raises(ValueError):
        startwert.runde_zu(datetime(2026, 4, 20))


def test_startwert_aus_zwei_relays():
    erg = startwert.hole(1000, transport=_transport())
    assert erg["startwert"] == int(hashlib.sha256(bytes.fromhex(SIGNATUR)).hexdigest(), 16)
    assert len(erg["relays"]) == 3


@pytest.mark.parametrize("art", ["abweichend", "kaputt", "nur_eins"])
def test_startwert_prueft(art):
    with pytest.raises(startwert.Fehler):
        startwert.hole(1000, transport=_transport(**{art: True}))


def test_cli_hash_ohne_startwert(tmp_path, capsys):
    rahmen = tmp_path / "rahmen_vdma.csv"
    rahmen.write_text("firma,website,land\nA,a.de,Deutschland\nB,b.ch,Schweiz\n", encoding="utf-8")
    assert cli.main(["ziehung", "--rahmen", str(rahmen), "--aus", str(tmp_path / "z")]) == 0
    prot = json.loads(capsys.readouterr().out)
    assert prot["domains"] == 2 and "startwert" not in prot
    assert (tmp_path / "z" / "rahmenprotokoll.json").exists()
    assert not (tmp_path / "z" / "sichtungsliste.csv").exists()
