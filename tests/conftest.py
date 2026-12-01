"""Synthetische Testprotokolle – ausschliesslich fiktive Namen und Daten."""
from __future__ import annotations

import io
import struct
import zipfile
import zlib
from pathlib import Path

import pytest
from openpyxl import Workbook

from anonyminizer.config import Config

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NSDECL = (
    f'xmlns:w="{W}" '
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
    'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
    'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
    'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture" '
    'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
    'xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml" mc:Ignorable="w14"'
)


def png_bytes() -> bytes:
    def chunk(typ: bytes, daten: bytes) -> bytes:
        return struct.pack(">I", len(daten)) + typ + daten + struct.pack(">I", zlib.crc32(typ + daten))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\x00\xff\x00\x00")) + chunk(b"IEND", b""))


def run(text: str) -> str:
    return f'<w:r><w:t xml:space="preserve">{text}</w:t></w:r>'


def para(*inhalt: str, stil: str | None = None) -> str:
    ppr = f'<w:pPr><w:pStyle w:val="{stil}"/></w:pPr>' if stil else ""
    return f'<w:p w14:paraId="1A2B3C4D" w:rsidR="00ABCDEF">{ppr}{"".join(inhalt)}</w:p>'


TAB = "<w:r><w:tab/></w:r>"
BR = "<w:r><w:br/></w:r>"

BILD = (
    '<w:r><w:drawing><wp:inline><wp:docPr id="1" name="Bild 1" descr="Diagramm Musterdorf"/>'
    '<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
    '<pic:pic><pic:blipFill><a:blip r:embed="rIdBild"/></pic:blipFill></pic:pic>'
    '</a:graphicData></a:graphic></wp:inline></w:drawing></w:r>'
)


def standard_body() -> str:
    return "".join([
        para(run("Gemeinderat"), stil="Briefkopf"),
        para(run("Dorfplatz 1"), stil="Briefkopf"),
        para(run("Protokoll der 7. Sitzung des Gemeinderates vom 4. März 2091")),
        para(TAB, run("Anwesend:"), TAB, run("Anna Mus"), run("ter, Gemeindepräsidentin")),
        para(TAB, TAB, run("Beat Beispiel, Gemeindeschreiber")),
        para(TAB, run("Abwesend:"), TAB, run("Hans Test, Mitglied, (Ferien)")),
        para(run("2091-117 "), stil="Heading1"),
        para(run("Baugesuch; Peter Probst, Seeweg 3, 6999 Musterdorf")),
        para(run("Gemeinderat Hans Test im Ausstand.")),
        para(run("Der Gemeinderat hat am 3. Mai 2090 (GRB 2090-201) beschlossen. "
                 "Die Gemeindepräsidentin erläutert das Geschäft. GR Test war abwesend.")),
        para(run("Die Zahlung erfolgt auf IBAN CH93 0076 2011 6238 5295 7 an Peter Probst.")),
        para(run("Freitag, 22. März 2091: Rückfragen an Tel. 079 000 11 22 oder p.probst@example.org.")),
        para(run("Erben: Muster-Probst, Erika Johanna, geb. 01.02.1950, wohnhaft in Norwegen")),
        para(run("Der Gemeinderat beschliesst mit 4:1 Stimmen.")),
        para(BILD),
        para(TAB, run("Mitteilung an"), TAB, run("Peter Probst, Bauherr"), BR,
             run("Lisa Demo, Leiterin Bauabteilung"), BR, run("Amt für Raumplanung, info@example.org")),
        para(run("Schluss der Sitzung: 21:15 Uhr")),
    ])


