import csv

import pytest

from agentenlesbarkeit import ziehung


def _csv(pfad, kopf, zeilen):
    with open(pfad, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(kopf)
        w.writerows(zeilen)
    return str(pfad)


def test_normalisierung():
    n = ziehung.normalisiere_domain
    assert n("https://www.Beispiel.de/de/produkte") == "beispiel.de"
    assert n("beispiel.ch") == "beispiel.ch"
    assert n("www.müller-pumpen.de") == "müller-pumpen.de"
    assert n("") == "" and n("keine domain") == ""
    assert n("http://www..beispiel.it") == ""            # ungültig, zählt als ohne Domain
    assert n("https://www.grouperecomatic .ch") == ""


def test_ziehung_dedupliziert_filtert_und_ist_reproduzierbar(tmp_path):
    vdma = _csv(tmp_path / "vdma.csv", ["Firma", "Website", "Land"],
                [["A", "https://www.a.de", "Deutschland"], ["B", "b.de", "DE"],
                 ["C", "c.it", "Italien"], ["D", "", "DE"], ["S", "s.ch", "Schweiz"]])
    swissmem = _csv(tmp_path / "swissmem.csv", ["name", "url", "country"],
                    [["S", "www.s.ch", "CH"], ["T", "t.ch", "Switzerland"]])
    p1 = ziehung.ziehe([vdma, swissmem], 20261104, str(tmp_path / "z1"))
    p2 = ziehung.ziehe([vdma, swissmem], 20261104, str(tmp_path / "z2"))
    assert p1["domains"] == 4                         # a.de, b.de, s.ch, t.ch
    assert p1["sha256_domainliste"] == p2["sha256_domainliste"]
    assert p1["quellen"]["vdma"] == {"zeilen": 5, "ohne_domain": 1, "ausserhalb_de_ch": 1}
    l1 = (tmp_path / "z1" / "sichtungsliste.csv").read_text(encoding="utf-8")
    l2 = (tmp_path / "z2" / "sichtungsliste.csv").read_text(encoding="utf-8")
    assert l1 == l2
    zeilen = list(csv.DictReader(l1.splitlines()))
    s = [z for z in zeilen if z["domain"] == "s.ch"][0]
    assert s["quellen"] == "swissmem+vdma" and s["land"] == "CH"
    a = [z for z in zeilen if z["domain"] == "a.de"][0]
    assert a["host"] == "www.a.de"                   # Abruf mit dem Host aus dem Verzeichnis
    assert ziehung.domain_hash(["b.de", "a.de"]) == ziehung.domain_hash(["a.de", "b.de"])


def test_sichtung_quoten_nach_geschaeftsmodell_und_land(tmp_path, monkeypatch):
    monkeypatch.setattr(ziehung, "QUOTE_LAND", {"DE": 2, "CH": 1})
    kopf = ["rang", "domain", "quellen", "land", "name", "geschaeftsmodell", "groesse", "ausschluss", "notiz"]
    daten = [("serie", "DE"), ("serie", "DE"), ("", "DE", "branchenfremd"), ("serie", "DE"), ("serie", "CH"),
             ("produkt", "DE"), ("produkt", "CH"), ("projekt", "DE"), ("produkt", "DE"), ("projekt", "DE"),
             ("projekt", "CH"), ("serie", "CH")]
    zeilen = []
    for i, d in enumerate(daten, 1):
        gm, land, aus = (d + ("",))[:3]
        zeilen.append([i, f"d{i}.de", "v", land, "", gm, "", aus, ""])
    liste = _csv(tmp_path / "s.csv", kopf, zeilen)
    erg = ziehung.stand(liste, str(tmp_path / "stichprobe.csv"))
    assert erg["voll"] and erg["stopp_rang"] == 11          # letzte Zelle projekt/CH bei Rang 11
    assert erg["plaetze"] == {"serie/DE": 2, "serie/CH": 1, "produkt/DE": 2, "produkt/CH": 1,
                              "projekt/DE": 2, "projekt/CH": 1}
    assert erg["gesichtet_geeignet"]["serie/DE"] == 3 and erg["ausgeschlossen"] == {"branchenfremd": 1}
    assert abs(sum(erg["zellanteile"].values()) - 1) < 1e-9
    # Gewicht = Anteil im Rahmen / Anteil in der Stichprobe; serie/DE: (3/10) / (2/9)
    assert abs(erg["gewichte"]["serie/DE"] - (3 / 10) / (2 / 9)) < 1e-9
    stichprobe = list(csv.DictReader(open(tmp_path / "stichprobe.csv", encoding="utf-8")))
    assert len(stichprobe) == 9
    assert [z["domain"] for z in stichprobe if z["schicht"] == "serie" and z["land"] == "DE"] == ["d1.de", "d2.de"]
    gewicht = sum(float(z["gewicht"]) for z in stichprobe)
    assert abs(gewicht - 9) < 1e-9                         # Gewichte summieren sich zum Stichprobenumfang


def test_sichtung_lehnt_unbekanntes_land_ab(tmp_path):
    liste = _csv(tmp_path / "s.csv", ["rang", "domain", "land", "geschaeftsmodell", "ausschluss"],
                 [[1, "a.li", "LI", "serie", ""]])
    with pytest.raises(SystemExit):
        ziehung.stand(liste)


def test_rahmen_hash_ohne_startwert(tmp_path):
    vdma = _csv(tmp_path / "vdma.csv", ["firma", "website", "land"],
                [["A", "https://www.a.de", "Deutschland"], ["S", "s.ch", "Schweiz"]])
    sw = _csv(tmp_path / "swissmem.csv", ["firma", "website", "land"], [["S", "www.s.ch", "CH"], ["T", "t.ch", "CH"]])
    h = ziehung.rahmen_hash([vdma, sw])
    assert h["domains"] == 3 and h["domains_je_land"] == {"DE": 1, "CH": 2}
    # Konzern mit Einträgen in beiden Ländern: Land offen, beim Sichten nach Impressum
    beide = _csv(tmp_path / "beide.csv", ["firma", "website", "land"],
                 [["K GmbH", "k.com", "Deutschland"], ["K AG", "www.k.com", "Schweiz"]])
    assert ziehung.rahmen_hash([beide])["domains_je_land"] == {"DE+CH": 1}
    liste = _csv(tmp_path / "s.csv", ["rang", "domain", "land", "geschaeftsmodell", "ausschluss"],
                 [[1, "k.com", "DE+CH", "serie", ""]])
    with pytest.raises(SystemExit, match="Impressum"):
        ziehung.stand(liste)
    assert h["domains_in_mehreren_quellen"] == 1
    z = ziehung.ziehe([vdma, sw], 7, str(tmp_path / "z"))
    assert z["sha256_domainliste"] == h["sha256_domainliste"]


def test_sichtung_liest_excel_csv(tmp_path):
    """Excel (deutsch) speichert CSV UTF-8 mit BOM und Semikolon."""
    p = tmp_path / "s.csv"
    p.write_text("\ufeffrang;domain;land;geschaeftsmodell;ausschluss\n1;a.de;DE;serie;\n2;b.ch;CH;;branchenfremd\n",
                 encoding="utf-8")
    erg = ziehung.stand(str(p))
    assert erg["gesichtet_geeignet"]["serie/DE"] == 1 and erg["ausgeschlossen"] == {"branchenfremd": 1}
