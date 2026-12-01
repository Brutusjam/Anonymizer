"""Neutralisierung von Diskussionsbeiträgen (E-02, FR-24 bis FR-28).

„Vizepräsidentin Anna Muster erläutert, dass …“  ->  „Es wird erläutert, dass …“
„Sie ergänzt, dass …“ (Rückbezug im selben/nächsten Absatz) -> „Es wird ergänzt, dass …“

Nur eindeutige Fälle am Satzanfang werden umgeschrieben (FR-27: nicht raten). Alle übrigen
Nennungen bleiben normal pseudonymisiert. Gremien („Die RGPK fragt“) bleiben Sprecher (FR-25).
"""
from __future__ import annotations

import re

from .erkennung import Treffer
from .textmodel import Einheit

# Redeverb (Präsens, 3. Person) -> Passiv-Partizip (konfigurierbar über diese Tabelle)
VERBEN: dict[str, str] = {
    "erläutert": "erläutert", "erklärt": "erklärt", "hält fest": "festgehalten",
    "weist darauf hin": "darauf hingewiesen", "fragt": "gefragt", "informiert": "informiert",
    "berichtet": "berichtet", "betont": "betont", "ergänzt": "ergänzt", "schlägt vor": "vorgeschlagen",
    "beantragt": "beantragt", "bemerkt": "bemerkt", "führt aus": "ausgeführt", "teilt mit": "mitgeteilt",
    "stellt fest": "festgestellt", "orientiert": "informiert", "präzisiert": "präzisiert",
    "verweist": "verwiesen", "erwähnt": "erwähnt", "bestätigt": "bestätigt", "antwortet": "geantwortet",
    "gibt zu bedenken": "zu bedenken gegeben", "macht darauf aufmerksam": "darauf aufmerksam gemacht",
    "erkundigt sich": "nachgefragt", "will wissen": "gefragt", "möchte wissen": "gefragt",
    "unterstreicht": "unterstrichen", "hebt hervor": "hervorgehoben", "empfiehlt": "empfohlen",
    "erinnert daran": "daran erinnert", "meint": "gemeint", "findet": "befunden",
    "stellt die frage": "die Frage gestellt", "stellt in frage": "in Frage gestellt",
    "gibt bekannt": "bekannt gegeben", "zeigt auf": "aufgezeigt", "legt dar": "dargelegt",
}
VERB_ALT = "|".join(sorted((r"\s+".join(map(re.escape, k.split())) for k in VERBEN),
                           key=len, reverse=True))
VERB_RE = re.compile(rf"\s+(?P<v>(?i:{VERB_ALT}))(?=[\s,.:;]|$)")
SUBJEKT_ARTEN = {"PERSON", "NACHNAME", "VORNAME", "FUNKTION", "STRUKTUR"}
ZWISCHEN_RE = re.compile(r"^\s*(?:,\s*)?$")
ARTIKEL_RE = re.compile(r"(?:^|(?<=\s))(?:[Dd]er|[Dd]ie|[Hh]err|[Ff]rau)\s+$")
GRENZE_RE = re.compile(r"(?:^|[.!?:;]\s*|[\t\n]\s*|^\s*[-–•]\s*|\(\s*)$")
RUECKBEZUG_RE = re.compile(
    rf"(?:^|(?<=[.!?]\s)|(?<=[\t\n]))(?P<s>Er|Sie)\s+(?P<v>(?i:{VERB_ALT}))(?=[\s,.:;]|$)")


def _partizip(verb: str) -> str:
    return VERBEN[re.sub(r"\s+", " ", verb.lower())]


def _ersatz(verb: str) -> str:
    return "Es wird " + _partizip(verb)


