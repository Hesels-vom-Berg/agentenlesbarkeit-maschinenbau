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
