"""Textmodell: Absätze mit Zuordnung Zeichen -> Word-Runs.

Ein Name kann in Word über mehrere Runs (`w:r`/`w:t`) verteilt sein. Das Textmodell
setzt den Absatztext zusammen, merkt sich für jedes Zeichen das zugehörige `w:t`-Element
und kann Ersetzungen über Run-Grenzen hinweg anwenden, ohne die Formatierung zu verlieren.

Für die Erkennung wird zusätzlich eine normalisierte Fassung gebildet (NFC, geschützte
Leerzeichen, typografische Apostrophe), mit Rückabbildung auf die Originalpositionen.
"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field

from lxml import etree

from .docxpkg import q

W_T = q("w:t")
W_TAB = q("w:tab")
W_BR = q("w:br")
W_CR = q("w:cr")
W_P = q("w:p")
W_INSTR = q("w:instrText")
W_NBH = q("w:noBreakHyphen")
W_SYM = q("w:sym")
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"

# Teilbäume, deren Text nicht zum Absatz gehört
_UEBERSPRINGEN = {
    q("w:p"),            # verschachtelte Absätze (Textfelder) – eigene Einheit
    q("w:del"), q("w:moveFrom"), q("w:delText"),
    q("w:txbxContent"),
    q("w:instrText"),    # Feldcodes – eigene Einheit
    q("w:pPr"), q("w:rPr"),
    q("mc:Fallback"),    # Doppelinhalt für alte Word-Versionen
}

ZEICHEN_ERSATZ = {
    " ": " ", " ": " ", " ": " ",
    "’": "'", "‘": "'", "ʼ": "'", "´": "'", "`": "'",
    "‑": "-", "‐": "-",
}


@dataclass
class Segment:
    art: str            # 't' (editierbar), 'tab', 'br', 'x' (sonstiges, nicht editierbar)
    el: etree._Element | None
    start: int
    ende: int


@dataclass
class Einheit:
    """Ein Absatz (oder ein Feldcode) eines XML-Teils."""
    teil: str
    el: etree._Element
    index: int
    stil: str
    segmente: list[Segment]
    text: str
    norm: str = ""
    n2o_start: list[int] = field(default_factory=list)
    n2o_ende: list[int] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.norm, self.n2o_start, self.n2o_ende = normalisieren(self.text)

    def orig_span(self, ns: int, ne: int) -> tuple[int, int]:
        """Normalisierte Position -> Originalposition."""
        if ne <= ns:
            p = self.n2o_start[ns] if ns < len(self.n2o_start) else len(self.text)
            return p, p
        return self.n2o_start[ns], self.n2o_ende[ne - 1]


def normalisieren(text: str) -> tuple[str, list[int], list[int]]:
    """NFC pro Graphem-Cluster plus Zeichenersatz, mit Positionsabbildung."""
    out: list[str] = []
    starts: list[int] = []
    endes: list[int] = []
    i = 0
    n = len(text)
    while i < n:
        j = i + 1
        while j < n and unicodedata.combining(text[j]):
            j += 1
        cluster = text[i:j]
        if cluster == "­":  # weiches Trennzeichen: unsichtbar
            i = j
            continue
        nfc = unicodedata.normalize("NFC", cluster)
        nfc = "".join(ZEICHEN_ERSATZ.get(c, c) for c in nfc)
        for c in nfc:
            out.append(c)
            starts.append(i)
            endes.append(j)
        i = j
    return "".join(out), starts, endes


def _sammeln(el: etree._Element, segs: list[Segment], pos: int) -> int:
    for kind in el:
        tag = kind.tag
        if not isinstance(tag, str):
            continue  # Kommentare/PIs
        if tag in _UEBERSPRINGEN:
            continue
        if tag == W_T:
            t = kind.text or ""
            segs.append(Segment("t", kind, pos, pos + len(t)))
            pos += len(t)
        elif tag == W_TAB:
            segs.append(Segment("tab", kind, pos, pos + 1))
            pos += 1
        elif tag in (W_BR, W_CR):
            segs.append(Segment("br", kind, pos, pos + 1))
            pos += 1
        elif tag in (W_NBH,):
            segs.append(Segment("x", kind, pos, pos + 1))
            pos += 1
        else:
            pos = _sammeln(kind, segs, pos)
    return pos


def _seg_text(segs: list[Segment]) -> str:
    teile = []
    for s in segs:
        if s.art == "t":
            teile.append(s.el.text or "")
        elif s.art == "tab":
            teile.append("\t")
        elif s.art == "br":
            teile.append("\n")
        else:
            teile.append("-")
    return "".join(teile)


def einheiten(teil: str, root: etree._Element) -> list[Einheit]:
    """Alle Absätze und Feldcodes eines XML-Teils als Einheiten."""
    result: list[Einheit] = []
    idx = 0
    for p in root.iter(W_P):
        # Absätze in mc:Fallback überspringen (Duplikate)
        if any(a.tag == q("mc:Fallback") for a in p.iterancestors()):
            continue
        segs: list[Segment] = []
        _sammeln(p, segs, 0)
        stil_el = p.find(f"{q('w:pPr')}/{q('w:pStyle')}")
        stil = stil_el.get(q("w:val")) if stil_el is not None else ""
        result.append(Einheit(teil, p, idx, stil or "", segs, _seg_text(segs)))
        idx += 1
    for instr in root.iter(W_INSTR):
        segs = [Segment("t", instr, 0, len(instr.text or ""))]
        result.append(Einheit(teil, instr, idx, "#feld", segs, instr.text or ""))
        idx += 1
    return result


def ersetzen(einheit: Einheit, ersetzungen: list[tuple[int, int, str]]) -> int:
    """Wendet Ersetzungen (Originalpositionen, nicht überlappend) an.

    Der Ersatztext kommt in das erste betroffene `w:t` und übernimmt dessen Formatierung;
    die Restteile in den folgenden Runs werden gekürzt. Gibt die Anzahl angewandter
    Ersetzungen zurück. Ersetzungen über Tabs/Umbrüche hinweg werden verweigert.
    """
    angewandt = 0
    for start, ende, neu in sorted(ersetzungen, key=lambda r: r[0], reverse=True):
        betroffen = [s for s in einheit.segmente if s.start < ende and s.ende > start]
        if not betroffen or any(s.art != "t" for s in betroffen):
            continue
        erst = True
        for s in betroffen:
            t = s.el.text or ""
            ls = max(start, s.start) - s.start
            le = min(ende, s.ende) - s.start
            s.el.text = t[:ls] + (neu if erst else "") + t[le:]
            if s.el.tag == W_T:
                s.el.set(XML_SPACE, "preserve")
            erst = False
        angewandt += 1
    return angewandt
