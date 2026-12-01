# SRD – Anonymizer für Gemeinderatsprotokolle

| | |
|---|---|
| **Dokument** | Software Requirements Document (SRD) |
| **Produkt** | `anonyminizer` – lokales Werkzeug zur Anonymisierung/Pseudonymisierung von Gemeinderatsprotokollen |
| **Version** | 0.5 (Entwurf) – alle Fragen entschieden (E-01 bis E-11, Kap. 10); ausstehend nur die Personenliste |
| **Datum** | 01.12.2026 |
| **Status** | Zur Diskussion |

> Hinweis: Alle Beispiele in diesem Dokument sind **fiktiv**. Es wurden bewusst keine Namen oder Daten aus den echten Protokollen übernommen.

---

## 1. Einleitung

### 1.1 Zweck
Das Programm liest echte Gemeinderatsprotokolle (Word/DOCX) ein und erzeugt daraus eine Fassung, in der alle Angaben, die Rückschlüsse auf Personen, Funktionen, Beschlussnummern oder Abstimmungen zulassen, entfernt oder durch konsistente Pseudodaten ersetzt sind. Struktur, Formatierung und fachlicher Inhalt (Ausgangslage, Erwägungen, Beschluss) sollen erhalten bleiben, damit die Dokumente realistisch weiterverwendet werden können (z. B. als Testdaten, für Schulungen, Demos oder für das Training/Testen von KI-Anwendungen).

### 1.2 Geltungsbereich
- Läuft **vollständig lokal** auf einem Windows-11-Arbeitsplatz, ohne Netzwerkzugriff.
- Verarbeitet einzelne Dateien und ganze Jahrgänge (Batch).
- Primäres Eingabeformat: **DOCX** (aus CMI Axioma / MetaTool generiert). PDF ist eine spätere Ausbaustufe.

### 1.3 Begriffe
| Begriff | Bedeutung |
|---|---|
| **Anonymisierung** | Irreversible Entfernung/Ersetzung; kein Rückweg zur Person möglich. |
| **Pseudonymisierung** | Ersetzung durch Pseudodaten; Rückweg nur über eine geschützte Zuordnungstabelle (Mapping). Rechtlich bleiben die Daten Personendaten, solange das Mapping existiert. |
| **Direkter Identifikator** | Name, Adresse, Telefon, E-Mail, Geburtsdatum, IBAN, Parzellennummer … |
| **Quasi-Identifikator** | Angabe, die erst in Kombination identifiziert: Funktion („Gemeindeschreiber“), Ressort, Firma, Verein, Ort, Datum, Betrag, Ausstand. |
| **Entität** | Eine reale Person/Organisation/Sache, die im Text in mehreren Varianten vorkommen kann („Frau Muster“, „Anna Muster-Beispiel“, „Muster, Anna“). |
| **GRB** | Gemeinderatsbeschluss, Format `JJJJ-NNN` (z. B. `GRB 2023-523`). |
| **Traktandum** | Geschäft einer Sitzung, eingeleitet durch die Beschlussnummer als Überschrift. |

### 1.4 Grundlage / Analyse der Beispieldaten
Analysiert wurden das angehängte Beispiel sowie die Struktur des Ordners `D:\Proto\` (108 DOCX-Dateien, Jahrgänge 2024–2026).

**Wichtiger Befund:** Die angehängte Datei *„Protokoll der 12. Sitzung … vom 22.04.2024.docx“* enthält **keinen Protokollinhalt**, sondern nur die leere CMI-MetaTool-Vorlage (Briefkopf, leere Felder, Skripte in den Dokumentvariablen). Die übrigen Dateien desselben Ordners sind gefüllt; ihre Struktur wurde für dieses SRD ausgewertet.

**Aufbau eines Protokolls:**
1. **Briefkopf** (Kopfzeile/Absatzformat `Briefkopf`): Gremium, Adresse, Telefon der Gemeinde, Logo (Bild).
2. **Sitzungskopf:** „Protokoll der *N*. Sitzung des Gemeinderates vom *Datum*“, Zeit, Ort.
3. **Präsenz:** `Anwesend:` und `Abwesend:` mit je einer Zeile *Vorname Name, Funktion* (bei Abwesenheit mit Grund, z. B. „(Ferien)“).
4. **Genehmigung** des letzten Protokolls (mit Datum der Vorsitzung).
5. **Traktanden**, je:
   - Überschrift mit **Beschlussnummer** (`2024-32`), Titel (oft mit Personen-/Firmennamen),
   - ggf. **Ausstand** („Gemeinderat *X* im Ausstand“),
   - Abschnitte *Ausgangslage*, *Erwägungen*, *Der Gemeinderat beschliesst:* (nummerierte Liste),
   - Verteiler **„Auftrag an“** / **„Mitteilung an“**: Personen mit Funktion, Firmen, Adressen, E-Mails – oft als ein einziger Absatz mit Zeilenumbrüchen.
6. **Schluss** der Sitzung, Unterzeichnung (Gemeindeschreiber/in oder Stv.).

**Gefundene schützenswerte Datentypen (Häufigkeit über alle 108 Dateien, Regex-Schätzung):**

| Datentyp | ca. Treffer | Beispiel (fiktiv) |
|---|---:|---|
| Beträge CHF | 2'600 | `CHF 25'519.70` |
| Beschlussnummern (Überschrift) | 1'700 | `2024-32` |
| PLZ + Ort | 1'700 | `6999 Musterdorf` |
| E-Mail-Adressen | 990 | `info@beispiel.ch` |
| GRB-Referenzen im Fliesstext | 425 | `(GRB 2023-523)` |
| Kontonummern Buchhaltung | 270 | `6150.5040.10` |
| Geburtsdaten („geb.“) | 240 | `geb. 1. Mai 1950` |
| Parzellen/Grundbuch | 210 | `Parzelle Nr. 1234, GB Musterdorf` |
| Telefonnummern | 200 | `041 000 00 00` |
| IBAN | 70 | `CH00 0000 …` |
| Ausstand | 46 | „Gemeinderätin X im Ausstand“ |
| Abstimmungshinweise | 37 | „einstimmig“, „mit 4:2 Stimmen“, „Stichentscheid“ |

