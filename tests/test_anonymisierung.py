from __future__ import annotations

import re
import zipfile
from pathlib import Path

from lxml import etree

from anonyminizer.docxpkg import Paket
from anonyminizer.erkennung import iban_finden, iban_gueltig
from anonyminizer.pipeline import Lauf
from anonyminizer.textmodel import einheiten, ersetzen, normalisieren

from conftest import BR, NSDECL, TAB, docx_bauen, para, run


def _text(pfad: Path) -> str:
    with zipfile.ZipFile(pfad) as z:
        teile = {n: z.read(n).decode("utf-8") for n in z.namelist() if n.endswith((".xml", ".rels"))}
    return "\n".join(teile.values())


def _dokument_text(pfad: Path) -> str:
    p = Paket.oeffnen(pfad)
    return "\n".join(e.text for e in einheiten("word/document.xml", p.xml("word/document.xml")))


def _lauf(config, tmp_path, quelle: Path):
    lauf = Lauf(config)
    lauf.ernten([quelle])
    ziel = tmp_path / "aus" / quelle.name
    return lauf, lauf.datei(quelle, ziel), ziel


# ---- Textmodell --------------------------------------------------------------
def test_ersetzen_ueber_run_grenzen():
    xml = f'<w:document {NSDECL}><w:body>{para(run("Anna Mus"), run("ter, Präsidentin"))}</w:body></w:document>'
    root = etree.fromstring(xml.encode())
    e = einheiten("word/document.xml", root)[0]
    assert e.text == "Anna Muster, Präsidentin"
    ersetzen(e, [(0, 11, "[PERSON]")])
    ts = [t.text for t in root.iter(f"{{{'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}}}t")]
    assert ts == ["[PERSON]", ", Präsidentin"]


def test_normalisierung_nfd_umlaut():
    text = "Herr Müller"           # zerlegter Umlaut
    norm, starts, endes = normalisieren(text)
    assert norm == "Herr Müller"
    i = norm.index("Müller")
    assert text[starts[i]:endes[i + len("Müller") - 1]] == "Müller"


def test_iban_tolerant_und_pruefziffer():
    t = "Konto CH930076 2011 6238 5295 7, Bank"
    (s, e), = iban_finden(t)
    assert t[s:e].replace(" ", "") == "CH9300762011623852957"
    assert not iban_gueltig("CH9300762011623852958")


# ---- Ende-zu-Ende ------------------------------------------------------------
def test_ende_zu_ende(config, tmp_path):
    quelle = docx_bauen(tmp_path / "ein" / "Protokoll der 7. Sitzung.docx")
    lauf, bericht, ziel = _lauf(config, tmp_path, quelle)
    assert bericht["status"] == "ok", bericht
    alles = _text(ziel)
    doc = _dokument_text(ziel)

    # Keine Klarnamen, Kontakte, IBAN irgendwo im Paket
    for verboten in ["Anna Muster", "Muster, Anna", "Beat Beispiel", "Peter Probst", "Probst",
                     "Hans Test", "Lisa Demo", "p.probst", "079 000 11 22", "CH93",
                     "Seeweg 3", "01.02.1950", "2091-117", "2090-201", "4:1 Stimmen",
                     "Erika Johanna"]:
        assert verboten not in alles, verboten

    # Rollen-Codes (E-06) und Platzhalter
    assert re.search(r"\[PERSON_[0-9A-F]{6}\], Ratsmitglied [A-Z]", doc)
    assert re.search(r"\[PERSON_[0-9A-F]{6}\], Verwaltung [A-Z]", doc)
    assert "Ratsmitglied" in doc and "Gemeindepräsidentin" not in doc
    assert "GRB [BESCHLUSS_" in doc
    # Gemeindebezug bleibt (E-05), Briefkopf unverändert, Wochentag bleibt
    assert "Musterdorf" in doc and "Dorfplatz 1" in doc and "Freitag, 22. März 2091" in doc
    # Bild entfernt, mit Hinweis (E-01)
    assert "[Bild entfernt]" in doc
    with zipfile.ZipFile(ziel) as z:
        namen = z.namelist()
    assert "word/media/image1.png" not in namen
    assert "word/comments.xml" not in namen
    # Metadaten
    assert "docVar" not in alles and "rsid" not in alles and "<cp:revision>1<" in alles
    assert "mailto:" not in alles
    # Änderungsverfolgung: gelöschter Text weg, Einfügung übernommen
    assert "gelöscht" not in alles and "eingefügt" in doc
    # Original unverändert
    assert "Peter Probst" in _text(quelle)


def test_gleiche_person_gleicher_platzhalter(config, tmp_path):
    quelle = docx_bauen(tmp_path / "ein" / "a.docx")
    _, _, ziel = _lauf(config, tmp_path, quelle)
    doc = _dokument_text(ziel)
    # „Peter Probst, Bauherr“ im Verteiler -> Platzhalter + Rollen-Code für Externe
    ids = re.findall(r"\[PERSON_([0-9A-F]{6})\], Person [A-Z]", doc)
    assert ids
    # Peter Probst kommt im Titel, im Text und im Verteiler vor – immer dieselbe ID
    assert doc.count(f"[PERSON_{ids[0]}]") >= 3


def test_leere_vorlage_wird_uebersprungen(config, tmp_path):
    body = para(run("Gemeinderat"), stil="Briefkopf") + para(run("Protokoll der  vom  ")) + para(run("Ort:"))
    quelle = docx_bauen(tmp_path / "ein" / "leer.docx", body=body, mit_kommentar=False)
    lauf = Lauf(config)
    b = lauf.datei(quelle, tmp_path / "aus" / "leer.docx")
    assert b["status"] == "leer"
    assert not (tmp_path / "aus" / "leer.docx").exists()


