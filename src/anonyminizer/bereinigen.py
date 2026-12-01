"""Paket-Bereinigung: Metadaten, Kommentare, Änderungsverfolgung, Bilder, Hyperlinks (FR-05, FR-51, FR-55 ff.)."""
from __future__ import annotations

import re
from collections import Counter

from lxml import etree

from .docxpkg import NS, Paket, ist_kopf_fuss, q, rels_name, text_teile
from .textmodel import XML_SPACE

REL_TYP = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
PKG_REL = "http://schemas.openxmlformats.org/package/2006/relationships/metadata/"
BILD_REL_TYPEN = ("image", "oleObject", "chart", "diagramData", "diagramLayout", "diagramQuickStyle",
                  "diagramColors", "diagramDrawing", "package", "hdphoto", "video", "audio", "media")
R_ATTR = re.compile(r"^\{%s\}" % re.escape(NS["r"]))
W14 = "http://schemas.microsoft.com/office/word/2010/wordml"


def bereinigen(paket: Paket, hinweis: str, hinweis_kopfzeile: bool) -> Counter:
    stat: Counter = Counter()
    for teil in text_teile(paket):
        root = paket.xml(teil)
        stat["kommentar_marken"] += _kommentarmarken(root)
        stat["aenderungen"] += _aenderungen(root)
        _rsid_entfernen(root)
        stat["bilder"] += _bilder(root, hinweis if (hinweis_kopfzeile or not ist_kopf_fuss(teil)) else None)
        stat["links"] += _mailto_links(paket, teil)
    _ungenutzte_rels(paket)
    stat["teile_entfernt"] += _teile_entfernen(paket)
    _settings(paket)
    _eigenschaften(paket)
    return stat


# ---- Kommentare -------------------------------------------------------------
def _kommentarmarken(root: etree._Element) -> int:
    n = 0
    for tag in ("w:commentRangeStart", "w:commentRangeEnd"):
        for el in list(root.iter(q(tag))):
            el.getparent().remove(el)
            n += 1
    for ref in list(root.iter(q("w:commentReference"))):
        run = ref.getparent()
        if run is not None and run.tag == q("w:r"):
            run.getparent().remove(run)
        else:
            ref.getparent().remove(ref)
        n += 1
    return n


# ---- Änderungsverfolgung ----------------------------------------------------
def _aenderungen(root: etree._Element) -> int:
    n = 0
    for tag in ("w:del", "w:moveFrom", "w:moveFromRangeStart", "w:moveFromRangeEnd",
                "w:moveToRangeStart", "w:moveToRangeEnd", "w:rPrChange", "w:pPrChange",
                "w:sectPrChange", "w:tblPrChange", "w:trPrChange", "w:tcPrChange",
                "w:tblGridChange", "w:numberingChange", "w:cellIns", "w:cellDel", "w:cellMerge"):
        for el in list(root.iter(q(tag))):
            parent = el.getparent()
            if parent is not None:
                parent.remove(el)
                n += 1
    for tag in ("w:ins", "w:moveTo"):
        for el in list(root.iter(q(tag))):
            parent = el.getparent()
            if parent is None:
                continue
            if parent.tag == q("w:rPr"):   # Marke am Absatzzeichen
                parent.remove(el)
                n += 1
                continue
            idx = parent.index(el)
            for kind in list(el):
                parent.insert(idx, kind)
                idx += 1
            parent.remove(el)
            n += 1
    return n


def _rsid_entfernen(root: etree._Element) -> None:
    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        for a in list(el.attrib):
            lokal = etree.QName(a).localname
            if lokal.startswith("rsid") or (etree.QName(a).namespace == W14 and lokal in ("paraId", "textId")):
                del el.attrib[a]


