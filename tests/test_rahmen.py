import csv
import json
from urllib.parse import parse_qs

import httpx
import pytest

from agentenlesbarkeit import konfig, rahmen, ziehung

INSTANZ = "H0VO3QljCiRM"
SEITE = f'<div id="p_p_id_org_vdma_publicusers_portlet_PublicUsersPortlet_INSTANCE_{INSTANZ}_"></div>'


def _datensatz(i, firma, web, land):
    return {"id": i, "personName": "Kurzname", "companyName": firma + "  ", "name1": firma,
            "address": "Weg 1", "city": "Ort", "plz": "12345", "country": land,
            "phoneNum": "(+49 1) 2", "email": "info@beispiel.de", "webAddr": web, "logoUrl": None}


INHALT = [
    [_datensatz(1, "Alpha GmbH", "http://www.alpha.de", "Deutschland"),
     _datensatz(2, "Beta AG", "https://beta.ch/", "Schweiz")],
    [_datensatz(3, "Gamma Ges.m.b.H.", "http://www.gamma.at", "Österreich"),
     _datensatz(4, "Delta GmbH", "", "Deutschland")],
]


def _transport(anfragen, robots="User-Agent: *\nDisallow:\n", gesamt=4, fehler_einmal=False):
    zustand = {"fehler": fehler_einmal}

    def antwort(req: httpx.Request) -> httpx.Response:
        anfragen.append(req)
        assert req.headers["User-Agent"] == konfig.USER_AGENT
        assert req.headers["From"] == konfig.KONTAKT
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text=robots)
        if req.method == "GET":
            return httpx.Response(200, text=SEITE)
        assert req.url.params["p_p_resource_id"] == "getPage"
        assert INSTANZ in req.url.params["p_p_id"]
        if zustand["fehler"]:
            zustand["fehler"] = False
            return httpx.Response(503, headers={"Retry-After": "1"})
        form = parse_qs(req.content.decode())
        seite = int(form[f"_org_vdma_publicusers_portlet_PublicUsersPortlet_INSTANCE_{INSTANZ}_page"][0])
        liste = {"currentPage": seite - 1, "totalPages": len(INHALT), "totalRecords": gesamt,
                 "contentSize": 2, "content": INHALT[seite - 1]}
        return httpx.Response(200, json={"publicUserList": json.dumps(liste)})

    return httpx.MockTransport(antwort)


def test_rahmen_vdma_schreibt_nur_firmendaten(tmp_path):
    anfragen, pausen = [], []
    ziel = tmp_path / "intern" / "rahmen_vdma.csv"
    prot = rahmen.lade_vdma(str(ziel), transport=_transport(anfragen), schlafen=pausen.append)
    assert prot["vollstaendig"] and prot["eintraege_geschrieben"] == 4 and prot["seiten"] == 2
    assert prot["ohne_website"] == 1
    assert prot["laender"] == {"Deutschland": 2, "Schweiz": 1, "Österreich": 1}
    text = ziel.read_text(encoding="utf-8")
    assert "info@" not in text and "+49" not in text and "Kurzname" not in text
    zeilen = list(csv.DictReader(text.splitlines()))
    assert list(zeilen[0]) == rahmen.SPALTEN
    assert [z["firma"] for z in zeilen] == ["Alpha GmbH", "Beta AG", "Delta GmbH", "Gamma Ges.m.b.H."]
    # robots.txt, Seite, zwei Verzeichnisseiten; vor jeder Anfrage nach robots.txt der Mindestabstand
    assert [a.method for a in anfragen] == ["GET", "GET", "POST", "POST"]
    assert pausen == [konfig.ABSTAND_S] * 3
    # Die Datei passt in die Ziehung: DE und CH bleiben, Österreich und Einträge ohne Website fallen weg
    prot_z = ziehung.ziehe([str(ziel)], 1, str(tmp_path / "ziehung"))
    assert prot_z["domains"] == 2
    assert prot_z["quellen"]["rahmen_vdma"] == {"zeilen": 4, "ohne_domain": 1, "ausserhalb_de_ch": 1}


def test_rahmen_vdma_meldet_unvollstaendig_und_wiederholt(tmp_path):
    anfragen, pausen = [], []
    prot = rahmen.lade_vdma(str(tmp_path / "r.csv"), transport=_transport(anfragen, gesamt=5, fehler_einmal=True),
                            schlafen=pausen.append)
    assert not prot["vollstaendig"]
    assert [a.method for a in anfragen].count("POST") == 3          # eine Wiederholung nach 503
    assert max(pausen) >= 30


