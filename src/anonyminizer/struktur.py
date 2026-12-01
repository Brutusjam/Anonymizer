"""Protokollstruktur: Präsenzliste, Verteiler, Beschlussnummern, leere Vorlagen."""
from __future__ import annotations

import re
from dataclasses import dataclass

from .personen import Register, norm_name
from .textmodel import Einheit

LABEL_RE = re.compile(
    r"^\s*(Anwesend|Abwesend|Entschuldigt|Gäste|Gast|Mitteilung an|Auftrag an|Kopie an|Zustellung an)\s*:?\s*",
    re.I,
)
BESCHLUSS_KOPF_RE = re.compile(r"^\s*((?:19|20)\d{2})-(\d{1,4})(?!\d)")
NAME_TOKEN = r"[A-ZÄÖÜ][\w'’\-]*[\w]"
ORG_WOERTER = re.compile(
    r"\b(AG|GmbH|SA|Sàrl|KLG|Genossenschaft|Verein|Stiftung|Kommission|Amt|Direktion|"
    r"Abteilung|Departement|Gemeinde|Kanton|Verband|Rat|Club|Klub|OK|Firma|Bank|Schule|"
    r"Spital|Heim|Dienst|Dienste|Brandschutz|Architekten|Ingenieure|Treuhand|Versicherung|"
    r"Polizei|Feuerwehr|Zentrum|Werke|Kirche|Pfarrei|Korporation|Gericht|Büro|Partner|"
    r"Theater|Festival|Gruppe|Team|Verwaltung|Sekretariat|Leitung|Bauabteilung|Finanzabteilung|"
    r"Kanzlei|RGPK|VWD|BKD|GSD|SBB|Post)\b"
)
FUNKTION_PRAEFIX_RE = re.compile(
    r"^((?:Gemeinde)?(?:vize)?präsident(?:in)?|Vizepräsident(?:in)?|Gemeinderat|Gemeinderätin|GR|"
    r"Gemeindeschreiber(?:in)?(?:-Stv\.)?|Verwalter(?:in)?|Sozialvorsteher(?:in)?|"
    r"Ressortleiter(?:in)?|Präsident(?:in)?|Hauswart(?:in)?|Leiter(?:in)?|Kommandant(?:in)?)\s+",
    re.I,
)
HOCHRISIKO_RE = re.compile(
    r"Erbschaft|Erbausschlagung|Nachlass|Sozialhilfe|wirtschaftliche Hilfe|KESB|Beistand|"
    r"Vormund|Einbürgerung|Kündigung|Anstellung|Lohn|Personalgeschäft|Disziplinar|"
    r"Strafverfahren|Strafanzeige|Betreibung|Gesundheit|Pflegeheim",
    re.I,
)


@dataclass
class Eintrag:
    """Ein Personen-Eintrag in Präsenzliste oder Verteiler (Positionen normalisiert)."""
    einheit: Einheit
    name_start: int
    name_ende: int
    vornamen: list[str]
    name: str
    funktion: str
    fkt_start: int | None
    fkt_ende: int | None
    praefix_start: int | None   # Funktion vor dem Namen („Gemeindevizepräsident X“)
    praefix_ende: int | None
    kontext: str                # anwesend | abwesend | gaeste | verteiler


def _kontext(label: str) -> str:
    l = label.lower()
    if l.startswith("anwesend"):
        return "anwesend"
    if l.startswith(("abwesend", "entschuldigt")):
        return "abwesend"
    if l.startswith("gast") or l.startswith("gäste"):
        return "gaeste"
    return "verteiler"


def ist_beschluss_kopf(e: Einheit) -> bool:
    return e.stil.lower().startswith("heading") and bool(BESCHLUSS_KOPF_RE.match(e.norm))


def ist_leere_vorlage(einheiten: list[Einheit]) -> bool:
    """Leere CMI-Vorlage: keine Traktanden und praktisch kein Text (E-09)."""
    if any(BESCHLUSS_KOPF_RE.match(e.norm) for e in einheiten if e.stil != "#feld"):
        return False
    textmenge = sum(len(e.norm.strip()) for e in einheiten
                    if e.stil != "#feld" and e.stil.lower() != "briefkopf")
    return textmenge < 600


def _zeilen(text: str, ab: int) -> list[tuple[int, int]]:
    return [(m.start(), m.end()) for m in re.finditer(r"[^\n\t]+", text) if m.start() >= ab]


def _ist_personenkopf(teil: str, register: Register, naechster: str | None) -> bool:
    tokens = teil.split()
    if not 2 <= len(tokens) <= 4:
        return False
    if any(re.search(r"[\d@/()]", t) for t in tokens):
        return False
    if not all(re.fullmatch(NAME_TOKEN, t) for t in tokens):
        return False
    if register.finden(tokens[:-1], tokens[-1]):
        return True
    if ORG_WOERTER.search(teil):
        return False
    if any(register.ist_stopwort(t) for t in tokens):
        return False
    if register.ist_vorname(tokens[0]):
        return True
    # Organisationsnamen („Musikschule Ort“, „Spitex Ort“) sind keine Personen
    if any(ORG_ENDUNG_RE.search(t) for t in tokens):
        return False
    # unbekannter Vorname: nur wenn eine echte Funktionsangabe folgt (nicht „Verein Ort, Kontaktperson“)
    if not naechster or re.search(r"[\d@]", naechster):
        return False
    n = naechster.strip()
    erstes = n.split()[0] if n.split() else ""
    if n.lower().startswith("c/o") or register.ist_vorname(erstes):
        return False
    return bool(FUNKTION_HINWEIS_RE.search(n))


