"""Phase 2: Pseudonyme, Neutralisierung, Zuordnungstabelle, Firmen, NER (nur fiktive Daten)."""
from __future__ import annotations

import re
import zipfile
from pathlib import Path

import pytest

from anonyminizer import ner
from anonyminizer.erkennung import iban_finden, iban_gueltig
from anonyminizer.pipeline import Lauf
from anonyminizer.pseudo import VORNAMEN_W
from anonyminizer.zuordnung import Zuordnung

from conftest import TAB, BR, docx_bauen, para, run
from test_anonymisierung import _dokument_text, _text


def _lauf(config, tmp_path, quelle: Path, zuordnung=None):
    lauf = Lauf(config, zuordnung=zuordnung)
    lauf.ernten([quelle])
    ziel = tmp_path / "aus" / quelle.name
    b = lauf.datei(quelle, ziel)
    return lauf, b, Path(b.get("ausgabe", ziel))


def test_pseudonyme_realistisch_und_konsistent(config_pseudo, tmp_path):
    quelle = docx_bauen(tmp_path / "ein" / "p.docx")
    lauf, bericht, ziel = _lauf(config_pseudo, tmp_path, quelle)
    assert bericht["status"] == "ok", bericht["pruefung"]
    alles, doc = _text(ziel), _dokument_text(ziel)
    for verboten in ["Anna Muster", "Peter Probst", "Probst", "Hans Test", "Lisa Demo",
                     "Seeweg 3", "01.02.1950", "2091-117", "2090-201", "p.probst", "Erika Johanna"]:
        assert verboten not in alles, verboten
    assert "[PERSON" not in doc   # keine Platzhalter mehr
    # Präsenzliste: „Vorname Nachname, Ratsmitglied A“; Geschlecht bleibt erhalten
    m = re.search(r"Anwesend:\t(\w+) [\w-]+, Ratsmitglied [A-Z]", doc)
    assert m and m.group(1) in VORNAMEN_W, doc[:300]
    # gleiche Person -> gleiches Pseudonym (Titel, Fliesstext, Verteiler)
    probst = re.search(r"Baugesuch; (\w+ [\w-]+),", doc).group(1)
    assert doc.count(probst) >= 3
    # Beschlussnummer: gleiches Jahr, andere Nummer; IBAN mit gültiger Prüfziffer
    assert re.search(r"^2091-\d+", doc, re.M)
    (s, e), = iban_finden(doc)
    assert iban_gueltig(doc[s:e].replace(" ", ""))
    # Datum verschoben, Format erhalten
    assert re.search(r"geb\. \d{2}\.\d{2}\.\d{4}", doc)


def test_neutralisierung(config_pseudo, tmp_path):
    body = (para(TAB, run("Anwesend:"), TAB, run("Anna Muster, Gemeindepräsidentin"), BR)
            + para(run("2091-20"), stil="Heading1")
            + para(run("Gemeindepräsidentin Anna Muster erläutert, dass die Frist läuft. "
                       "Sie ergänzt, dass ein Gesuch vorliegt."))
            + para(run("Die RGPK fragt nach dem Stand. Hans Test hält fest, dass alles bereit ist."))
            + para(run("Die Gemeindepräsidentin weist darauf hin, dass die Kosten steigen."))
            + para(run("Hans Test erläutert das Geschäft. Anna Muster informiert Peter Probst über den Stand."))
            + para(run("Anna Muster orientiert den GR über die ersten Ergebnisse. "
                       "Hans Test erläutert die Unterlagen.")))
    quelle = docx_bauen(tmp_path / "ein" / "n.docx", body=body, mit_kommentar=False)
    _, bericht, ziel = _lauf(config_pseudo, tmp_path, quelle)
    doc = _dokument_text(ziel)
    assert "Es wird erläutert, dass die Frist läuft." in doc
    assert "Es wird ergänzt, dass ein Gesuch vorliegt." in doc
    assert "Die RGPK fragt nach dem Stand." in doc            # Gremium bleibt Sprecher
    assert "Es wird festgehalten, dass alles bereit ist." in doc
    assert "Es wird darauf hingewiesen, dass die Kosten steigen." in doc
    assert "Das Geschäft wird erläutert." in doc                    # Objekt wird Subjekt
    assert "Der GR wird über die ersten Ergebnisse informiert." in doc
    assert "erläutert die Unterlagen." in doc                        # „die“ unklar: nicht umgeschrieben
    assert "Muster" not in doc and "Test" not in doc and "Probst" not in doc   # Name im Objekt: kein Leck
    assert bericht["ersetzungen"].get("NEUTRAL", 0) == 6


def test_zuordnung_verschluesselt(tmp_path):
    pfad = tmp_path / "z.bin"
    z = Zuordnung(pfad, "geheim-123")
    z.setzen("person", "anna muster", [["Lea"], "Brunner"])
    assert z.speichern()
    roh = pfad.read_bytes()
    assert b"Brunner" not in roh and b"anna" not in roh
    assert Zuordnung.oeffnen(pfad, "geheim-123").holen("person", "anna muster") == [["Lea"], "Brunner"]
    with pytest.raises(Exception):
        Zuordnung.oeffnen(pfad, "falsch")
    assert z.vernichten() and not pfad.exists()


