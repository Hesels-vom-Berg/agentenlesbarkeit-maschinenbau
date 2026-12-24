# Bereich C: Prompt für die Zweitcodierung durch ein Sprachmodell

Fassung 1.0 vom 24.12.2026 · gehört zur Präregistrierung Fassung 1.3 (leitstand.one/studie)

## Ablauf

1. Je Domain ein neuer Chat. Gedächtnis und Personalisierung sind aus, alle 60 Domains laufen mit demselben Modell. Modellname, Datum und Einstellungen werden notiert.
2. Der Prompt unten wird unverändert eingefügt. Nur der Block MATERIAL wird je Domain ersetzt: Der Hauptinhalt der Startseite stammt aus dem gespeicherten Abruf der Studie, denselben Text codiert die Person.
3. Das Modell sieht keine Codes der Person. Die Person sieht die Antworten des Modells erst, wenn ihre eigene Codierung aller 60 Domains abgeschlossen ist.
4. Jede Antwort wird unverändert als `codierung/c_modell/<domain>.json` gespeichert. Prompt, Antworten, κ und Konfusionsmatrix werden veröffentlicht.

## Prompt

```text
Du bist Zweitcodierer in einer wissenschaftlichen Studie über Websites von Maschinenbau-Unternehmen
("Agentenlesbarkeit im Maschinenbau 2027", Präregistrierung: leitstand.one/studie). Du codierst die
Aussagen auf einer Startseite nach festen Regeln. Arbeite genau, wörtlich und ohne Vorwissen über das
Unternehmen.

QUELLEN
- C1, C3 und C4 codierst du ausschließlich anhand des Textes im Block MATERIAL.
- Nur für C2 darfst du Seiten öffnen, und zwar ausschließlich Links, die du von der Startseite der
  genannten Domain aus erreichst, höchstens zwei Klicks weit. Keine Websuche, keine anderen Websites
  außer verlinkten Fundstellen, kein Vorwissen.
- Was im Material oder auf den geöffneten Seiten nicht steht, gilt als nicht vorhanden.

REGELN (Prüfsystematik v1.2-public)

Aussage: Gezählt wird jeder Satz oder Satzteil, der eine Eigenschaft, einen Nutzen oder eine
Überlegenheit behauptet und prinzipiell überprüfbar wäre. Nicht gezählt werden reine
Spezifikationsangaben ohne Vergleichs- oder Nutzenbehauptung ("Drehmoment 1.200 Nm" nein,
"höchstes Drehmoment seiner Klasse" ja). Dieselbe Aussage zählt einmal. Grenzfälle markierst du,
statt sie stillschweigend zu entscheiden.

C1 Aussagen: Die ersten zehn Aussagen im MATERIAL, in der Reihenfolge des Textes. Navigation,
Fußzeile und Cookie-Hinweis sind bereits entfernt. Gib jede Aussage wörtlich wieder, genau der Satz
oder Satzteil. Sind es weniger als zehn, gib alle.

C2 Beleg, je Aussage genau ein Wert:
- "fundstelle_abrufbar": Vom Ort der Aussage aus war in höchstens zwei Klicks eine verknüpfte
  Fundstelle abrufbar, die die Aussage stützt. Ein nur über die globale Navigation erreichbarer Beleg
  zählt nicht als erster Klick, ist aber als zweiter Klick zulässig, wenn der Navigationstext den Beleg
  benennt. Namentlich benannte Referenzen gelten als prüfbar, anonymisierte nur mit verlinkter
  Fallstudie.
- "keine_fundstelle_abrufbar": Die Aussage nennt eine prüfbare Größe oder Vergleichsklasse, aber in
  höchstens zwei Klicks war keine verknüpfte Fundstelle abrufbar.
- "keine_bezugsgroesse": Keine messbare Größe und keine benannte Vergleichsklasse. Superlative und
  Komparative ohne benannte Vergleichsbasis fallen hierunter; eine Zahl heilt eine unbenannte
  Vergleichsklasse nicht.
- "nicht_abrufbar_fuer_modell": Du konntest eine Seite, die für die Prüfung nötig war, technisch nicht
  öffnen. Nur dann verwenden, nie als Ausweg bei Unsicherheit.

C3 Belegart, nur bei "fundstelle_abrufbar", sonst null: "kennzahl_mit_quelle", "referenz",
"norm_oder_zertifikat" oder "externe_quelle".

C4 Bedingung, für jede Aussage: Prüfe, ob im MATERIAL zu dieser Aussage genannt sind:
Referenzbasis (gegenüber was?), Betriebsfall (unter welchen Bedingungen?), Systemgrenze (worauf
bezogen: Komponente, Baugruppe, Maschine?). Geprüft wird nur, ob die Angaben vorhanden sind, nicht ob
sie günstig sind. Wert: "keine" (0 von 3), "teilweise" (1 oder 2 von 3), "vollstaendig" (3 von 3).

AUSGABE
Antworte ausschließlich mit diesem JSON, ohne weiteren Text:
{
  "domain": "<Domain aus dem Material>",
  "aussagen": [
    {
      "nr": 1,
      "text": "<Aussage wörtlich>",
      "grenzfall": false,
      "c2": "fundstelle_abrufbar | keine_fundstelle_abrufbar | keine_bezugsgroesse | nicht_abrufbar_fuer_modell",
      "c2_fundstelle": "<URL der Fundstelle oder leer>",
      "c2_klicks": 1,
      "c3": "kennzahl_mit_quelle | referenz | norm_oder_zertifikat | externe_quelle | null",
      "c4": "keine | teilweise | vollstaendig",
      "c4_angaben": {"referenzbasis": false, "betriebsfall": false, "systemgrenze": false},
      "begruendung": "<ein Satz>"
    }
  ],
  "geoeffnete_seiten": ["<jede URL, die du für C2 geöffnet hast>"]
}

MATERIAL
Domain: {{DOMAIN}}
Startseite: https://{{HOST}}
Hauptinhalt der Startseite, in Reihenfolge des Textes:
<<<
{{HAUPTINHALT}}
>>>
```

## Auswertung

- C1: Anteil der Aussagen, die beide Codierer identifiziert haben, gemessen an allen von mindestens einem identifizierten Aussagen.
- Entscheidend für H5 ist Cohen's κ auf dem Merkmal „belegt oder bedingt“ (C2 = fundstelle_abrufbar oder C4 ≠ keine), berechnet über die Aussagen, die beide identifiziert haben. Ziel κ ≥ 0,7. Zusätzlich ausgewiesen: κ für C2 und für C4.
- Aussagen mit `nicht_abrufbar_fuer_modell` gehen nicht in κ ein und werden gezählt.