ORG_ENDUNG_RE = re.compile(
    r"(?i)(schule|gesellschaft|verein|kommission|verband|club|klub|chor|musik|zentrum|haus|amt|"
    r"dienst|dienste|werk|werke|genossenschaft|stiftung|spitex|gruppe|komitee|pfadi|bühne|"
    r"theater|festival|museum|bibliothek|ludothek|forum|netzwerk|kirche|pfarrei|korporation|"
    r"gemeinde|direktion|departement|rat|behörde|büro|fest)$")

FUNKTION_HINWEIS_RE = re.compile(
    r"(?i)(präsident|vorsteher|verwalter|schreiber|leiter|leitung|sachbearbeit|arbeiter|"
    r"mitglied|hauswart|gemeinderat|gemeinderätin|ressort|kommandant|beauftragt|"
    r"sekretär|führer(in)?\b|geschäftsführ|meister|chef|direktor|berater|"
    r"administrator|assistent|koordinator|referent|lehrperson|lehrer)")


def eintraege(einheiten: list[Einheit], register: Register) -> list[Eintrag]:
    """Findet Präsenz- und Verteilereinträge mit Personen."""
    result: list[Eintrag] = []
    kontext: str | None = None
    for e in einheiten:
        if e.stil == "#feld":
            continue
        t = e.norm
        m = LABEL_RE.match(t)
        if m:
            kontext = _kontext(m.group(1))
            zeilen = _zeilen(t, m.end())
        elif kontext and (t.startswith("\t") or (kontext == "verteiler" and t.strip()
                                                 and not ist_beschluss_kopf(e)
                                                 and len(t) < 160)):
            zeilen = _zeilen(t, 0)
        else:
            kontext = None
            continue
        if kontext and not t.strip():
            kontext = None
            continue
        for zs, ze in zeilen:
            result.extend(_zeile_parsen(e, zs, ze, kontext, register))
    return result


def _zeile_parsen(e: Einheit, zs: int, ze: int, kontext: str, register: Register) -> list[Eintrag]:
    zeile = e.norm[zs:ze]
    teile = [(m.start() + zs, m.end() + zs) for m in re.finditer(r"[^,;]+", zeile)]
    out: list[Eintrag] = []
    for i, (ts, te) in enumerate(teile):
        roh = e.norm[ts:te]
        # Leerraum trimmen
        ls = len(roh) - len(roh.lstrip())
        rs = len(roh.rstrip())
        ts2, te2 = ts + ls, ts + rs
        teil = e.norm[ts2:te2]
        praefix_s = praefix_e = None
        mp = FUNKTION_PRAEFIX_RE.match(teil)
        name_s = ts2
        if mp and len(teil.split()) >= 3:
            praefix_s, praefix_e = ts2, ts2 + len(mp.group(1))
            name_s = ts2 + mp.end()
        name_teil = e.norm[name_s:te2]
        name_teil_ohne_anrede = re.sub(r"^(Herr|Frau|Herrn)\s+", "", name_teil)
        name_s += len(name_teil) - len(name_teil_ohne_anrede)
        naechster = e.norm[teile[i + 1][0]:teile[i + 1][1]] if i + 1 < len(teile) else None
        if not _ist_personenkopf(name_teil_ohne_anrede, register, naechster if i == 0 else None):
            continue
        tokens = name_teil_ohne_anrede.split()
        fkt, fs, fe = "", None, None
        if praefix_s is not None:
            fkt = e.norm[praefix_s:praefix_e]
        elif i == 0 and naechster and not re.search(r"[\d@]", naechster):
            fs, fe = teile[i + 1]
            roh_f = e.norm[fs:fe]
            fs += len(roh_f) - len(roh_f.lstrip())
            fe = fs + len(roh_f.strip())
            # Klammerzusätze wie „(Ferien)“ gehören nicht zur Funktion
            if e.norm[fs:fe].startswith("("):
                fs = fe = None
            else:
                fkt = e.norm[fs:fe]
        out.append(Eintrag(e, name_s, te2, tokens[:-1], tokens[-1], fkt, fs, fe,
                           praefix_s, praefix_e, kontext))
    return out


def funktions_karte(eintraege_: list[Eintrag]) -> dict[str, str]:
    """Funktion (normalisiert) -> Personenschlüssel, aus der Präsenzliste eines Dokuments."""
    karte: dict[str, str] = {}
    for x in eintraege_:
        f = x.funktion.strip()
        if not f:
            continue
        key = norm_name(" ".join(x.vornamen + [x.name]))
        karte.setdefault(norm_name(f), key)
    return karte