def docx_bauen(pfad: Path, body: str | None = None, mit_kommentar: bool = True) -> Path:
    body = standard_body() if body is None else body
    if mit_kommentar:
        body += para('<w:commentRangeStart w:id="0"/>', run("Kommentierter Text"),
                     '<w:commentRangeEnd w:id="0"/>',
                     '<w:r><w:commentReference w:id="0"/></w:r>')
        body += para('<w:del w:id="5" w:author="Anna Muster"><w:r><w:delText>gelöscht Probst</w:delText></w:r></w:del>',
                     '<w:ins w:id="6" w:author="Anna Muster">' + run("eingefügt") + "</w:ins>")
    document = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {NSDECL}><w:body>{body}<w:sectPr/></w:body></w:document>'
    ct = ('<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/>'
          '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
          '<Override PartName="/word/comments.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml"/>'
          '<Override PartName="/word/settings.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml"/>'
          '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
          '</Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
            '</Relationships>')
    doc_rels = ('<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rIdBild" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/image1.png"/>'
                '<Relationship Id="rIdKom" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments" Target="comments.xml"/>'
                '<Relationship Id="rIdSet" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/settings" Target="settings.xml"/>'
                '<Relationship Id="rIdMail" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" Target="mailto:p.probst@example.org" TargetMode="External"/>'
                '</Relationships>')
    comments = (f'<?xml version="1.0" encoding="UTF-8"?><w:comments {NSDECL}>'
                '<w:comment w:id="0" w:author="Beat Beispiel"><w:p><w:r><w:t>Bitte prüfen, Peter Probst</w:t></w:r></w:p></w:comment></w:comments>')
    settings = (f'<?xml version="1.0" encoding="UTF-8"?><w:settings {NSDECL}>'
                '<w:docVars><w:docVar w:name="Ersteller" w:val="Beat Beispiel"/></w:docVars>'
                '<w:rsids><w:rsidRoot w:val="00ABCDEF"/></w:rsids></w:settings>')
    core = ('<?xml version="1.0" encoding="UTF-8"?><cp:coreProperties '
            'xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>6999 Musterdorf</dc:title>'
            '<dc:creator>Muster, Anna</dc:creator><cp:lastModifiedBy>Beat Beispiel</cp:lastModifiedBy>'
            '<cp:revision>89</cp:revision></cp:coreProperties>')
    pfad.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(pfad, "w") as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", document)
        z.writestr("word/_rels/document.xml.rels", doc_rels)
        z.writestr("word/comments.xml", comments)
        z.writestr("word/settings.xml", settings)
        z.writestr("word/media/image1.png", png_bytes())
        z.writestr("docProps/core.xml", core)
    return pfad


def personenliste_bauen(pfad: Path) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = "Räte und Kommissionen"
    ws.append(["Gremium", "Funktion", "Name", "Vorname"])
    ws.append(["Gemeinderat", "Präsidentin", "Muster", "Anna"])
    ws.append(["Gemeinderat", "Mitglied", "Test", "Hans"])
    ws.append(["Gemeinderat", "Gemeindeschreiber", "Beispiel", "Beat"])
    ws.append(["Baukommission", "Mitglied", "Kommissar", "Karl"])
    ws.append(["Baukommission", "Mitglied", "Von Bergen", "Theo"])
    ws2 = wb.create_sheet("Verwaltungspersonal")
    ws2.append(["Abteilung", "Funktion", "Name", "Vorname"])
    ws2.append(["Bauabteilung", "Leiterin Bauabteilung", "Demo", "Lisa"])
    ws2.append(["Kanzlei", "Sachbearbeiterin", "Freitag", "Jana"])
    pfad.parent.mkdir(parents=True, exist_ok=True)
    wb.save(pfad)
    return pfad


@pytest.fixture
def config(tmp_path: Path) -> Config:
    """Phase-1-Verhalten: Platzhalter, ohne NER und Firmen."""
    liste = personenliste_bauen(tmp_path / "privat" / "personen.xlsx")
    return Config(basis=tmp_path, personenliste=liste,
                  schluessel_pfad=tmp_path / "privat" / "schluessel.key",
                  rollen_pfad=tmp_path / "privat" / "rollen.json",
                  modus="platzhalter", ner_modell=None, firmen=False)


@pytest.fixture
def config_pseudo(tmp_path: Path) -> Config:
    """Phase 2: Pseudonyme, Firmen; NER nur wenn das Modell installiert ist."""
    from anonyminizer import ner
    liste = personenliste_bauen(tmp_path / "privat" / "personen.xlsx")
    modell = "de_core_news_lg" if ner.verfuegbar("de_core_news_lg") else None
    return Config(basis=tmp_path, personenliste=liste,
                  schluessel_pfad=tmp_path / "privat" / "schluessel.key",
                  rollen_pfad=tmp_path / "privat" / "rollen.json",
                  zuordnung_pfad=tmp_path / "privat" / "zuordnung.bin",
                  modus="pseudonym", ner_modell=modell, firmen=True)
