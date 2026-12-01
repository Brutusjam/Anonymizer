"""Lesen und Schreiben des DOCX-Pakets (ZIP mit XML-Teilen)."""
from __future__ import annotations

import io
import posixpath
import zipfile
from pathlib import Path

from lxml import etree

NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
    "ct": "http://schemas.openxmlformats.org/package/2006/content-types",
    "mc": "http://schemas.openxmlformats.org/markup-compatibility/2006",
    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "v": "urn:schemas-microsoft-com:vml",
    "cp": "http://schemas.openxmlformats.org/package/2006/metadata/core-properties",
    "dc": "http://purl.org/dc/elements/1.1/",
    "dcterms": "http://purl.org/dc/terms/",
    "ep": "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties",
    "vt": "http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes",
}


def q(prefix_tag: str) -> str:
    """'w:p' -> '{ns}p'"""
    prefix, tag = prefix_tag.split(":")
    return f"{{{NS[prefix]}}}{tag}"


XML_PARSER = etree.XMLParser(remove_blank_text=False, resolve_entities=False, huge_tree=True)


class Paket:
    """Ein DOCX im Speicher. XML-Teile werden bei Bedarf geparst und beim Speichern serialisiert."""

    def __init__(self, daten: dict[str, bytes], reihenfolge: list[str]):
        self.daten = daten
        self.reihenfolge = reihenfolge
        self._xml: dict[str, etree._Element] = {}

    @classmethod
    def oeffnen(cls, pfad: Path) -> "Paket":
        with zipfile.ZipFile(pfad) as z:
            namen = z.namelist()
            daten = {n: z.read(n) for n in namen}
        return cls(daten, namen)

    @classmethod
    def aus_bytes(cls, roh: bytes) -> "Paket":
        with zipfile.ZipFile(io.BytesIO(roh)) as z:
            namen = z.namelist()
            daten = {n: z.read(n) for n in namen}
        return cls(daten, namen)

    # ---- Teile -------------------------------------------------------------
    def namen(self) -> list[str]:
        return [n for n in self.reihenfolge if n in self.daten]

    def hat(self, name: str) -> bool:
        return name in self.daten

    def xml(self, name: str) -> etree._Element:
        if name not in self._xml:
            self._xml[name] = etree.fromstring(self.daten[name], XML_PARSER)
        return self._xml[name]

    def ist_xml(self, name: str) -> bool:
        return name.endswith(".xml") or name.endswith(".rels")

    def loeschen(self, name: str) -> None:
        self.daten.pop(name, None)
        self._xml.pop(name, None)
        rels = rels_name(name)
        if rels in self.daten:
            self.loeschen(rels)
        self._content_type_entfernen(name)

    def _content_type_entfernen(self, name: str) -> None:
        ct_name = "[Content_Types].xml"
        if ct_name not in self.daten:
            return
        ct = self.xml(ct_name)
        for o in ct.findall(q("ct:Override")):
            if o.get("PartName", "").lstrip("/") == name:
                ct.remove(o)

    # ---- Beziehungen -------------------------------------------------------
    def rels(self, teil: str) -> etree._Element | None:
        name = rels_name(teil)
        return self.xml(name) if name in self.daten else None

    def rel_ziel(self, teil: str, rel: etree._Element) -> str | None:
        """Absoluter Teilname des Ziels einer internen Beziehung."""
        if rel.get("TargetMode") == "External":
            return None
        ziel = rel.get("Target", "")
        if ziel.startswith("/"):
            return ziel.lstrip("/")
        basis = posixpath.dirname(teil)
        return posixpath.normpath(posixpath.join(basis, ziel))

    # ---- Speichern ---------------------------------------------------------
    def als_bytes(self) -> bytes:
        for name, root in self._xml.items():
            if name in self.daten:
                self.daten[name] = etree.tostring(
                    root, xml_declaration=True, encoding="UTF-8", standalone=True
                )
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            namen = self.namen()
            # [Content_Types].xml zuerst (Konvention)
            namen.sort(key=lambda n: 0 if n == "[Content_Types].xml" else 1)
            for n in namen:
                z.writestr(n, self.daten[n])
        return buf.getvalue()

    def speichern(self, pfad: Path) -> None:
        pfad.parent.mkdir(parents=True, exist_ok=True)
        pfad.write_bytes(self.als_bytes())


def rels_name(teil: str) -> str:
    d, f = posixpath.split(teil)
    return posixpath.join(d, "_rels", f + ".rels")


TEXT_TEILE_PRAEFIX = ("word/document", "word/header", "word/footer", "word/footnotes",
                      "word/endnotes", "word/comments")


def text_teile(paket: Paket) -> list[str]:
    """Alle Word-Teile mit Fliesstext."""
    return [n for n in paket.namen()
            if n.startswith(TEXT_TEILE_PRAEFIX) and n.endswith(".xml") and "/_rels/" not in n]


def ist_kopf_fuss(teil: str) -> bool:
    return teil.startswith(("word/header", "word/footer"))