Dazu kommen (nicht per Regex zählbar): Personennamen in allen Varianten, Funktionen/Ressorts, Firmen, Vereine, Strassen/Liegenschaften, Flurnamen, Erbschafts- und Sozialfälle (besonders schützenswerte Daten!), Verwandtschaftsbeziehungen.

**Technische Besonderheiten der DOCX-Dateien:**
- Text ist über mehrere *Runs* verteilt (ein Name kann über 2–3 Runs gestückelt sein).
- Tabellen (in ca. 30 % der Dateien), Bilder (Logo in allen), vereinzelt Änderungsverfolgung.
- Kopf-/Fusszeilen (3 Varianten), Fussnoten/Endnoten, Glossary-Teil.
- Dokumentvariablen (`settings.xml/docVars`) mit MetaTool-Skripten, Feldfunktionen (`COMMENTS PATH=…`), Dokumenteigenschaften (Autor/Kürzel).
- **Dateiname** selbst enthält Sitzungsnummer und Datum.

### 1.5 Detailanalyse: Protokoll der 9. Sitzung vom 25.03.2024
Umfangreiches Protokoll (33 Traktanden, ca. 130'000 Zeichen) mit gemeinsamer Sitzung mit der RGPK. Es zeigt Fälle, die über das Grundschema hinausgehen (Beispiele unten fiktiv nachgebildet):

| # | Befund | Folge für Anforderungen |
|---|---|---|
| B1 | Präsenzliste hat zusätzlich einen Block **„Gäste:“** (Abteilungsleitende). | FR-10 erweitert |
| B2 | **Diskussionsprotokoll** mit Zuordnung von Aussagen: „Vizepräsident *X* erläutert …“, „*Y* erklärt …“. | FR-24 – FR-28 (Neutralisierung, E-02) |
| B3 | **Kurzformen**: „GR Muster“, „R. Muster“ (Initiale), **nur Vornamen** („da *Jana* nur 80 %…“, „Aufgaben von *Niklaus'*“ mit Apostroph-Genitiv). NER erkennt das kaum. | neu FR-15a |
| B4 | **Interne Arbeitsnotizen** im Protokoll (Stellenplan mit Namen, Pensen, befristeten Anstellungen, Platzhalter „GRB XXX“) → Personaldaten. | FR-18a (E-03) |
| B5 | **Erbschaft** mit Erbenliste im Format `Nachname, Vorname, geb. TT.MM.JJJJ, wohnhaft in <Land/Adresse>`; ausländische Namen (nicht in CH-Namenlisten), Zusätze wie „staatenlos“, Bürgerort „von <Ort> UR“. Datumsformate uneinheitlich (`16.08 1961`, `geb.01.01.1963`). | neu FR-11a, FR-15b |
| B6 | **IBAN** von Privatpersonen und Vereinen, mit unregelmässigen Leerzeichen (`CH300078 5001 …`), dazu Bankname und Ort. | FR-11 (toleranter IBAN-Erkenner mit Prüfziffer) |
| B7 | **Parzellennummern** im Format `L736.1201`; Konten `0290.3144.00`. | FR-11 |
| B8 | **Ausstand** auch in Klammern und auch für die Gemeindeschreiberei: „(Gemeindeschreiber *X* im Ausstand)“. | FR-17 |
| B9 | **33 Inhaltssteuerelemente** (`w:sdt`, Tag `AntragBeschluss`) umschliessen die Beschlusstexte. | neu FR-03a |
| B10 | **12 `mailto:`-Hyperlinks**; die Adresse steht zusätzlich im Beziehungsteil (`document.xml.rels`). | FR-51 präzisiert |
| B11 | **Unicode:** 101 zerlegte Umlaute (NFD, `u` + `¨`) neben normalen; geschützte Leerzeichen. Ein naiver Abgleich findet „Müller“ dann nicht. | neu FR-03b |
| B12 | **Dokumenteigenschaften** enthalten echte Namen von Mitarbeitenden (Ersteller, zuletzt geändert von), Titel = PLZ/Ort, Revisionszahl, Druckdatum. | FR-51 |
| B13 | **Eingebettetes Diagramm (PNG)** mit Gemeindename im Titel und Einwohnerzahlen pro Jahr → identifiziert die Gemeinde eindeutig. | FR-55 – FR-58 (E-01) |
| B14 | **Gemeindebezug allgegenwärtig**: Ortsadjektive („die Musterdorfer Firma“, „die Musterdorferinnen und Musterdorfer“), Nachbargemeinden, kantonale Ämter mit Namen der Amtsvorsteher, Personen anderer Gemeinden mit Funktion („Gemeindevizepräsident *Nachbarort*“). | FR-46 erweitert |
| B15 | **Eindeutige Anlässe, Vereine, Produktionen, Gebäude** (Festival, Theaterproduktion, Turnwettkampf, historische Villa) – öffentlich recherchierbar. | FR-46/47, Restrisiko |
| B16 | **Verweise in Varianten**: `GRB 2023-745`, `6.GRB 2024-05` (ohne Leerzeichen, zweistellig), „mit GRB 2024-18“, „Beschluss GRB …“. | FR-11, FR-42 |
| B17 | Protokollgenehmigung im **Zirkularverfahren** mit eigenen Daten/Fristen; Traktandum „Protokollgenehmigung“ am Schluss. | FR-43 |

---

## 2. Gesamtbeschreibung

### 2.1 Produktperspektive
Eigenständige Desktop-Anwendung (Python), bestehend aus einer Verarbeitungs-Pipeline, einer Kommandozeile für Batch-Läufe und einer lokalen Review-Oberfläche (Browser auf `127.0.0.1` oder Desktop-Fenster).

```
 DOCX ──► Einlesen ──► Erkennen ──► Entitäten ──► Policy ──► Ersetzen ──► Prüfen ──► DOCX (anonym)
          (Parser)     (Regeln,     auflösen      (was wird   (Pseudo-     (Leak-      + Bericht
                       Struktur,    (Varianten    wie         generator,   Check)      + Mapping (verschlüsselt)
                       NER, Listen) zusammen-     behandelt)  Writer)
                                    führen)          ▲
                                                     │
                                             Review-UI (Mensch bestätigt/korrigiert)
```

### 2.2 Benutzer
| Rolle | Beschreibung |
|---|---|
| **Bearbeiter/in** | Gemeindeschreiberei/Kanzlei; startet Läufe, prüft Treffer in der Review-UI, gibt Ergebnis frei. |
| **Administrator/in** | Pflegt Konfiguration, Namens-/Funktionslisten, Schlüssel für das Mapping. |

### 2.3 Betriebsumgebung
- Windows 11, Python 3.12 (eigene venv; 3.14 erst wenn alle NLP-Bibliotheken Wheels liefern).
- Keine Cloud-Dienste, keine Telemetrie. Modelle (spaCy/Flair/optional lokales LLM) werden einmalig installiert und offline genutzt.

### 2.4 Annahmen und Abhängigkeiten
- A1: Eingabe sind DOCX aus CMI Axioma mit der oben beschriebenen Struktur.
- A2: Eine Liste der Behördenmitglieder und Verwaltungsangestellten (Name, Funktion, Zeitraum) wird **später** als CSV geliefert (E-08). Bis dahin arbeitet die Erkennung ohne sie; die Liste erhöht dann die Erkennungsrate massiv, besonders bei Kurzformen und Vornamen.
- A3: Die Ergebnisse dienen **internen Tests mit KI** (E-04). Pseudonymisierung genügt; eine Veröffentlichung oder Weitergabe an Dritte ist nicht vorgesehen.

---

## 3. Funktionale Anforderungen

Priorität: **M** = Muss, **S** = Soll, **K** = Kann.

### 3.1 Einlesen (Ingest)
| ID | Anforderung | Prio |
|---|---|---|
| FR-01 | Das System liest DOCX-Dateien einzeln oder rekursiv aus einem Ordner ein. | M |
| FR-02 | Es extrahiert Text aus **allen** Teilen: Hauptdokument, Tabellen, Kopf-/Fusszeilen, Fuss-/Endnoten, Kommentare, Textfelder/Formen, Glossary. | M |
| FR-03 | Es baut pro Absatz ein Textmodell mit Zeichen→Run-Zuordnung, damit über Runs verteilte Begriffe erkannt und ersetzt werden können. | M |
| FR-03a | Inhaltssteuerelemente (`w:sdt`), Hyperlinks, Felder und Smart-Tags werden transparent durchlaufen; ihr Text ist Teil des Textmodells, ihre Struktur bleibt erhalten. | M |
| FR-03b | Text wird für die Erkennung **Unicode-normalisiert** (NFC, geschützte Leerzeichen, typografische Apostrophe/Anführungszeichen); die Offset-Tabelle bildet normalisierte Positionen auf die Originalzeichen ab. | M |
| FR-04a | **Leere Vorlagen** (keine Traktanden-Überschriften mit Beschlussnummer, leere Präsenzliste, nur Vorlagenfelder) werden erkannt, **nicht verarbeitet** und im Bericht als „übersprungen – leere Vorlage“ aufgeführt (E-09). | M |
| FR-04 | Es erkennt die Protokollstruktur: Briefkopf, Sitzungskopf, Anwesend/Abwesend/Gäste, Traktanden (Beschlussnummer + Titel), Abschnitte, Beschlussliste, Verteiler „Auftrag an“/„Mitteilung an“, Unterzeichnung. | M |
| FR-05 | Änderungsverfolgung: gelöschter Text (`w:del`) wird entfernt, Einfügungen angenommen; Kommentare werden entfernt (konfigurierbar). | M |
| FR-06 | PDF-Eingabe (Text-PDF; OCR für Scans). | K |

### 3.2 Erkennung (Detection)
Die Erkennung ist mehrstufig; jede Stufe liefert Treffer mit Typ, Position, Quelle und Konfidenz.

| ID | Anforderung | Prio |
|---|---|---|
| FR-10 | **Strukturregeln:** Zeilen in Anwesend/Abwesend/Gäste und Verteilern werden als *Person, Funktion* bzw. *Organisation, Adresse, E-Mail* zerlegt. Jede Person dort gilt sicher als Person (Konfidenz 1.0). | M |
| FR-11 | **Musterregeln (Regex)** für: Beschlussnummern, GRB-Referenzen, Sitzungsnummern, Datumsangaben (alle Schreibweisen: `15.01.2024`, `15. Januar 2024`, `Montag, 15. Januar`), Uhrzeiten, Telefon, E-Mail, URL, IBAN, AHV-Nr., Buchhaltungskonten, Parzellen/GB-Nr., PLZ+Ort, Strasse+Hausnummer, Geburtsdaten, Beträge, Abstimmungsresultate. | M |
| FR-11a | Musterregeln sind **tolerant gegenüber Tippfehlern im Format**: fehlende/zusätzliche Leerzeichen (`geb.01.01.1963`, `16.08 1961`, `6.GRB 2024-05`), unregelmässig gruppierte IBAN (Validierung über Prüfziffer), Parzellen mit Präfix (`L736.1201`). | M |
| FR-12 | **Wörterbücher (Gazetteer):** Behördenmitglieder/Mitarbeitende (CSV), Funktionsbezeichnungen inkl. weiblicher Formen und Stv., Strassenverzeichnis, Ortsnamen, Firmenendungen (AG, GmbH, Genossenschaft …), Vornamenliste CH. | M |
| FR-13 | **NER (Named Entity Recognition)** lokal mit deutschem Modell (spaCy `de_core_news_lg` oder Flair) für Personen, Organisationen, Orte im Fliesstext. | M |
| FR-14 | **Optionale zweite Prüfung durch ein lokales LLM** (z. B. über Ollama) auf nicht erkannte Personenbezüge pro Absatz. Ergebnisse nur als Vorschlag für die Review. | K |
| FR-15 | Erkennung **indirekter Bezüge**: „Herr Muster“, „Muster sel.“, Genitiv „Musters“, Doppelnamen „Muster-Beispiel“, Ledigname „geb. Beispiel“, Schreibweise „Muster, Anna“, Initialen „A. Muster“. | M |
| FR-15a | **Kurzformen bekannter Personen:** Nachname mit Rollenkürzel („GR *Name*“, „Gemeinderätin *Name*“), Initiale + Nachname, **Vorname allein** (für Mitarbeitende aus der Personenliste, nur in Verwaltungskontext), Genitiv mit Apostroph („*Niklaus'*“). Treffer nur auf Vorname gehen standardmässig in die Review. | M |
| FR-15b | **Listen-Personen ohne Namenswissen:** Aufzählungen nach Muster `Nachname, Vorname[, geb. Datum][, wohnhaft …]` werden strukturell als Personen erkannt – unabhängig davon, ob der Name in einer Namensliste steht (ausländische Namen). Zusätze wie Staatsangehörigkeit, „staatenlos“, Bürgerort und Wohnland werden mit erfasst. | M |
| FR-16 | Erkennung von **Funktionen und Rollen**, die eine Person eindeutig machen (Gemeindepräsident/in, Vizepräsident/in, Gemeindeschreiber/in, Ressortleiter/in X, Hauswart, Feuerwehrkommandant …). | M |
| FR-17 | Erkennung von **Abstimmungen und Ausstand**: Stimmenverhältnisse, „einstimmig“, „Stichentscheid“, Enthaltungen, „im Ausstand“, Namen von Gegenstimmenden. | M |
| FR-18 | Besonders schützenswerte Kontexte (Erbschaft, Sozialhilfe, Vormundschaft/KESB, Gesundheit, Strafverfahren, Personalgeschäfte, Einbürgerung) werden als **Hochrisiko-Traktanden** markiert. | S |
| FR-18a | **Personaldaten auch ausserhalb von Personalgeschäften** werden erkannt und der Kategorie `personal` zugeordnet: Namen mit Pensen, Anstellungen, Befristungen, Pensumsänderungen, Stellvertretungen, Lohn-/Einreihungsangaben – auch in internen Arbeitsnotizen, Aufzählungen und Antworttexten (z. B. Stellenplan-Diskussion). Sie werden **gleich behandelt wie Personaldaten in Personalgeschäften** (eine gemeinsame Policy, keine Sonderbehandlung). | M |
| FR-19 | Ausnahmeliste (Allowlist): Begriffe, die nie ersetzt werden (z. B. „Gemeinderat“, Gesetzesnamen, Kantone/Ämter falls gewünscht, öffentliche Firmen wie SBB). | M |

### 3.3 Entitätsauflösung
| ID | Anforderung | Prio |
|---|---|---|
| FR-20 | Alle Varianten einer Person/Organisation werden zu **einer Entität** zusammengeführt (Normalisierung, Teilnamen-Abgleich, Gazetteer-ID). | M |
| FR-21 | Die Zuordnung gilt **dokumentübergreifend** für einen ganzen Lauf/Korpus: dieselbe Person erhält in allen Protokollen dasselbe Pseudonym. | M |
| FR-22 | Mehrdeutigkeiten (z. B. zwei Personen mit gleichem Nachnamen) werden zur Klärung in der Review-UI angezeigt. | M |
| FR-23 | Funktion und Person bleiben verknüpft: Wird „Anna Muster, Gemeindeschreiberin“ zu „Lea Beispiel, Verwaltung A“, gilt das überall, auch bei alleinstehender Funktion („die Gemeindeschreiberin“ → „Verwaltung A“). | M |

### 3.3a Neutralisierung von Diskussionsbeiträgen
In Diskussionspassagen wird **nicht festgehalten, wer etwas gesagt hat**. Aussagen von Einzelpersonen werden in eine unpersönliche Form umgeschrieben.

| Vorher (fiktiv) | Nachher |
|---|---|
| Vizepräsidentin Anna Muster erläutert, dass … | Es wird erläutert, dass … |
| Peter Probst erklärt, dass … | Es wird erklärt, dass … |
| GR Muster weist darauf hin, dass … | Es wird darauf hingewiesen, dass … |
| Der Leiter Finanzabteilung hält fest: … | Es wird festgehalten: … |
| Frau Demo fragt, ob … | Es wird gefragt, ob … |

| ID | Anforderung | Prio |
|---|---|---|
| FR-24 | Sätze der Form *[Funktion] [Person] + Redeverb* („erläutert“, „erklärt“, „hält fest“, „weist darauf hin“, „fragt“, „informiert“, „berichtet“, „betont“, „ergänzt“, „schlägt vor“, „beantragt“, „bemerkt“ …) werden in das unpersönliche Passiv umgeschrieben („Es wird erläutert …“). Die Verbliste mit Passivform ist konfigurierbar. | M |
| FR-25 | Das gilt für Personen **und** für Funktionsbezeichnungen, die auf eine Person zeigen („der Gemeindepräsident“, „die Verwalterin“). **Gremien** (Gemeinderat, RGPK, Kommission) bleiben als Sprecher erhalten („Die RGPK fragt …“). | M |
| FR-26 | Nachfolgende Rückbezüge auf die Person im selben Abschnitt („Er ergänzt …“, „Sie betont …“, „seiner Ansicht nach“) werden ebenfalls neutralisiert oder, wenn nicht sicher umformbar, in der Review markiert. | M |
| FR-27 | Satzbau, der nicht automatisch sicher umgeschrieben werden kann (Nebensätze, Inversion, indirekte Rede über mehrere Sätze), wird **nicht geraten**, sondern als Review-Fall gemeldet; ohne Review gilt als Rückfall die Platzhalter-Form („[Person] erläutert …“). | M |
| FR-28 | Die Umschreibung erfolgt **vor** der Pseudonymisierung; Namen in der neutralisierten Passage verschwinden dadurch vollständig, statt pseudonymisiert zu werden. | M |

### 3.4 Policy (was wird wie behandelt)
Pro Datentyp ist in einer Konfigurationsdatei (`policy.yaml`) festgelegt, welche Behandlung gilt:

| Behandlung | Wirkung | Beispiel (fiktiv) |
|---|---|---|
| `pseudonym` | Realistisches, konsistentes Ersatzdatum | Anna Muster → Lea Brunner |
| `placeholder` | Typisierter Platzhalter | Anna Muster → `[PERSON_07]` |
| `generalize` | Vergröbern | `15. Januar 2024` → `Januar 2024`; `CHF 25'519.70` → `ca. CHF 25'000` |
| `shift` | Verschieben um geheimen Versatz | Datum −37 Tage, Wochentag konsistent |
| `redact` | Entfernen | Telefonnummer → `[entfernt]` |
| `keep` | Unverändert | Gesetzesartikel |

| ID | Anforderung | Prio |
|---|---|---|
| FR-30 | Zwei Voreinstellungen: **„Pseudonymisiert (realistisch)“** und **„Anonymisiert (Platzhalter/Generalisierung, ohne Mapping)“**. Standard ist „Pseudonymisiert“ (E-04). | M |
| FR-31 | Behandlung pro Entitätstyp und pro Struktur-Bereich konfigurierbar (z. B. Briefkopf anders als Fliesstext). | S |
| FR-32 | Hochrisiko-Traktanden (FR-18) werden **wie alle anderen** mit Ersatznamen pseudonymisiert und bleiben vollständig erhalten (E-07). Sie werden im Bericht und in der Review hervorgehoben, damit sie besonders sorgfältig geprüft werden. Das vollständige Ersetzen durch einen Hinweis bleibt als Option, ist aber standardmässig aus. | M |

### 3.5 Pseudodaten-Generator
| ID | Anforderung | Prio |
|---|---|---|
| FR-40 | **Personennamen:** aus CH-typischen Vor-/Nachnamenlisten; Geschlecht bleibt erhalten (Anrede, Funktionsform -in), Doppelnamen bleiben Doppelnamen. Echte Namen aus dem Korpus werden nie als Pseudonym verwendet. | M |
| FR-41 | **Funktionen → neutrale Rollen-Codes** (E-06): Personenbezogene Funktionen werden durch eine Gruppe plus Buchstaben ersetzt, der pro Person über den ganzen Korpus gleich bleibt. Gruppen: **Ratsmitglied A, B, …** (Gemeinderat inkl. Präsidium/Vizepräsidium/Ressortleitungen), **Verwaltung A, B, …** (Angestellte inkl. Gemeindeschreiber/in, Abteilungs-/Bereichsleitungen), **Kommissionsmitglied A, B, …**, **Person A, B, …** (Externe mit Funktion, z. B. Vereinspräsidium, Amtsvorsteher). Der Name wird zusätzlich pseudonymisiert: „Anna Muster, Gemeindepräsidentin“ → „Lea Brunner, Ratsmitglied A“. Funktionen allein („die Verwalterin erklärt“) werden ebenfalls ersetzt („Ratsmitglied C“). Gremien, Abteilungen und Ämter als Organisationseinheit („Bauabteilung“, „RGPK“) bleiben erhalten. | M |
| FR-42 | **Beschlussnummern:** konsistente Umnummerierung pro Jahr (`2024-32` → `2091-0412`), sodass interne Verweise (`GRB 2023-523`) weiterhin auf das richtige (umnummerierte) Traktandum zeigen. Reihenfolge innerhalb eines Jahres bleibt erhalten. | M |
| FR-43 | **Sitzungsnummer und -datum:** konsistent ersetzt bzw. verschoben, inkl. Verweis auf „Protokoll der Sitzung vom …“ und Dateiname. | M |
| FR-44 | **Abstimmungen:** Stimmenverhältnisse werden konfigurierbar ersetzt (`4:2` → „mehrheitlich“ oder zufälliges plausibles Verhältnis bei gleicher Gremiumgrösse); Namen von Abstimmenden/Ausstand werden pseudonymisiert. | M |
| FR-45 | **Adressen, Telefon, E-Mail, IBAN, AHV:** formatgültige, aber garantiert fiktive Werte (z. B. Telefonbereich für Fiktion, IBAN mit gültiger Prüfziffer und fiktiver Bank-ID, E-Mail-Domain `example.ch`). | M |
| FR-46 | **Gemeinde/Ortsbezug bleibt erhalten** (E-05): Gemeindename, Kanton, Nachbargemeinden, öffentliche Gebäude, Flurnamen, kantonale Stellen und Briefkopf-Text werden **nicht** ersetzt. Weiterhin ersetzt werden **private Adressen** von Personen (FR-45) und die Namen von Personen in Ämtern. Das Logo wird trotzdem entfernt (FR-55, E-01). Das Ersetzen durch ein fiktives Dorf bleibt als spätere Option (Phase 4). | M |
| FR-47 | **Firmen/Vereine:** fiktive Namen mit gleicher Rechtsform und Branche (wenn erkennbar). | S |
| FR-48 | **Beträge und Buchhaltungskonten bleiben unverändert** (E-11): CHF-Beträge und Kontonummern der Gemeinderechnung (z. B. `6150.5040.10`) werden nicht ersetzt. Ausnahme: **IBAN und Bankverbindungen** von Personen, Vereinen und Firmen werden weiterhin ersetzt (FR-45). | M |
| FR-49 | Pseudonyme werden **deterministisch** aus Originalwert + geheimem Schlüssel (HMAC) abgeleitet, damit spätere Läufe identische Pseudonyme liefern, auch ohne gespeichertes Mapping. | S |

### 3.6 Schreiben (Writer)
| ID | Anforderung | Prio |
|---|---|---|
| FR-50 | Ausgabe als DOCX mit **erhaltener Formatierung** (Formatvorlagen, Listen, Tabellen, Tabstopps). Ersetzter Text übernimmt die Formatierung des ersten betroffenen Runs. | M |
| FR-51 | **Metadaten bereinigen:** Dokumenteigenschaften (Titel, Ersteller, zuletzt geändert von, Firma, Revisionszahl, Druck-/Änderungsdaten, Kürzel), `docVars`/MetaTool-Skripte, Custom-XML, Feldcodes (inkl. zwischengespeicherter Feldergebnisse), Lesezeichen-Namen, Hyperlink-Ziele in den Beziehungsdateien (`*.rels`, `mailto:`/URLs), Revisions-IDs (rsid), Glossary. | M |
| FR-52 | Neuer, pseudonymisierter **Dateiname** (`Protokoll der 7. Sitzung des Gemeinderates vom 12.03.2091.docx` bzw. neutrale ID). | M |
| FR-53 | Optional zusätzlich Ausgabe als Klartext/Markdown/JSON (z. B. für KI-Training) mit Struktur-Annotationen. | S |
| FR-54 | Originaldateien werden **nie verändert**; Ausgabe in separaten Ordner. | M |
| FR-55 | **Alle Bilder werden entfernt** – Diagramme, Pläne, Fotos, Scans, eingebettete Objekte (OLE, z. B. Excel-Diagramme), Formen mit Bildfüllung. Die Bilddateien werden aus dem Paket gelöscht (`word/media`, Beziehungen bereinigt), nicht nur ausgeblendet. | M |
| FR-56 | An der Stelle jedes entfernten Bildes im Dokumenttext steht ein **Hinweis** als eigener Absatz in der Formatierung des umgebenden Textes: `[Bild entfernt]` (Text konfigurierbar). Mehrere Bilder direkt hintereinander ergeben einen Hinweis. | M |
| FR-57 | Ausnahme Kopf-/Fusszeilen: Das Briefkopf-Logo wird **ohne** Hinweis entfernt, damit das Layout ruhig bleibt (konfigurierbar). | S |
| FR-58 | Bildbeschriftungen und Legenden sind normaler Text und werden wie dieser behandelt. Alternativtexte und Beschreibungen der entfernten Bilder werden mitgelöscht. Der Bericht (FR-62) nennt die Anzahl entfernter Bilder pro Datei. | M |

### 3.7 Prüfung (Verifikation)
| ID | Anforderung | Prio |
|---|---|---|
| FR-60 | **Leak-Check:** Nach der Ersetzung wird das gesamte Ausgabedokument (inkl. XML-Teile und Metadaten) nach allen Originalwerten aus dem Mapping und dem Gazetteer durchsucht – auch normalisiert (Gross/Klein, Umlaute, Bindestriche). Jeder Fund blockiert die Freigabe. | M |
| FR-61 | Zweiter Erkennungslauf auf der Ausgabe; Treffer, die kein Pseudonym sind, werden als Restrisiko gemeldet. | M |
| FR-62 | **Bericht** pro Datei und pro Lauf: Anzahl Ersetzungen je Typ, unsichere Treffer, Hochrisiko-Traktanden, Leak-Check-Ergebnis. Der Bericht enthält **keine** Klartextdaten. | M |

### 3.8 Review-Oberfläche (Human in the Loop)
| ID | Anforderung | Prio |
|---|---|---|
| FR-70 | Anzeige des Dokuments mit farbig markierten Treffern (Typ, Konfidenz, Quelle) und Vorschau des Ersatzes. | M |
| FR-71 | Treffer bestätigen, ablehnen, Typ ändern; Text markieren und als neue Entität erfassen. Entscheidungen gelten wahlweise für das Dokument oder den ganzen Korpus. | M |
| FR-72 | Liste aller Entitäten mit Varianten, Vorkommen und Pseudonym; Zusammenführen/Trennen von Entitäten. | M |
| FR-73 | Gelernte Entscheidungen fliessen in Gazetteer/Allowlist zurück (nächste Läufe werden besser). | S |
| FR-74 | Freigabe pro Dokument erst nach Leak-Check ohne Befund. | M |

### 3.9 Kommandozeile / Batch
| ID | Anforderung | Prio |
|---|---|---|
| FR-80 | `anonyminizer run <eingabe> -o <ausgabe> --policy policy.yaml [--corpus-key …]` | M |
| FR-81 | `anonyminizer scan <eingabe>`: nur Erkennung + Bericht, ohne Ausgabe. | M |
| FR-82 | `anonyminizer review`: startet die lokale Review-UI. | M |
| FR-83 | `anonyminizer verify <ausgabe>`: Leak-Check auf bestehende Ausgaben. | M |
| FR-84 | Fortsetzbare Batch-Läufe (Status pro Datei). | S |

### 3.10 Mapping-Verwaltung
| ID | Anforderung | Prio |
|---|---|---|
| FR-90 | Das Mapping (Original ↔ Pseudonym) wird nur im Modus „Pseudonymisiert“ gespeichert, **verschlüsselt** (AES-256-GCM, Schlüssel aus Passphrase via Argon2/scrypt). | M |
| FR-91 | Mapping exportier-/importierbar, um später weitere Protokolle konsistent zu verarbeiten. | S |
| FR-92 | Funktion „Mapping vernichten“ → Daten gelten danach als anonymisiert. | S |
| FR-93 | Re-Identifikation (Pseudonym → Original) nur mit Schlüssel und protokolliert. | K |

---

## 4. Nicht-funktionale Anforderungen

### 4.1 Datenschutz und Sicherheit
| ID | Anforderung |
|---|---|
| NFR-01 | **Kein Netzwerkverkehr** während der Verarbeitung. Die Anwendung prüft dies (z. B. Socket-Sperre im Prozess) und bricht bei Versuch ab. |
| NFR-02 | Keine Klartext-Personendaten in Logs, Berichten, Fehlermeldungen oder Absturzberichten. |
| NFR-03 | Temporäre Dateien nur im Arbeitsspeicher oder in einem geschützten Arbeitsordner; werden nach Lauf gelöscht. |
| NFR-04 | Review-UI lauscht nur auf `127.0.0.1`, mit zufälligem Sitzungs-Token. |
| NFR-05 | Konformität mit revDSG (Bund) und kantonalem Datenschutzrecht; Dokumentation der Methode (Verarbeitungsverzeichnis-tauglich). |

### 4.2 Qualität der Anonymisierung
| ID | Anforderung |
|---|---|
| NFR-10 | **Recall direkte Identifikatoren** (Namen, Adressen, Kontakt, Geburtsdaten, IBAN) nach Review: 100 %; automatisch ohne Review: ≥ 98 %. |
| NFR-11 | **Precision** automatisch: ≥ 90 % (wenig unnötige Ersetzungen, damit Text lesbar bleibt). |
| NFR-12 | Messung an einem **Goldstandard**: mind. 10 manuell annotierte Protokolle verschiedener Jahrgänge; Regressionstest bei jeder Änderung. |
| NFR-13 | Konsistenz: Gleiche Entität → gleiches Pseudonym in 100 % der Fälle innerhalb eines Korpus. |
| NFR-14 | Lesbarkeit: Grammatik bleibt korrekt (Genus, Genitiv, Artikel „der/die Gemeindeschreiber/in“). |

### 4.3 Leistung
| ID | Anforderung |
|---|---|
| NFR-20 | Ein Protokoll (ca. 10–20 Seiten) in < 30 s auf einem üblichen Büro-PC (ohne LLM-Stufe). |
| NFR-21 | Jahrgang (~40 Protokolle) im Batch in < 20 min. |

### 4.4 Wartbarkeit und Erweiterbarkeit
| ID | Anforderung |
|---|---|
| NFR-30 | Erkenner als Plugins (gemeinsame Schnittstelle), damit neue Regeln ohne Kernänderung ergänzt werden können. |
| NFR-31 | Konfiguration (Policy, Listen, Muster) in YAML/CSV, nicht im Code. |
| NFR-32 | Testabdeckung Kernlogik ≥ 80 %; Fixtures nur mit synthetischen Protokollen (keine Echtdaten im Repository). |
| NFR-33 | Echtdaten-Ordner sind per `.gitignore` ausgeschlossen. |

### 4.5 Bedienbarkeit
| ID | Anforderung |
|---|---|
| NFR-40 | Oberfläche auf Deutsch (Schweizer Rechtschreibung, kein ß). |
| NFR-41 | Review eines typischen Protokolls in < 10 min für eine geübte Person. |

---

## 5. Architektur und Technologie (Vorschlag)

### 5.1 Komponenten
| Modul | Aufgabe | Technologie |
|---|---|---|
| `ingest` | DOCX entpacken, XML-Teile lesen, Textmodell mit Run-Offsets | `lxml`, `python-docx` |
| `structure` | Protokollabschnitte erkennen (Präsenz, Traktanden, Verteiler) | Regeln auf Absatzformaten + Text |
| `detect.rules` | Regex-Erkenner | `regex` |
| `detect.gazetteer` | Listen-Abgleich (fuzzy) | `pyahocorasick`, `rapidfuzz` |
| `detect.ner` | NER | `spaCy` (`de_core_news_lg`) bzw. `flair` |
| `detect.llm` (optional) | Zweitprüfung | lokales Modell über Ollama |
| `resolve` | Entitäten zusammenführen | eigene Logik + `rapidfuzz` |
| `policy` | Behandlung bestimmen | YAML (`pydantic`-validiert) |
| `fake` | Pseudodaten | `Faker` (de_CH) + eigene CH-Listen, HMAC-Ableitung |
| `neutralize` | Diskussionsbeiträge ins unpersönliche Passiv umschreiben | Regeln auf spaCy-Dependenzbaum + Verbliste |
| `write` | Ersetzen in Runs, Metadaten bereinigen, Bilder entfernen + Hinweis | `lxml` |
| `verify` | Leak-Check, Zweitscan, Bericht | eigene Logik |
| `store` | Korpus-Mapping, Entscheidungen | SQLite + Feldverschlüsselung (`cryptography`) |
| `ui` | Review-Oberfläche | `FastAPI` + schlanke Web-UI (lokal) oder `NiceGUI` |
| `cli` | Kommandozeile | `typer` |

### 5.2 Datenmodell (vereinfacht)
```
Document(id, source_path_hash, status)
Span(doc_id, part, paragraph_idx, start, end, text_hash)
Detection(span_id, type, source[rule|gazetteer|ner|llm|structure|user], confidence)
Entity(id, type[PERSON|ORG|FUNCTION|LOCATION|ADDRESS|DATE|DECISION_NO|VOTE|…], canonical_hash)
Mention(entity_id, span_id, variant[full|surname|title|genitive|…])
Mapping(entity_id, original_enc, pseudonym)
Decision(entity_id|span_id, action[confirm|reject|merge|split], scope[doc|corpus], user, ts)
```

### 5.3 Kritischer Punkt: Ersetzen in Word ohne Formatverlust
1. Absatz-Text aus allen `w:t`-Elementen zusammensetzen, Offset-Tabelle Zeichen → (Run, Position) merken.
2. Ersetzungen von hinten nach vorne anwenden (Offsets bleiben gültig).
3. Ersatztext in den ersten betroffenen Run schreiben, übrige betroffene Runs kürzen/entfernen.
4. Tabs, Zeilenumbrüche (`w:br`) und Felder als nicht ersetzbare Grenzen behandeln.
5. Gleiches Verfahren für Kopf-/Fusszeilen, Fussnoten, Tabellenzellen, Textfelder.

---

## 6. Beispiel (fiktiv)

**Vorher**
> Anwesend: Anna Muster, Gemeindepräsidentin · Beat Beispiel, Gemeindeschreiber
> **2024-117** Baugesuch; Peter Probst, Seeweg 3, 6999 Musterdorf
> Gemeinderat Hans Test im Ausstand. Der Gemeinderat hat am 3. Mai 2023 (GRB 2023-201) … beschliesst mit 4:1 Stimmen …
> Mitteilung an: Peter Probst, p.probst@mail.ch · Lisa Demo, Leiterin Bauabteilung

**Nachher (Modus „Pseudonymisiert“)**
> Anwesend: Carla Steiner, Ratsmitglied A · Marco Huber, Verwaltung A
> **2091-0588** Baugesuch; Urs Kälin, Lindenweg 12, 6999 Musterdorf *(Gemeinde bleibt, private Adresse ersetzt)*
> Rolf Gisi, Ratsmitglied D, im Ausstand. Der Gemeinderat hat am 9. April 2090 (GRB 2090-0233) … beschliesst mehrheitlich …
> Mitteilung an: Urs Kälin, u.kaelin@example.ch · Nina Rossi, Verwaltung C

**Nachher (Modus „Anonymisiert“)**
> Anwesend: [PERSON_01], Ratsmitglied A · [PERSON_02], Verwaltung A
> **[BESCHLUSS_117]** Baugesuch; [PERSON_03], [ADRESSE_01]
> [PERSON_04] im Ausstand. Der Gemeinderat hat im [DATUM] ([BESCHLUSS_REF_01]) … beschliesst [ABSTIMMUNG] …

**Diskussion und Bild (beide Modi)**
> Vorher: Vizepräsidentin Anna Muster erläutert, dass die Leistungsvereinbarung erfüllt ist. Sie ergänzt, dass … *(darunter ein Diagramm)*
> Nachher: Es wird erläutert, dass die Leistungsvereinbarung erfüllt ist. Es wird ergänzt, dass …
> [Bild entfernt]

---

## 7. Restrisiken und Grenzen
- **Re-Identifikation über Kontext:** Auch ohne Namen können seltene Sachverhalte (ein bestimmtes Bauprojekt, ein bekannter Anlass, ein Erbfall) eine Person erkennbar machen – besonders für Ortskundige. Da der Gemeindebezug bewusst erhalten bleibt (E-05) und Hochrisiko-Traktanden nicht entfernt werden (E-07), ist dieses Risiko **höher als bei voller Anonymisierung**. Für interne Tests ist das akzeptiert; für eine Weitergabe oder Veröffentlichung müssten E-05 und E-07 neu entschieden werden.
- **Öffentlich bekannte Fakten:** Behördenmitglieder sind öffentlich bekannt. Mit bekannter Gemeinde und Datum lässt sich aus „Ratsmitglied A“ und dem Ressort-Thema oft ableiten, wer gemeint ist. Die Rollen-Codes (E-06) erschweren das, verhindern es aber nicht.
- **KI-Dienst:** Werden die Ergebnisse an einen KI-Dienst ausserhalb des eigenen PCs gegeben, sollte dieser vertraglich keine Daten speichern oder zum Training verwenden (oder ein lokales Modell genutzt werden). Das Mapping verlässt den PC nie.
- **Pseudonymisiert ≠ anonym:** Solange das Mapping existiert, gelten die Daten rechtlich weiterhin als Personendaten.
- **Automatik ist nie vollständig:** Für eine Weitergabe nach aussen ist die Review (FR-70 ff.) zwingend.

---

## 8. Umsetzungsplan (Vorschlag)

| Phase | Inhalt | Ergebnis |
|---|---|---|
| **0 – Grundlagen** | Projektgerüst, synthetische Testprotokolle, Goldstandard annotieren (10 Echtprotokolle, lokal) | Messbasis |
| **1 – MVP CLI** ✅ | Ingest, Strukturregeln, Regex, Gazetteer, Platzhalter-Modus, Writer, Metadaten-Bereinigung, Bilder entfernen + Hinweis, Leak-Check, Bericht | `scan`/`run`/`verify` für DOCX – umgesetzt 01.12.2026, siehe README |
| **2 – Pseudonymisierung** ✅ | NER, Entitätsauflösung, Neutralisierung Diskussionsbeiträge, Pseudodaten-Generator, Beschlussnummern-Mapping, Korpus-Konsistenz, verschlüsseltes Mapping, Firmen (FR-47) | realistische Ausgabe über ganze Jahrgänge – umgesetzt 01.12.2026 |
| **3 – Review-UI** ✅ | Markierte Anzeige, Bestätigen/Korrigieren, Entitätsliste, Lernen | Freigabe-Workflow – umgesetzt 01.12.2026 (Befehl `review`) |
| **4 – Ausbau** | LLM-Zweitprüfung, Ortsbezug ersetzen (optional), PDF/OCR, JSON-Export | erweitert |

---

## 9. Offene Fragen
Keine offenen Fragen.

Ausstehend: Personenliste der Behördenmitglieder und Mitarbeitenden 2024–2026 (E-08).

---

## 10. Entscheide

| Nr. | Datum | Frage | Entscheid | Umgesetzt in |
|---|---|---|---|---|
| E-01 | 01.12.2026 | Bilder (z. B. Diagramme mit Gemeindedaten) | **Alle Bilder entfernen, mit Hinweis** `[Bild entfernt]` an ihrer Stelle. | FR-55 – FR-58, FR-46 |
| E-02 | 01.12.2026 | Diskussionsbeiträge | **Neutralisieren:** „Es wird erläutert …“ statt Zuordnung zu einer Person. | FR-24 – FR-28 |
| E-03 | 01.12.2026 | Interne Arbeitsnotizen mit Personaldaten | **Wie andere Personaldaten** behandeln (keine Sonderregel). | FR-18a |
| E-04 | 01.12.2026 | Verwendungszweck | **Interne Tests mit KI.** Standardmodus „Pseudonymisiert“. | A3, FR-30, Kap. 7 |
| E-05 | 01.12.2026 | Gemeindebezug ersetzen? | **Nein.** Gemeinde, Orte, öffentliche Gebäude bleiben; private Adressen werden weiterhin ersetzt. | FR-46 |
| E-06 | 01.12.2026 | Funktionen | **Verfremden zu Rollen-Codes** („Ratsmitglied A“). Annahme: analog „Verwaltung A“, „Kommissionsmitglied A“, „Person A“ für die übrigen Gruppen. | FR-41 |
| E-07 | 01.12.2026 | Hochrisiko-Traktanden | **Ersatznamen**, Traktandum bleibt erhalten. | FR-32 |
| E-08 | 01.12.2026 | Personenliste | **Wird später geliefert.** | A2 |
| E-09 | 01.12.2026 | Leere Vorlagen | **Überspringen** und im Bericht melden. | FR-04a |
| E-10 | 01.12.2026 | Oberfläche | **Browser-UI** auf dem eigenen PC (nur `127.0.0.1`). | FR-70 ff., NFR-04, Kap. 5.1 |
| E-11 | 01.12.2026 | Beträge und Konten | **Unverändert lassen.** IBAN/Bankverbindungen werden weiterhin ersetzt. | FR-48 |
