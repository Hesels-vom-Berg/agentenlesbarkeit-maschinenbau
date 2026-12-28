"""Arbeitsblatt für die Sichtung: die Sichtungsliste als Excel-Datei mit klickbaren Domains.

- Spalte domain verlinkt auf https://<host>, ein Klick öffnet die Website.
- Auswahllisten für geschaeftsmodell, ausschluss, land und groesse.
- Spalte pruefung meldet Zeilen mit Geschäftsmodell und Ausschluss zugleich und offene DE+CH.
- Blatt "Anleitung" mit erlaubten Werten und einer Beispielzeile.

`sichtung` liest das ausgefüllte Blatt "Sichtung" direkt (lies_sichtungsliste).
"""

from __future__ import annotations

import csv
from pathlib import Path

SPALTEN = ["rang", "domain", "host", "quellen", "land", "name", "geschaeftsmodell", "groesse", "ausschluss", "notiz"]
WERTE = {
    "geschaeftsmodell": ["serie", "produkt", "projekt"],
    "ausschluss": ["branchenfremd", "haendler", "holding", "nicht_erreichbar", "auf_wunsch"],
    "land": ["DE", "CH", "DE+CH"],
    "groesse": ["klein", "mittel", "gross", "unbekannt"],
}
BLATT = "Sichtung"


def _buchstabe(spalte: str) -> str:
    from openpyxl.utils import get_column_letter
    return get_column_letter(SPALTEN.index(spalte) + 1)


def schreibe(csv_pfad: str, xlsx_pfad: str, bis_rang: int | None = None) -> int:
    from openpyxl import Workbook
    from openpyxl.formatting.rule import FormulaRule
    from openpyxl.styles import Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    with open(csv_pfad, encoding="utf-8-sig", newline="") as f:
        zeilen = [z for z in csv.DictReader(f) if bis_rang is None or int(z["rang"]) <= bis_rang]
    zeilen.sort(key=lambda z: int(z["rang"]))

    schrift, fett = Font(name="Arial", size=10), Font(name="Arial", size=10, bold=True)
    link = Font(name="Arial", size=10, color="0563C1", underline="single")
    eingabe = PatternFill("solid", fgColor="FFF2CC")
    wb = Workbook()
    ws = wb.active
    ws.title = BLATT
    ws.append(SPALTEN + ["pruefung"])
    for zelle in ws[1]:
        zelle.font = fett
    g, i, e = _buchstabe("geschaeftsmodell"), _buchstabe("ausschluss"), _buchstabe("land")
    for n, z in enumerate(zeilen, start=2):
        ws.append([int(z["rang"])] + [z.get(s, "") or "" for s in SPALTEN[1:]] + [
            f'=IF(AND({g}{n}<>"",{i}{n}<>""),"beides eingetragen",'
            f'IF(AND({e}{n}="DE+CH",{g}{n}<>""),"Land eintragen",""))'])
        for zelle in ws[n]:
            zelle.font = schrift
        d = ws.cell(row=n, column=SPALTEN.index("domain") + 1)
        d.hyperlink = "https://" + (z.get("host") or z["domain"])
        d.font = link
        for s in ("geschaeftsmodell", "groesse", "ausschluss", "notiz"):
            ws.cell(row=n, column=SPALTEN.index(s) + 1).fill = eingabe
        if z.get("land") == "DE+CH":
            ws.cell(row=n, column=SPALTEN.index("land") + 1).fill = eingabe
    letzte = len(zeilen) + 1
    for s, werte in WERTE.items():
        dv = DataValidation(type="list", formula1='"' + ",".join(werte) + '"', allow_blank=True,
                            showErrorMessage=True, errorTitle="Wert nicht erlaubt",
                            error="Erlaubt: " + ", ".join(werte))
        dv.add(f"{_buchstabe(s)}2:{_buchstabe(s)}{letzte}")
        ws.add_data_validation(dv)
    p = chr(ord("A") + len(SPALTEN))
    ws.conditional_formatting.add(f"{p}2:{p}{letzte}", FormulaRule(
        formula=[f'{p}2<>""'], font=Font(name="Arial", color="C00000", bold=True)))
    for s, breite in {"rang": 7, "domain": 30, "host": 30, "quellen": 26, "land": 8, "name": 40,
                      "geschaeftsmodell": 17, "groesse": 11, "ausschluss": 17, "notiz": 36}.items():
        ws.column_dimensions[_buchstabe(s)].width = breite
    ws.column_dimensions[p].width = 18
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = f"A1:{p}{letzte}"

    a = wb.create_sheet("Anleitung")
    text = [
        ("Sichtung: Agentenlesbarkeit im Maschinenbau 2027", fett),
        ("Gelb = Eingabe. Je Zeile entweder ein Geschäftsmodell oder ein Ausschluss, nie beides, nie keins.", schrift),
        ("Gesichtet wird nach Rang, bis alle sechs Zellen voll sind (je Geschäftsmodell 70 DE, 30 CH).", schrift),
        ("Ein Klick auf die Domain öffnet die Website. Sortieren und Filtern sind erlaubt, Zeilen löschen nicht.", schrift),
        ("Spalte land nur bei DE+CH ändern: DE oder CH nach dem Impressum. groesse erst für die 300 Stichprobenplätze.", schrift),
        ("Spalte pruefung zeigt Fehler in der Zeile an. Regeln: Sichtungshilfe (Claude Doc).", schrift),
    ]
    for zeile, (t, f) in enumerate(text, start=1):
        a.cell(row=zeile, column=1, value=t).font = f
    a.cell(row=8, column=1, value="Spalte").font = fett
    a.cell(row=8, column=2, value="Erlaubte Werte").font = fett
    for zeile, (s, werte) in enumerate(WERTE.items(), start=9):
        a.cell(row=zeile, column=1, value=s).font = schrift
        a.cell(row=zeile, column=2, value=", ".join(werte)).font = schrift
    a.cell(row=14, column=1, value="Beispielzeile (nur zur Anschauung, nicht in der Liste)").font = fett
    for spalte, wert in enumerate(SPALTEN, start=1):
        a.cell(row=15, column=spalte, value=wert).font = fett
    beispiel = [0, "beispiel.de", "www.beispiel.de", "rahmen_vdma", "DE", "Beispiel Antriebe GmbH",
                "serie", "", "", "Zweifel: serie/produkt"]
    for spalte, wert in enumerate(beispiel, start=1):
        a.cell(row=16, column=spalte, value=wert).font = schrift
    a.column_dimensions["A"].width = 18
    a.column_dimensions["B"].width = 60
    wb.calculation.fullCalcOnLoad = True
    Path(xlsx_pfad).parent.mkdir(parents=True, exist_ok=True)
    wb.save(xlsx_pfad)
    return len(zeilen)


def lies(pfad: str) -> list[dict]:
    """Liest das Blatt "Sichtung" als Liste von Zeilen (Werte als Text, leer = "")."""
    from openpyxl import load_workbook

    wb = load_workbook(pfad, read_only=True, data_only=True)
    ws = wb[BLATT] if BLATT in wb.sheetnames else wb.active
    zeilen = ws.iter_rows(values_only=True)
    kopf = [str(k).strip() if k is not None else "" for k in next(zeilen)]
    erg = []
    for werte in zeilen:
        if werte is None or all(v is None for v in werte):
            continue
        z = {k: ("" if v is None else str(v).strip()) for k, v in zip(kopf, werte) if k}
        if z.get("rang", "").endswith(".0"):
            z["rang"] = z["rang"][:-2]
        erg.append(z)
    wb.close()
    return erg