def test_vorname_allein_und_titel(config, tmp_path):
    body = (para(TAB, run("Anwesend:"), TAB, run("Anna Muster, Gemeindepräsidentin"))
            + para(run("2091-5"), stil="Heading1")
            + para(run("Da Jana nur 80 % arbeitet, übernimmt GR Muster die Aufgabe."))
            + para(TAB, run("Mitteilung an"), TAB, run("Jana Freitag, Sachbearbeiterin"), BR, run("Kanzlei")))
    quelle = docx_bauen(tmp_path / "ein" / "b.docx", body=body, mit_kommentar=False)
    _, bericht, ziel = _lauf(config, tmp_path, quelle)
    doc = _dokument_text(ziel)
    assert "Jana" not in doc and "Muster" not in doc
    assert re.search(r"Ratsmitglied [A-Z] \[PERSON_", doc)


def test_spaeter_bekannte_person_und_adressen(config, tmp_path):
    body = (para(TAB, run("Anwesend:"), TAB, run("Anna Muster, Gemeindepräsidentin"))
            + para(run("2091-9 Erbschaft"), stil="Heading1")
            + para(run("Zuschrift von Zora Quandt, Seeweg 18B, 6999 Musterdorf."))
            + para(run("Im Jahr 2090 wurde im Budget 2091 die Variante 1.1 gewählt."))
            + para(run("Erben: Quandt Zora, Geb. 3. Mai 1960, wohnhaft Seeweg 18B, 6999 Musterdorf"))
            + para(run("Liegenschaft Hofstatt 9 und Seeweg 18B.")))
    quelle = docx_bauen(tmp_path / "ein" / "d.docx", body=body, mit_kommentar=False)
    _, bericht, ziel = _lauf(config, tmp_path, quelle)
    assert bericht["status"] == "ok", bericht["pruefung"]
    doc = _dokument_text(ziel)
    assert "Zora" not in doc and "Quandt" not in doc and "18B" not in doc
    assert "3. Mai 1960" not in doc
    assert "Im Jahr 2090 wurde im Budget 2091 die Variante 1.1" in doc   # keine Fehlerkennung
    assert "Musterdorf" in doc


def test_namenspartikel(config, tmp_path):
    body = (para(run("2091-12"), stil="Heading1")
            + para(run("Personelles; Antrag Theo von Bergen"), stil="Heading1")
            + para(run("Das Gesuch von Theo von Bergen wird bewilligt.")))
    quelle = docx_bauen(tmp_path / "ein" / "e.docx", body=body, mit_kommentar=False)
    _, bericht, ziel = _lauf(config, tmp_path, quelle)
    assert bericht["status"] == "ok", bericht["pruefung"]
    assert "Bergen" not in _dokument_text(ziel)


def test_initiale_rufname_vorname_parzelle(config, tmp_path):
    body = (para(run("2091-13"), stil="Heading1")
            + para(run("Gemäss Auskunft des Präsidenten R. Quell ist das Projekt wirtschaftlich."))
            + para(run("Die Aufgaben gehen an Lisi Demo und an Vitus über. Vitus' Aufgaben enden."))
            + para(run("Villa Seeblick, L736.1201, ist geschützt. Beim Mehrzweckgebäude Werner Test prüfen.")))
    quelle = docx_bauen(tmp_path / "ein" / "f.docx", body=body, mit_kommentar=False)
    _, bericht, ziel = _lauf(config, tmp_path, quelle)
    doc = _dokument_text(ziel)
    for weg in ("Quell", "Lisi", "Vitus", "L736"):
        assert weg not in doc, weg
    assert "Gemäss Auskunft des Präsidenten" in doc and "Villa Seeblick" in doc


def test_liste_hat_vorrang_bei_gruppe(config, tmp_path):
    body = (para(TAB, run("Anwesend:"), TAB, run("Beat Beispiel, Gemeindeschreiber"))
            + para(run("2091-14"), stil="Heading1")
            + para(TAB, run("Mitteilung an"), TAB, run("Beat Beispiel, Gemeinderat")))
    quelle = docx_bauen(tmp_path / "ein" / "g.docx", body=body, mit_kommentar=False)
    _, _, ziel = _lauf(config, tmp_path, quelle)
    doc = _dokument_text(ziel)
    assert "Verwaltung" in doc and "Ratsmitglied" not in doc


def test_praesenzliste_uebersteuert_liste(config, tmp_path):
    # Karl Kommissar ist laut Liste Kommissionsmitglied, sass damals aber im Gemeinderat
    body = (para(TAB, run("Anwesend:"), TAB, run("Karl Kommissar, Gemeindepräsident"))
            + para(run("2091-15"), stil="Heading1"))
    quelle = docx_bauen(tmp_path / "ein" / "h.docx", body=body, mit_kommentar=False)
    _, _, ziel = _lauf(config, tmp_path, quelle)
    assert re.search(r"\], Ratsmitglied [A-Z]", _dokument_text(ziel))


def test_leak_check_blockiert(config, tmp_path):
    from anonyminizer.pruefung import pruefen
    quelle = docx_bauen(tmp_path / "ein" / "c.docx")
    erg = pruefen(Paket.oeffnen(quelle), [("PERSON", "Peter Probst")], None)
    assert erg.blockiert