# ---- Bilder -----------------------------------------------------------------
def _ist_bild(el: etree._Element) -> bool:
    if el.tag == q("w:object"):
        return True
    if el.tag == q("w:drawing"):
        # Formen mit Textfeld (ohne Bild) behalten – deren Text wird normal anonymisiert
        hat_text = any(x.tag == q("w:txbxContent") for x in el.iter())
        hat_bild = any(etree.QName(x).localname in ("blip", "chart", "relIds", "pic")
                       for x in el.iter() if isinstance(x.tag, str))
        return hat_bild or not hat_text
    if el.tag == q("w:pict"):
        hat_text = any(x.tag == q("w:txbxContent") for x in el.iter())
        hat_bild = any(x.tag == q("v:imagedata") for x in el.iter())
        return hat_bild or not hat_text
    return False


def _bilder(root: etree._Element, hinweis: str | None) -> int:
    n = 0
    kandidaten = [el for el in root.iter(q("w:drawing"), q("w:pict"), q("w:object")) if _ist_bild(el)]
    # verschachtelte (z. B. pict in object) nur einmal
    ids = {id(el) for el in kandidaten}
    kandidaten = [el for el in kandidaten if not any(id(a) in ids for a in el.iterancestors())]
    for el in kandidaten:
        # mc:AlternateContent als Ganzes entfernen, falls das Bild darin steckt
        ziel = el
        for a in el.iterancestors():
            if a.tag == q("mc:AlternateContent"):
                ziel = a
                break
            if a.tag == q("w:r"):
                break
        run = ziel.getparent()
        if run is None:
            continue
        idx = run.index(ziel)
        run.remove(ziel)
        n += 1
        if hinweis is None:
            continue
        if run.tag == q("w:r") and not _hinweis_davor(run, hinweis):
            t = etree.Element(q("w:t"))
            t.text = hinweis
            t.set(XML_SPACE, "preserve")
            run.insert(idx, t)
    return n


def _hinweis_davor(run: etree._Element, hinweis: str) -> bool:
    """Steht direkt davor (im selben Absatz) schon ein Hinweis? Dann keinen zweiten setzen."""
    for t in run.iter(q("w:t")):
        if t.text == hinweis:
            return True
    prev = run.getprevious()
    while prev is not None:
        texte = [t.text or "" for t in prev.iter(q("w:t"))]
        if any(x.strip() for x in texte):
            return texte[-1] == hinweis
        prev = prev.getprevious()
    return False


# ---- Hyperlinks -------------------------------------------------------------
def _mailto_links(paket: Paket, teil: str) -> int:
    rels = paket.rels(teil)
    if rels is None:
        return 0
    entfernen = {r.get("Id") for r in rels if r.get("TargetMode") == "External"
                 and r.get("Target", "").lower().startswith("mailto:")}
    if not entfernen:
        return 0
    root = paket.xml(teil)
    n = 0
    for h in list(root.iter(q("w:hyperlink"))):
        if h.get(q("r:id")) in entfernen:
            parent = h.getparent()
            idx = parent.index(h)
            for kind in list(h):
                parent.insert(idx, kind)
                idx += 1
            parent.remove(h)
            n += 1
    for r in list(rels):
        if r.get("Id") in entfernen:
            rels.remove(r)
    return n


# ---- Beziehungen und Teile ----------------------------------------------------
def _referenzierte_ids(root: etree._Element) -> set[str]:
    ids = set()
    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        for a, v in el.attrib.items():
            if R_ATTR.match(a):
                ids.add(v)
    return ids


def _ungenutzte_rels(paket: Paket) -> None:
    """Bild-/Objekt-Beziehungen ohne Referenz entfernen, verwaiste Teile löschen."""
    for teil in text_teile(paket):
        rels = paket.rels(teil)
        if rels is None:
            continue
        benutzt = _referenzierte_ids(paket.xml(teil))
        for r in list(rels):
            typ = r.get("Type", "").rsplit("/", 1)[-1]
            if typ in BILD_REL_TYPEN and r.get("Id") not in benutzt:
                rels.remove(r)
    _verwaiste_loeschen(paket)


def _alle_ziele(paket: Paket) -> set[str]:
    ziele = set()
    for name in paket.namen():
        if not name.endswith(".rels"):
            continue
        quelle = _quelle_von_rels(name)
        for r in paket.xml(name):
            z = paket.rel_ziel(quelle, r)
            if z:
                ziele.add(z)
    return ziele


