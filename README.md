# anonyminizer

Lokale Anonymisierung von Gemeinderatsprotokollen (DOCX aus CMI Axioma). Läuft offline, Netzwerkzugriffe sind während der Verarbeitung gesperrt. Anforderungen: [docs/SRD.md](docs/SRD.md).

**Stand: Phase 2** – realistische Pseudonyme, Neutralisierung von Diskussionsbeiträgen, NER, Firmen, verschlüsselte Zuordnungstabelle.

## Einrichten

```powershell
uv venv --python 3.14 .venv
uv pip install --python .venv -e ".[ner,dev]"
uv pip install --python .venv "de_core_news_lg @ https://github.com/explosion/spacy-models/releases/download/de_core_news_lg-3.8.0/de_core_news_lg-3.8.0-py3-none-any.whl"
```

Die Personenliste (Excel: Räte/Kommissionen, Verwaltungspersonal) gehört nach `data/private/personen.xlsx`. Der ganze Ordner `data/private/` ist von Git ausgeschlossen. Er enthält auch den geheimen Schlüssel, die verschlüsselte Zuordnungstabelle und die Ausgaben.

## Bedienen

```powershell
$env:ANONYMINIZER_PASSPHRASE = "eigene lange Passphrase"
.venv\Scripts\python -m anonyminizer run D:\Proto -o data\private\ausgabe
```

| Befehl | Zweck |
|---|---|
| `run EINGABE -o AUSGABE` | anonymisiert eine Datei oder einen Ordner (rekursiv), schreibt `bericht.json` ohne Klartext; Dateien mit Leak landen in `_blockiert/` |
| `scan EINGABE` | nur erkennen und zählen |
| `verify AUSGABE` | Ausgaben erneut gegen die Personenliste prüfen |
| `zuordnung zeigen` / `zuordnung vernichten` | verschlüsselte Zuordnungstabelle: Anzahl je Art anzeigen bzw. überschreiben und löschen (danach nicht mehr re-identifizierbar) |

Optionen für `run`/`scan`: `--modus pseudonym|platzhalter`, `--ohne-ner`, `--ohne-firmen`. Standard steht in `anonyminizer.toml`.

**Ohne Passphrase** wird keine Zuordnungstabelle gespeichert. Die Pseudonyme bleiben trotzdem stabil, weil sie aus dem geheimen Schlüssel abgeleitet werden. Neue Beschlussnummern werden bei späteren Läufen aber ohne Tabelle nicht lückenlos in die bestehende Reihenfolge eingefügt.

## Was ersetzt wird

| Angabe | Modus `pseudonym` (Standard) | Modus `platzhalter` |
|---|---|---|
| Personen | „Lea Brunner“ – Geschlecht und Doppelnamen bleiben, gleicher Original-Nachname ergibt gleichen Pseudo-Nachnamen (Familien bleiben erkennbar) | `[PERSON_3FA1C2]` |
| Funktionen (E-06) | `Ratsmitglied A`, `Verwaltung B`, `Kommissionsmitglied C`, `Person D` | gleich |
| Diskussionsbeiträge (E-02) | „Es wird erläutert, dass …“, „Es wird das Geschäft erläutert.“ | gleich |
| Beschlussnummern | gleiches Jahr, neue Nummer, Reihenfolge und Verweise bleiben stimmig | `[BESCHLUSS_…]` |
| Abstimmungen | plausibles anderes Verhältnis, gleiche Mehrheit | `[ABSTIMMUNG]` |
| Adressen, Telefon, E-Mail, IBAN, AHV | fiktive, formatgleiche Werte (IBAN mit gültiger Prüfziffer, `example.ch`) | `[ADRESSE]` … |
| Geburts-/Sterbedaten, Parzellen | verschobenes Datum bzw. andere Ziffern im gleichen Format | `[GEBURTSDATUM]` … |
| Firmen mit Rechtsform (FR-47) | „Alpina Architekten AG“ (Branche und Rechtsform bleiben) | `[FIRMA_…]` |
| Bilder (E-01) | entfernt, Hinweis `[Bild entfernt]` | gleich |
| Metadaten | Autor, Titel, Dokumentvariablen, Kommentare, Änderungsverfolgung, Signaturen, Miniaturbild, mailto-Links | gleich |

Unverändert bleiben (E-05, E-11): Gemeinde- und Ortsnamen, Briefkopf, öffentliche Gebäude, Beträge, Buchhaltungskonten, übrige Datumsangaben, grosse öffentliche Unternehmen (SBB, Post, …). Leere CMI-Vorlagen werden übersprungen (E-09).

## Bekannte Grenzen

- **Erkennung:** NER und Regeln finden die meisten Personen, aber nicht garantiert alle. Vor einer Weitergabe ist eine Durchsicht durch einen Menschen nötig (Review-Oberfläche, Phase 3).
- **Neutralisierung:** Nur eindeutige Sätze werden umgeschrieben. Bei Inversion oder Nebensätzen ohne „dass“ bleibt der Satz stehen und wird normal pseudonymisiert (FR-27).
- **Grammatik:** Funktions-Codes sind sächlich („das Ratsmitglied“). Ein stehengebliebener Artikel („die Ratsmitglied A“) wird nicht angepasst.
- **Vereine:** Vereine ohne Rechtsform-Kürzel bleiben stehen.

## Tests

```powershell
.venv\Scripts\python -m pytest
```

Die Tests verwenden ausschliesslich synthetische Protokolle mit fiktiven Namen.
