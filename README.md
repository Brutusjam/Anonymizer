# anonyminizer

Lokale Anonymisierung von Gemeinderatsprotokollen (DOCX aus CMI Axioma). Läuft offline, Netzwerkzugriffe sind während der Verarbeitung gesperrt. Anforderungen: [docs/SRD.md](docs/SRD.md).

**Stand: Phase 1 (MVP Kommandozeile, Platzhalter-Modus).**

## Einrichten

```powershell
uv venv --python 3.14 .venv
uv pip install --python .venv -e ".[dev]"
```

Die Personenliste (Excel: Räte/Kommissionen, Verwaltungspersonal) gehört nach `data/private/personen.xlsx`. Der ganze Ordner `data/private/` ist von Git ausgeschlossen und enthält auch den geheimen Schlüssel für die Platzhalter-IDs sowie die Ausgaben.

## Bedienen

```powershell
.venv\Scripts\python -m anonyminizer run D:\Proto -o data\private\ausgabe
```

```powershell
.venv\Scripts\python -m anonyminizer scan D:\Proto\2024
```

```powershell
.venv\Scripts\python -m anonyminizer verify data\private\ausgabe
```

- `run` – anonymisiert eine Datei oder einen Ordner (rekursiv) und schreibt `bericht.json` (ohne Klartextdaten). Dateien, die den Leak-Check nicht bestehen, landen in `_blockiert/`.
- `scan` – nur erkennen und zählen, keine Ausgabe.
- `verify` – prüft bestehende Ausgaben erneut gegen die Personenliste.

Exit-Code `2`, wenn eine Datei blockiert oder fehlerhaft ist.

## Was ersetzt wird

| Angabe | Ersatz |
|---|---|
| Personen (Liste, Präsenzliste, Verteiler, Text, Erbenlisten, „R. Muster“, Vorname allein) | `[PERSON_3FA1C2]` – pro Person immer gleich |
| Funktionen (E-06) | `Ratsmitglied A`, `Verwaltung B`, `Kommissionsmitglied C`, `Person D` |
| Beschlussnummern, GRB-Verweise | `[BESCHLUSS_7F3A2C]` – Verweise bleiben konsistent |
| Abstimmungsresultate | `[ABSTIMMUNG]` |
| private Adressen, Telefon, E-Mail, IBAN, AHV-Nr. | `[ADRESSE]`, `[TELEFON]`, … |
| Geburts-/Sterbedaten, Ledignamen, Parzellen | `[GEBURTSDATUM]`, `[NAME]`, `[PARZELLE]`, … |
| Bilder (E-01) | entfernt, Hinweis `[Bild entfernt]`; Logo in Kopfzeile ohne Hinweis |
| Metadaten | Autor, Titel, Dokumentvariablen, Kommentare, Änderungsverfolgung, Signaturen, Miniaturbild, mailto-Links |

Unverändert bleiben (Entscheide E-05, E-11): Gemeinde- und Ortsnamen, Briefkopf, öffentliche Gebäude, Beträge, Buchhaltungskonten, Datumsangaben (ausser Geburts-/Sterbedaten), Firmen und Vereine.

Leere CMI-Vorlagen (Zirkularverfahren ohne Inhalt) werden übersprungen (E-09).

## Bekannte Grenzen (Phase 1)

- **Unbekannte Personen im Fliesstext** werden nur erkannt, wenn ein Muster greift: bekannter Vorname, Anrede, Initiale, Erbenliste oder Präsenzliste. Ein seltener Vorname allein ohne Nachnamen kann durchrutschen. NER folgt in Phase 2.
- **Grammatik:** „Die Gemeindepräsidentin erläutert“ wird zu „Die Ratsmitglied A erläutert“. Die Neutralisierung der Diskussionsbeiträge (E-02) folgt in Phase 2.
- **Firmen und Vereine** bleiben stehen (FR-47, Phase 2).
- Der Leak-Check findet nur Werte, die erkannt wurden oder in der Personenliste stehen. Für eine Weitergabe ist die Durchsicht durch einen Menschen nötig (Review-Oberfläche, Phase 3).

## Tests

```powershell
.venv\Scripts\python -m pytest
```

Die Tests verwenden ausschliesslich synthetische Protokolle mit fiktiven Namen.