def test_rahmen_vdma_achtet_robots(tmp_path):
    with pytest.raises(rahmen.Fehler):
        rahmen.lade_vdma(str(tmp_path / "r.csv"),
                         transport=_transport([], robots="User-agent: *\nDisallow: /de/mitglieder\n"),
                         schlafen=lambda s: None)


SW_SEITE = """<html><body>
<form method="post" name="companySearch" id="ajaxCompanySearch"
      action="/de/mitgliederverzeichnis?tx_swissmemmembers_companylist%5Baction%5D=ajax&amp;type=654&amp;cHash=abc">
  <input type="hidden" name="tx_swissmemmembers_companylist[__trustedProperties]" value="tok">
  <input type="hidden" name="tx_swissmemmembers_companylist[pid-list]" value="462,5405">
  <input type="text" name="tx_swissmemmembers_companylist[search-word]" value="">
  <select name="tx_swissmemmembers_companylist[canton]"><option value=""></option><option value="all">alle</option>
    <option value="ZH">ZH</option><option value="FL">FL</option></select>
  <select name="tx_swissmemmembers_companylist[letter]"><option value=""></option><option value="all">alle</option>
    <option value="A">A</option><option value="B">B</option></select>
</form></body></html>"""


def _karte(name, url, plz, ort, ext=""):
    return (f'<div class="members-result col-6"><div class="members-result-card" data-name="{name}" '
            f'data-name-extension="{ext}" data-address="Weg 1" data-city="{ort}" data-zip="{plz}" '
            f'data-phone="+41 44 000 00 00" data-url="{url}"><h3>{name}</h3></div></div>')


def _sw_transport(anfragen, grenze_im_kanton=False):
    b_zh = [_karte(f"B{i} AG", f"https://b{i}.ch", "8000", "Zürich") for i in range(150)]
    b_fl = [_karte(f"B{i} Anstalt", f"https://b{i}.li", "9490", "Vaduz") for i in range(150, 210)]

    def antwort(req: httpx.Request) -> httpx.Response:
        anfragen.append(req)
        assert req.headers["User-Agent"] == konfig.USER_AGENT and req.headers["From"] == konfig.KONTAKT
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /\nDisallow: /typo3/\n")
        if req.method == "GET":
            return httpx.Response(200, text=SW_SEITE)
        assert req.url.path == "/de/mitgliederverzeichnis" and req.url.params["cHash"] == "abc"
        form = {k: v[0] for k, v in parse_qs(req.content.decode(), keep_blank_values=True).items()}
        assert form["tx_swissmemmembers_companylist[__trustedProperties]"] == "tok"
        b, k = form["tx_swissmemmembers_companylist[letter]"], form["tx_swissmemmembers_companylist[canton]"]
        if b == "A":
            karten = [_karte("Alpha", "https://www.alpha.ch", "8005", "Zürich", "AG"),
                      _karte("Anon", "", "3000", "Bern")]
        elif k == "":
            karten = (b_zh + b_fl)[:200]                        # Grenze des Verzeichnisses
        elif k == "ZH":
            karten = b_zh + (b_fl if grenze_im_kanton else [])
        else:
            karten = b_fl
        return httpx.Response(200, text="\n".join(karten))

    return httpx.MockTransport(antwort)


def test_rahmen_swissmem_teilt_gekappte_buchstaben_nach_kanton(tmp_path):
    anfragen = []
    ziel = tmp_path / "rahmen_swissmem.csv"
    prot = rahmen.lade_swissmem(str(ziel), transport=_sw_transport(anfragen), schlafen=lambda s: None)
    assert prot["nach_kanton_aufgeteilt"] == ["B"]
    assert prot["eintraege_geschrieben"] == 212 and prot["ohne_website"] == 1
    assert prot["laender"] == {"CH": 152, "LI": 60}
    assert prot["anfragen"] == 4                                  # A, B, B+ZH, B+FL
    text = ziel.read_text(encoding="utf-8")
    assert "+41" not in text and "Weg 1" not in text
    assert "Alpha AG,https://www.alpha.ch,8005,Zürich,CH" in text
    prot_z = ziehung.ziehe([str(ziel)], 1, str(tmp_path / "z"))
    assert prot_z["domains"] == 151                               # CH mit Website; LI liegt ausserhalb


def test_rahmen_swissmem_bricht_ab_wenn_kanton_die_grenze_erreicht(tmp_path):
    with pytest.raises(rahmen.Fehler):
        rahmen.lade_swissmem(str(tmp_path / "r.csv"), transport=_sw_transport([], grenze_im_kanton=True),
                             schlafen=lambda s: None)