def _bereich(t: str, start: int, mv: re.Match, liste: list[Treffer]) -> tuple[int, int, str] | None:
    """Bereich und Ersatz für „Subjekt + Verb …“ – oder None, wenn nicht sicher umformbar (FR-27)."""
    rest = t[mv.end():]
    if re.match(r"\s*(?:[,:]|$|[.!?](?:\s|$)|dass\b|ob\b)", rest):
        return start, mv.end(), _ersatz(mv.group("v"))
    # direktes Objekt: „X erläutert das Geschäft.“ -> „Es wird das Geschäft erläutert.“
    ms = re.match(r"\s+([^,;:.!?]+?)([.!?])(?=\s+[A-ZÄÖÜ]|\s*$)", rest)
    if not ms:
        return None
    objekt = ms.group(1).strip()
    obj_ende = mv.end() + ms.end(1)
    if (re.search(r"\b(dass|ob|weil|wenn|und|oder|sowie)\b", objekt)
            or len(objekt.split()[-1]) <= 3
            or any(mv.end() <= tr.start < obj_ende for tr in liste)):   # Name im Objekt: nicht verschieben
        return None
    # Akkusativobjekt wird Subjekt: „den GR“ -> „Der GR wird … informiert“
    ma = re.match(r"(den|einen|das|ein|eine)\s+(\S+)", objekt)
    if not ma:
        return None          # ohne Artikel oder mit „die“ (Einzahl/Mehrzahl unklar): nicht raten
    if ma.group(1) in ("den", "einen") and ma.group(2).endswith("en"):
        return None          # schwache Deklination („den Präsidenten“) – nicht raten
    neu = {"den": "Der", "einen": "Ein", "das": "Das", "ein": "Ein", "eine": "Eine"}[ma.group(1)]
    # Nominalgruppe = Artikel + Wörter bis zum ersten grossgeschriebenen (Nomen)
    toks = objekt.split()[1:]
    k = next((i for i, w in enumerate(toks) if w[:1].isupper()), None)
    if k is None:
        return None
    np_ = " ".join([neu] + toks[:k + 1])
    rest = " ".join(toks[k + 1:])
    # „Der GR wird über die ersten Ergebnisse informiert“
    mitte = f" {rest}" if rest else ""
    return start, obj_ende, f"{np_} wird{mitte} {_partizip(mv.group('v'))}"


def neutralisieren(einheiten: list[Einheit], treffer: list[Treffer]) -> tuple[list[Treffer], int]:
    nach_einheit: dict[int, list[Treffer]] = {}
    for tr in treffer:
        nach_einheit.setdefault(id(tr.einheit), []).append(tr)
    neu: list[Treffer] = []
    anzahl = 0
    vorher_neutral = False
    for e in einheiten:
        liste = sorted(nach_einheit.get(id(e), []), key=lambda x: x.start)
        t = e.norm
        bereiche: list[tuple[int, int, str]] = []
        i = 0
        while i < len(liste):
            tr = liste[i]
            if not _subjekt(tr):
                i += 1
                continue
            # Kette aufeinanderfolgender Subjekt-Treffer („Vizepräsident“ + „[Person]“)
            j = i
            while (j + 1 < len(liste) and _subjekt(liste[j + 1])
                   and ZWISCHEN_RE.match(t[liste[j].ende:liste[j + 1].start])):
                j += 1
            start, ende = tr.start, liste[j].ende
            if not any(_ist_person(x) for x in liste[i:j + 1]) and liste[i].art != "FUNKTION":
                i = j + 1
                continue
            ma = ARTIKEL_RE.search(t[:start])
            if ma:
                start = ma.start()
            mv = VERB_RE.match(t, ende)
            if mv and GRENZE_RE.search(t[:start]):
                b = _bereich(t, start, mv, liste)
                if b:
                    bereiche.append(b)
            i = j + 1
        if bereiche or vorher_neutral:
            for m in RUECKBEZUG_RE.finditer(t):
                if not any(a <= m.start() < b for a, b, _ in bereiche):
                    b = _bereich(t, m.start(), m, liste)
                    if b:
                        bereiche.append(b)
        vorher_neutral = bool(bereiche)
        for s, en, ersatz in bereiche:
            neu.append(Treffer(e, s, en, "NEUTRAL", ersatz))
        anzahl += len(bereiche)
    if not neu:
        return treffer, 0
    # Treffer innerhalb neutralisierter Bereiche entfallen (Namen verschwinden ganz, FR-28)
    belegt: dict[int, list[tuple[int, int]]] = {}
    for n in neu:
        belegt.setdefault(id(n.einheit), []).append((n.start, n.ende))
    rest = [tr for tr in treffer
            if not any(tr.start < b and tr.ende > a for a, b in belegt.get(id(tr.einheit), []))]
    return rest + neu, anzahl


def _ist_person(tr: Treffer) -> bool:
    return tr.art in ("PERSON", "NACHNAME", "VORNAME") or (tr.art == "STRUKTUR" and tr.person is not None)


def _subjekt(tr: Treffer) -> bool:
    return tr.art in SUBJEKT_ARTEN
