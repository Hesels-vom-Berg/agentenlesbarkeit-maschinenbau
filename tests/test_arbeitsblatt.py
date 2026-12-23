import csv

import pytest

from agentenlesbarkeit import arbeitsblatt, cli, ziehung

openpyxl = pytest.importorskip("openpyxl")


def _liste(tmp_path):
    p = tmp_path / "sichtungsliste.csv"
    with open(p, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(arbeitsblatt.SPALTEN)
        w.writerow([2, "b.ch", "www.b.ch", "rahmen_swissmem", "CH", "B AG", "", "", "", ""])
        w.writerow([1, "a.de", "a.de", "rahmen_vdma", "DE", "A GmbH", "", "", "", ""])
        w.writerow([3, "k.com", "www.k.com", "rahmen_vdma;rahmen_swissmem", "DE+CH", "K", "", "", "", ""])
    return p


def test_arbeitsblatt_links_auswahl_und_rueckweg(tmp_path):
    xlsx = tmp_path / "sichtung.xlsx"
    assert arbeitsblatt.schreibe(str(_liste(tmp_path)), str(xlsx)) == 3
    wb = openpyxl.load_workbook(xlsx)
    ws = wb["Sichtung"]
    assert [c.value for c in ws[1]] == arbeitsblatt.SPALTEN + ["pruefung"]
    assert ws["A2"].value == 1 and ws["B2"].value == "a.de"            # nach Rang geordnet
    assert ws["B3"].hyperlink.target == "https://www.b.ch"
    assert ws["K4"].value.startswith("=IF(")
    listen = {str(dv.sqref): dv.formula1 for dv in ws.data_validations.dataValidation}
    assert listen["G2:G4"] == '"serie,produkt,projekt"' and listen["E2:E4"] == '"DE,CH,DE+CH"'
    assert "Anleitung" in wb.sheetnames
    # ausfüllen wie in Excel und Stand lesen
    ws["G2"], ws["I3"], ws["G4"], ws["E4"] = "serie", "branchenfremd", "projekt", "CH"
    wb.save(xlsx)
    erg = ziehung.stand(str(xlsx))
    assert erg["gesichtet_geeignet"]["serie/DE"] == 1 and erg["gesichtet_geeignet"]["projekt/CH"] == 1
    assert erg["ausgeschlossen"] == {"branchenfremd": 1}


def test_arbeitsblatt_bis_rang_und_cli(tmp_path, capsys):
    xlsx = tmp_path / "leonard.xlsx"
    assert cli.main(["arbeitsblatt", "--liste", str(_liste(tmp_path)), "--aus", str(xlsx), "--bis-rang", "2"]) == 0
    assert "2 Zeilen" in capsys.readouterr().out
    assert openpyxl.load_workbook(xlsx)["Sichtung"].max_row == 3


def test_offenes_de_ch_im_arbeitsblatt(tmp_path):
    xlsx = tmp_path / "s.xlsx"
    arbeitsblatt.schreibe(str(_liste(tmp_path)), str(xlsx))
    wb = openpyxl.load_workbook(xlsx)
    ws = wb["Sichtung"]
    ws["G2"], ws["I3"], ws["G4"] = "serie", "holding", "produkt"
    wb.save(xlsx)
    with pytest.raises(SystemExit, match="Impressum"):
        ziehung.stand(str(xlsx))
