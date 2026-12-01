"""Leak-Check (FR-60): Kein Originalwert darf im Ausgabedokument vorkommen."""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from .docxpkg import Paket, text_teile
from .personen import Register, norm_name
from .textmodel import einheiten, normalisieren

KOMPAKT_ARTEN = {"TELEFON", "IBAN", "AHV"}
# Diese Arten blockieren die Freigabe. Alle übrigen (Nachname/Vorname allein, Daten,
# Beschlussnummern, Parzellen) werden nur als Warnung gemeldet, weil derselbe Wortlaut an
# anderer Stelle legitim stehen kann (z. B. „Freitag“ als Wochentag, ein Datum als Termin).
BLOCK_ARTEN = {"PERSON", "STRUKTUR", "E-MAIL", "IBAN", "AHV", "TELEFON", "ADRESSE", "LISTENNAME"}
WARN_ARTEN = {"NACHNAME", "VORNAME"}


@dataclass
class Fund:
    kategorie: str
    teil: str
    anzahl: int
    blockierend: bool


@dataclass
class Ergebnis:
    funde: list[Fund] = field(default_factory=list)

    @property
    def blockiert(self) -> bool:
        return any(f.blockierend for f in self.funde)

    def als_dict(self) -> dict:
        return {
            "status": "blockiert" if self.blockiert else "ok",
            "funde": [f.__dict__ for f in self.funde],
        }


def _texte(paket: Paket) -> dict[str, str]:
    """Pro Teil: normalisierter Text (Absätze zusammengesetzt) plus alle Attributwerte."""
    out: dict[str, str] = {}
    absatz_teile = set(text_teile(paket))
    for name in paket.namen():
        if not paket.ist_xml(name):
            continue
        root = paket.xml(name)
        stuecke: list[str] = []
        if name in absatz_teile:
            stuecke.extend(e.norm for e in einheiten(name, root))
        for el in root.iter():
            if not isinstance(el.tag, str):
                continue
            if el.text and el.text.strip():
                stuecke.append(el.text)
            stuecke.extend(v for v in el.attrib.values() if len(v) > 2)
        out[name] = normalisieren("\n".join(stuecke))[0]
    return out


def pruefen(paket: Paket, originale: list[tuple[str, str]], register: Register | None) -> Ergebnis:
    """originale: Liste (Art, Text) der ersetzten Werte dieses Dokuments."""
    texte = _texte(paket)
    kompakt = {n: re.sub(r"\s+", "", t).casefold() for n, t in texte.items()}
    gefaltet = {n: t.casefold() for n, t in texte.items()}

    suchliste: dict[tuple[str, str], bool] = {}
    for art, text in originale:
        t = text.strip()
        if len(t) < 3 or t.startswith("["):
            continue
        einzelwort = " " not in t and art in WARN_ARTEN | {"PERSON", "STRUKTUR"}
        suchliste[(art, t)] = art in BLOCK_ARTEN and not einzelwort
    if register is not None:
        for p in register.personen.values():
            suchliste.setdefault(("LISTENNAME", p.vollname), True)

    zaehler: Counter = Counter()
    blockierend: dict[tuple[str, str], bool] = {}
    for (art, t), block in suchliste.items():
        if art in KOMPAKT_ARTEN:
            nadel = re.sub(r"\s+", "", t).casefold()
            for teil, hay in kompakt.items():
                c = hay.count(nadel)
                if c:
                    zaehler[(art, teil)] += c
                    blockierend[(art, teil)] = blockierend.get((art, teil), False) or block
            continue
        muster = re.compile(r"(?<!\w)" + r"\s+".join(map(re.escape, norm_name(t).split())) + r"(?!\w)")
        for teil, hay in gefaltet.items():
            c = len(muster.findall(hay))
            if c:
                zaehler[(art, teil)] += c
                blockierend[(art, teil)] = blockierend.get((art, teil), False) or block
    erg = Ergebnis()
    for (art, teil), n in sorted(zaehler.items()):
        erg.funde.append(Fund(art, teil, n, blockierend[(art, teil)]))
    return erg