def test_zuordnung_zeilen_fuer_ansicht(tmp_path):
    z = Zuordnung(tmp_path / "z.bin", "pw")
    z.setzen("person", "anna muster", [["Lea"], "Brunner"])
    z.setzen("beschluss", "2091-117", "2091-305")
    z.setzen("E-MAIL", "p.probst@example.org", "kontakt.wyss@example.ch")
    alle = z.zeilen()
    assert ("Person", "Anna Muster", "Lea Brunner") in alle
    assert ("Beschlussnummer", "2091-117", "2091-305") in alle
    assert z.zeilen("brunner") == [("Person", "Anna Muster", "Lea Brunner")]
    assert z.zeilen("gibtsnicht") == []


def test_zuordnung_macht_pseudonyme_ueber_laeufe_stabil(config_pseudo, tmp_path):
    quelle = docx_bauen(tmp_path / "ein" / "s.docx")
    z1 = Zuordnung(config_pseudo.zuordnung_pfad, "pw")
    l1, _, ziel1 = _lauf(config_pseudo, tmp_path, quelle, z1)
    assert l1.ersetzer.abschliessen()
    text1 = _dokument_text(ziel1)
    z2 = Zuordnung.oeffnen(config_pseudo.zuordnung_pfad, "pw")
    assert z2.statistik().get("person", 0) >= 4
    _, _, ziel2 = _lauf(config_pseudo, tmp_path, quelle, z2)
    assert _dokument_text(ziel2) == text1


def test_firmen(config_pseudo, tmp_path):
    body = (para(run("2091-21"), stil="Heading1")
            + para(run("Der Auftrag geht an die Quandt + Söhne Architekten AG, die Offerte der SBB AG liegt vor.")))
    quelle = docx_bauen(tmp_path / "ein" / "f.docx", body=body, mit_kommentar=False)
    _, _, ziel = _lauf(config_pseudo, tmp_path, quelle)
    doc = _dokument_text(ziel)
    assert "Quandt" not in doc and "Söhne" not in doc
    assert re.search(r"an die [\w ]+ Architekten AG,", doc)
    assert "SBB AG" in doc


def test_beschlussnummern_reihenfolge(config_pseudo, tmp_path):
    body = (para(run("2091-30"), stil="Heading1") + para(run("Bezug auf GRB 2091-31 und GRB 2091-29."))
            + para(run("2091-31"), stil="Heading1"))
    quelle = docx_bauen(tmp_path / "ein" / "b.docx", body=body, mit_kommentar=False)
    _, _, ziel = _lauf(config_pseudo, tmp_path, quelle)
    doc = _dokument_text(ziel)
    n30 = int(re.search(r"^2091-(\d+)", doc, re.M).group(1))
    refs = [int(x) for x in re.findall(r"GRB 2091-(\d+)", doc)]
    n31_kopf = int(re.findall(r"^2091-(\d+)", doc, re.M)[1])
    assert refs[0] == n31_kopf                       # Verweis zeigt aufs richtige Traktandum
    assert refs[1] < n30 < n31_kopf                  # Reihenfolge erhalten


def test_textfeld_fallback_und_organisation(config_pseudo, tmp_path):
    textfeld = (
        '<w:r><mc:AlternateContent><mc:Choice Requires="wps"><w:drawing><wp:inline>'
        '<a:graphic><a:graphicData uri="http://schemas.microsoft.com/office/word/2010/wordprocessingShape">'
        '<w:txbxContent>' + para(run("Kontakt: Peter Probst")) + '</w:txbxContent>'
        '</a:graphicData></a:graphic></wp:inline></w:drawing></mc:Choice>'
        '<mc:Fallback><w:pict><w:txbxContent>' + para(run("Kontakt: Peter Probst"))
        + '</w:txbxContent></w:pict></mc:Fallback></mc:AlternateContent></w:r>')
    body = (para(run("2091-50"), stil="Heading1") + para(textfeld)
            + para(TAB, run("Mitteilung an"), TAB, run("Musikschule Uri, Leiter Kurse"))
            + para(run("Das Fest im Kanton Uri war gut besucht.")))
    quelle = docx_bauen(tmp_path / "ein" / "tf.docx", body=body, mit_kommentar=False)
    _, bericht, ziel = _lauf(config_pseudo, tmp_path, quelle)
    assert bericht["status"] == "ok", bericht["pruefung"]
    alles = _text(ziel)
    assert "Probst" not in alles                       # auch in der Fallback-Kopie ersetzt
    assert "Musikschule Uri" in _dokument_text(ziel) and "Kanton Uri" in _dokument_text(ziel)


def test_name_mit_praefix(config_pseudo, tmp_path):
    body = (para(run("2091-51"), stil="Heading1")
            + para(run("Das Gesuch von Lukas Auf der Halde liegt vor. Auf die Vorschläge wird eingegangen. "
                       "Herr Auf der Halde ist einverstanden.")))
    quelle = docx_bauen(tmp_path / "ein" / "pr.docx", body=body, mit_kommentar=False)
    _, _, ziel = _lauf(config_pseudo, tmp_path, quelle)
    doc = _dokument_text(ziel)
    assert "Halde" not in doc
    assert "Auf die Vorschläge wird eingegangen." in doc     # Satzanfang bleibt


@pytest.mark.skipif(not ner.verfuegbar("de_core_news_lg"), reason="spaCy-Modell nicht installiert")
def test_ner_findet_unbekannte_person(config_pseudo, tmp_path):
    body = (para(run("2091-40"), stil="Heading1")
            + para(run("Der Festivalleiter Ingo Raab hat die Verträge unterzeichnet. "
                       "Laut Raab ist die Abrechnung vollständig.")))
    quelle = docx_bauen(tmp_path / "ein" / "ner.docx", body=body, mit_kommentar=False)
    _, _, ziel = _lauf(config_pseudo, tmp_path, quelle)
    assert "Raab" not in _dokument_text(ziel)
