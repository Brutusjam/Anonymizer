# anonyminizer

Lokale Anonymisierung von Gemeinderatsprotokollen (DOCX aus CMI Axioma). Läuft offline, Netzwerkzugriffe sind während der Verarbeitung gesperrt. Anforderungen: [docs/SRD.md](docs/SRD.md).

**Stand: Phase 3** – Prüfoberfläche im Browser; dazu aus Phase 2 realistische Pseudonyme, Neutralisierung von Diskussionsbeiträgen, NER, Firmen, verschlüsselte Zuordnungstabelle.

## Einrichten

```powershell
uv venv --python 3.14 .venv
uv pip install --python .venv -e ".[ner,dev]"
uv pip install --python .venv "de_core_news_lg @ https://github.com/explosion/spacy-models/releases/download/de_core_news_lg-3.8.0/de_core_news_lg-3.8.0-py3-none-any.whl"
```

Die Personenliste (Excel: Räte/Kommissionen, Verwaltungspersonal) gehört nach `data/private/personen.xlsx`. Der ganze Ordner `data/private/` ist von Git ausgeschlossen. Er enthält auch den geheimen Schlüssel, die verschlüsselte Zuordnungstabelle und die Ausgaben.

## Starten vom Desktop

```powershell
powershell -ExecutionPolicy Bypass -File scripts\desktop-verknuepfung.ps1
```

Das legt die Verknüpfung **Anonymizer** auf dem Desktop an. Sie öffnet ein Startfenster ohne Konsole:

- Protokoll- und Ausgabeordner wählen (wird gemerkt)
- Pseudonyme oder Platzhalter, Sprachmodell und Firmen ein- oder ausschalten
- optional eine Passphrase für die Zuordnungstabelle (wird nicht gespeichert)
- **Zuordnung anzeigen** zeigt die verschlüsselte Zuordnung Original → Ersatz mit Suchfeld (nur Ansicht, kein Export)
- **Prüfoberfläche öffnen** startet die Review im Browser. Das Fenster offen lassen, solange Sie prüfen; Schliessen beendet die Prüfoberfläche.
- **Alle anonymisieren** verarbeitet den ganzen Ordner mit Fortschrittsanzeige, **Abbrechen** stoppt nach der laufenden Datei.

## Bedienen (Kommandozeile)

```powershell
$env:ANONYMINIZER_PASSPHRASE = "eigene lange Passphrase"
.venv\Scripts\python -m anonyminizer run D:\Proto -o data\private\ausgabe
```

| Befehl | Zweck |
|---|---|
| `run EINGABE -o AUSGABE` | anonymisiert eine Datei oder einen Ordner (rekursiv), schreibt `bericht.json` ohne Klartext; Dateien mit Leak landen in `_blockiert/` |
| `scan EINGABE` | nur erkennen und zählen |
| `verify AUSGABE` | Ausgaben erneut gegen die Personenliste prüfen |
| `review EINGABE -o AUSGABE` | Prüfoberfläche im Browser (siehe unten) |
| `zuordnung zeigen` / `zuordnung vernichten` | verschlüsselte Zuordnungstabelle: Anzahl je Art anzeigen bzw. überschreiben und löschen (danach nicht mehr re-identifizierbar) |

Optionen für `run`/`scan`: `--modus pseudonym|platzhalter`, `--ohne-ner`, `--ohne-firmen`. Standard steht in `anonyminizer.toml`.

**Ohne Passphrase** wird keine Zuordnungstabelle gespeichert. Die Pseudonyme bleiben trotzdem stabil, weil sie aus dem geheimen Schlüssel abgeleitet werden. Neue Beschlussnummern werden bei späteren Läufen aber ohne Tabelle nicht lückenlos in die bestehende Reihenfolge eingefügt.

## Prüfoberfläche (Phase 3)

```powershell
.venv\Scripts\python -m anonyminizer review D:\Proto\2024 -o data\private\freigegeben
```

Der Browser öffnet sich automatisch. Die Seite läuft nur auf diesem Rechner (127.0.0.1) und verlangt den Zugangsschlüssel aus der angezeigten Adresse. Sie zeigt Klartext und ist für die prüfende Person gedacht.

- **Treffer** sind farbig markiert. Unsichere Treffer (Nachname oder Vorname allein, Sprachmodell) haben einen gestrichelten Rahmen, „nur unsichere“ blendet die übrigen aus.
- **Treffer anklicken** zeigt Original, Ersatz, Quelle und Sicherheit. Dort lässt sich der Treffer bestätigen oder als „keine schützenswerte Angabe“ markieren, für dieses Dokument oder alle.
- **Text markieren** erfasst eine übersehene Angabe als Person, Firma, Adresse oder Sonstiges.
- **Personen:** zeigt alle Schreibweisen. Gleiche Personen lassen sich zusammenführen, sie erhalten dann überall dasselbe Pseudonym.
- **Vorschau** zeigt das Ergebnis mit den Ersatzwerten.
- **Freigeben** schreibt die Ausgabe erst, wenn der Leak-Check ohne Befund ist (FR-74). Werden danach Entscheide geändert, gilt die Freigabe als „veraltet“.

Alle Entscheide liegen in `data/private/entscheidungen.json` und gelten auch für spätere `run`-Läufe (FR-73).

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

- **Erkennung:** NER und Regeln finden die meisten Personen, aber nicht garantiert alle. Vor einer Weitergabe ist eine Durchsicht in der Prüfoberfläche nötig.
- **Review:** Ein Personeneintrag lässt sich nicht in zwei Personen aufteilen, nur eine Zusammenführung rückgängig machen. Kommentare und Fussnoten werden zur Prüfung angezeigt, in der Ausgabe aber ohnehin entfernt.
- **Neutralisierung:** Nur eindeutige Sätze werden umgeschrieben. Bei Inversion oder Nebensätzen ohne „dass“ bleibt der Satz stehen und wird normal pseudonymisiert (FR-27).
- **Grammatik:** Funktions-Codes sind sächlich („das Ratsmitglied“). Ein stehengebliebener Artikel („die Ratsmitglied A“) wird nicht angepasst.
- **Vereine:** Vereine ohne Rechtsform-Kürzel bleiben stehen.

## Tests

```powershell
.venv\Scripts\python -m pytest
```

Die Tests verwenden ausschliesslich synthetische Protokolle mit fiktiven Namen.