def _quelle_von_rels(rels: str) -> str:
    d, f = rels.rsplit("/_rels/", 1) if "/_rels/" in rels else ("", rels.split("_rels/", 1)[1])
    f = f[: -len(".rels")]
    return f"{d}/{f}" if d else f


def _verwaiste_loeschen(paket: Paket) -> None:
    for _ in range(5):
        ziele = _alle_ziele(paket)
        geloescht = False
        for name in list(paket.namen()):
            if name.startswith(("word/media/", "word/embeddings/", "word/charts/", "word/diagrams/")) \
                    and "/_rels/" not in name and name not in ziele:
                paket.loeschen(name)
                geloescht = True
        if not geloescht:
            break


def _rel_entfernen(paket: Paket, quelle: str, typ_endung: str) -> list[str]:
    rels = paket.rels(quelle) if quelle else (paket.xml("_rels/.rels") if paket.hat("_rels/.rels") else None)
    if rels is None:
        return []
    ziele = []
    for r in list(rels):
        if r.get("Type", "").endswith(typ_endung):
            z = paket.rel_ziel(quelle or "", r) if quelle else r.get("Target", "").lstrip("/")
            if z:
                ziele.append(z)
            rels.remove(r)
    return ziele


def _teile_entfernen(paket: Paket) -> int:
    n = 0
    # Kommentare, Personen (Autoren), Glossar, Custom-XML, Miniaturbild, benutzerdef. Eigenschaften
    for typ in ("/comments", "/commentsExtended", "/commentsIds", "/commentsExtensible",
                "/people", "/glossaryDocument", "/customXml"):
        for z in _rel_entfernen(paket, "word/document.xml", typ):
            if paket.hat(z):
                paket.loeschen(z)
                n += 1
    # digitale Signaturen (enthalten Namen; nach der Bearbeitung ohnehin ungültig)
    for typ in ("/thumbnail", "/custom-properties", "/digital-signature/origin"):
        for z in _rel_entfernen(paket, "", typ):
            if paket.hat(z):
                paket.loeschen(z)
                n += 1
    for name in list(paket.namen()):
        if name.startswith(("customXml/", "word/glossary/", "_xmlsignatures/")) or name in (
                "word/comments.xml", "word/people.xml", "docProps/custom.xml", "docProps/thumbnail.jpeg",
                "docProps/thumbnail.emf", "docProps/thumbnail.wmf"):
            paket.loeschen(name)
            n += 1
    return n


def _settings(paket: Paket) -> None:
    name = "word/settings.xml"
    if not paket.hat(name):
        return
    root = paket.xml(name)
    for tag in ("w:docVars", "w:rsids", "w:attachedTemplate", "w:mailMerge", "w:trackRevisions"):
        for el in list(root.iter(q(tag))):
            el.getparent().remove(el)
    _rsid_entfernen(root)
    for typ in ("/attachedTemplate", "/mailMergeSource", "/mailMergeHeaderSource", "/recipientData"):
        _rel_entfernen(paket, name, typ)


def _eigenschaften(paket: Paket) -> None:
    if paket.hat("docProps/core.xml"):
        core = paket.xml("docProps/core.xml")
        for tag in ("dc:title", "dc:subject", "dc:creator", "cp:keywords", "dc:description",
                    "cp:lastModifiedBy", "cp:category", "cp:contentStatus", "cp:lastPrinted",
                    "cp:identifier", "cp:version"):
            for el in list(core.iter(q(tag))):
                core.remove(el)
        for el in core.iter(q("cp:revision")):
            el.text = "1"
        creator = etree.SubElement(core, q("dc:creator"))
        creator.text = "anonyminizer"
    if paket.hat("docProps/app.xml"):
        app = paket.xml("docProps/app.xml")
        for tag in ("Company", "Manager", "HyperlinkBase", "Template", "TitlesOfParts", "HeadingPairs"):
            for el in list(app.iter(f"{{{NS['ep']}}}{tag}")):
                app.remove(el)
