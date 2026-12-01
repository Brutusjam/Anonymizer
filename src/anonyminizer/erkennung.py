"""Erkennung schützenswerter Angaben (Phase 1: Struktur, Muster, Personenliste).

Alle Positionen beziehen sich auf den normalisierten Text einer Einheit (`Einheit.norm`).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .config import Config
from .personen import VORNAMEN_BASIS, Person, Register, norm_name
from .struktur import (BESCHLUSS_KOPF_RE, ORG_WOERTER, Eintrag, eintraege, funktions_karte)
from .textmodel import Einheit

# Prioritäten bei Überlappung (höher gewinnt, bei Gleichstand der längere Treffer)
PRIO = {
    "NEUTRAL": 9, "STRUKTUR": 7, "E-MAIL": 6, "IBAN": 6, "AHV": 6, "TELEFON": 5,
    "GEBURTSDATUM": 5, "STERBEDATUM": 5, "PERSON": 4, "FIRMA": 4, "BESCHLUSS": 4, "ADRESSE": 3,
    "PARZELLE": 3, "ABSTIMMUNG": 3, "NACHNAME": 2, "FUNKTION": 2, "VORNAME": 1,
}
FIRMA_RE = re.compile(
    r"(?P<f>(?:(?:[A-ZÄÖÜ][\w&.'\-]*|\+|&|und)\s+){1,5})(?P<r>AG|GmbH|SA|Sàrl|KLG)\b")
FIRMA_ARTIKEL = {"die", "der", "das", "den", "dem", "des", "ein", "eine", "einer", "firma", "und",
                 "an", "von", "bei", "mit", "durch", "für"}
FIRMEN_ERLAUBT = re.compile(r"\b(SBB|Swisscom|Post|PostFinance|UBS|Raiffeisen|Kantonalbank|SRG|"
                            r"Implenia|Migros|Coop|Swissgrid|Axpo|CKW|EWA)\b")

NT = r"[A-ZÄÖÜ][a-zäöüéèàçâêîôûëïA-ZÄÖÜ'\-]*[a-zäöüéèàçA-ZÄÖÜ]"   # Namens-Token
MONATE = r"(?:Januar|Februar|März|April|Mai|Juni|Juli|August|September|Oktober|November|Dezember)"
DATUM = rf"(?:\d{{1,2}}\.\s*\d{{1,2}}\.?\s*\d{{2,4}}|\d{{1,2}}\.\s*{MONATE}\s+\d{{4}})"

EMAIL_RE = re.compile(r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+")
TELEFON_RE = re.compile(r"(?<![\d.'])(?:\+41\s?|0041\s?|0)\d{2}\s?\d{3}\s?\d{2}\s?\d{2}(?![\d'])")
AHV_RE = re.compile(r"\b756\.?\d{4}\.?\d{4}\.?\d{2}\b")
GEB_RE = re.compile(rf"\b(?:[Gg]eb\.?|[Gg]eboren(?:\s+am)?)\s*({DATUM})")
LEDIG_RE = re.compile(rf"\bgeb\.\s+({NT})(?!\s*\d)")
TOD_RE = re.compile(rf"\b(?:gestorben|verstorben|gest\.)\s+(?:am\s+)?({DATUM})")
JAHRGANG_RE = re.compile(r"\bJahrgang\s+(\d{4})\b")
GRB_RE = re.compile(r"\bGRB\s*((?:19|20)\d{2})\s*-\s*(\d{1,4})(?!\d)")
STIMMEN_RE = re.compile(
    r"\b\d{1,2}\s*:\s*\d{1,2}\s+Stimmen\b(?:\s+bei\s+\d{1,2}\s+Enthaltung(?:en)?)?"
    r"|\bbei\s+\d{1,2}\s+Enthaltung(?:en)?\b|\b\d{1,2}\s+(?:Gegenstimmen?|Enthaltungen?)\b")
STRASSEN_SUFFIX = (r"(?:strasse|str\.|gasse|weg|platz|matte|matt|rain|halde|ring|allee|quai|"
                   r"stutz|feld|rütti|hof|acker|boden|egg|bühl|graben|park|zelg|hofstatt|steig|"
                   r"ried|moos|gässli|weid|hubel|matte)")
HAUSNR = r"\d{1,3}(?:\s?[a-zA-Z])?(?![\w.,'/])"   # keine Jahreszahlen, keine Dezimalzahlen
ADRESSE_RES = [
    re.compile(rf"\b(?:(?:[Oo]bere|[Uu]ntere|[Oo]berer|[Uu]nterer)\s+)?(?=[A-ZÄÖÜ])[\w'.\-]*?(?i:{STRASSEN_SUFFIX})\s+{HAUSNR}"),
    re.compile(rf"\b(?:Im|Am|Auf dem|Auf der|In der|An der|Hinter der|Bei der)\s+[A-ZÄÖÜ][\w'\-]+\s+{HAUSNR}"),
    re.compile(r"\b[A-ZÄÖÜ][\w'.\-]+(?:\s+[A-ZÄÖÜa-zäöü][\w'.\-]+)?\s+\d{1,4}(?:\s?[a-zA-Z])?(?=,\s*\d{4}\s+[A-ZÄÖÜ])"),
]
PARZELLE_RE = re.compile(
    r"\b(?:Parzellen?|Parz\.|Grundstück|Grundbuchblatt|GB-Blatt|GB|Liegenschaft)\s*"
    r"(?:Nr\.?|-Nr\.?)?\s*([A-Z]{0,2}\d[\d.\-/]*\d|\d)\b"
    r"|\b([A-Z]\d{3}\.\d{3,4})\b")   # Parzellen-ID ohne Stichwort, z. B. „L736.1201“
INITIAL_NAME_RE = re.compile(rf"\b([A-ZÄÖÜ])\.\s+(?P<n>{NT})(?!\.)")

TITEL_VOR_RE = re.compile(
    r"(?:^|(?<=[\s(]))(GR|Gemeinderat|Gemeinderätin|Gemeindepräsident(?:in)?|"
    r"Gemeindevizepräsident(?:in)?|Vizepräsident(?:in)?|Gemeindeschreiber(?:in)?(?:-Stv\.)?|"
    r"Verwalter(?:in)?|Sozialvorsteher(?:in)?|Ressortleiter(?:in)?)\s+$")
ANREDE_VOR_RE = re.compile(r"(?:Herrn?|Frau)\s+(?:Dr\.\s+)?$")
PLZ_VOR_RE = re.compile(r"\b\d{4}\s+$")
# Diese Arten werden dokumentweit nachgezogen: einmal erkannt -> überall ersetzt
NACHZIEHEN = {"ADRESSE", "E-MAIL", "TELEFON", "IBAN", "AHV", "PERSON", "STRUKTUR"}

# Eigenständige Funktionsbezeichnungen, die genau eine Person bezeichnen
FUNKTION_RE = re.compile(
    r"\b(Gemeindepräsident(?:in|en)?|Gemeindevizepräsident(?:in|en)?|Vizepräsident(?:in|en)?|"
    r"Gemeindeschreiber(?:in)?(?:-Stv\.|-Stellvertreter(?:in)?)?|Verwalter(?:in)?|"
    r"Sozialvorsteher(?:in)?)\b")


@dataclass
class Treffer:
    einheit: Einheit
    start: int
    ende: int
    art: str
    ersatz: str
    person: str | None = None   # Personenschlüssel (für Leak-Check)
    quelle: str = ""            # "ner", "manuell", sonst Regel/Liste (für die Review)

    @property
    def text(self) -> str:
        return self.einheit.norm[self.start:self.ende]

    @property
    def prio(self) -> int:
        return PRIO.get(self.art, 0) + (20 if self.quelle == "manuell" else 0)


PARTIKEL_RE = re.compile(
    r"^(auf der|in der|von der|van der|de la|von|van|de|di|da|del|della|le|la|zur|zum|vom|am|im|ab)\s+",
    re.I)
# Nachname mit Präfix: „Auf der Halde“, „Zum Stein“, „von Bergen“, „In der Au“
PARTIKEL_NAME = (r"(?:(?:[Aa]uf|[Ii]n|[Vv]on|[Vv]an)\s+(?:der|dem|den)\s+|"
                 r"(?:[Vv]on|[Vv]an|[Zz]um|[Zz]ur|[Aa]m|[Ii]m|[Aa]b|[Dd]e|[Dd]i|[Dd]a)\s+)")


def name_muster(name: str) -> str:
    """Regex für einen Nachnamen: Partikel („von Bergen“/„Von Bergen“) beliebig geschrieben, Apostroph optional."""
    m = PARTIKEL_RE.match(name)
    if m:
        partikel = r"\s+".join(re.escape(w) for w in m.group(1).split())
        rest = re.escape(name[m.end():]).replace("'", "'?")
        return rf"(?i:{partikel})\s+{rest}"
    return re.escape(name).replace("'", "'?")


def iban_finden(text: str) -> list[tuple[int, int]]:
    """IBAN CH/LI mit unregelmässigen Leerzeichen; nur gültige Prüfziffer."""
    out = []
    for m in re.finditer(r"\b(?:CH|LI)\d{2}", text):
        zeichen = [text[m.start():m.end()]]
        i = m.end()
        anzahl = 0
        ende = i
        while i < len(text) and anzahl < 17:
            c = text[i]
            if c.isalnum():
                zeichen.append(c)
                anzahl += 1
                ende = i + 1
            elif c != " ":
                break
            i += 1
        if anzahl == 17 and iban_gueltig("".join(zeichen)):
            out.append((m.start(), ende))
    return out


def iban_gueltig(iban: str) -> bool:
    s = iban[4:] + iban[:4]
    ziffern = "".join(str(int(c, 36)) for c in s.upper())
    return int(ziffern) % 97 == 1


class Erkenner:
    def __init__(self, config: Config, register: Register, ner_modell: str | None = None,
                 firmen: bool = False, entscheidungen=None):
        self.config = config
        self.register = register
        self.ner_modell = ner_modell
        self.firmen = firmen
        self.entscheidungen = entscheidungen
        self.doc_personen: dict[str, Person] = {}
        self._dok: str | None = None
        self._nachnamen_re: re.Pattern | None = None
        self._vornamen_re: re.Pattern | None = None
        self.erlaubt = {norm_name(t) for t in config.erlaubte_texte}

    # ---- Vorbereitete Muster ----------------------------------------------
    def _muster(self) -> None:
        if self._nachnamen_re is not None:
            return
        namen = set()
        for p in self.register.personen.values():
            # auch Stoppwort-Nachnamen („Freitag“): als Vollname immer, allein nur mit Titel
            for teil in [p.name] + p.name.split("-"):
                if len(teil) >= 2:
                    namen.add(teil)
        alt = "|".join(sorted((name_muster(n) for n in namen),
                              key=len, reverse=True)) or r"(?!x)x"
        self._nachnamen_re = re.compile(rf"\b(?P<n>{alt})(?P<x>-{NT})?(?P<g>s\b|'|\b)")
        vn = {v for p in self.register.personen.values() for v in p.vornamen}
        vn |= {v.capitalize() for v in self.register.vornamen}
        vn_alt = "|".join(sorted((re.escape(v) for v in vn if len(v) >= 2), key=len, reverse=True))
        self._vornamen_re = re.compile(rf"\b(?:{vn_alt})\b")
        self._vn_name_re = re.compile(
            rf"\b(?=[A-ZÄÖÜ])(?P<v1>{vn_alt})(?:\s+(?P<v2>{vn_alt}))?"
            rf"(?:\s+[A-ZÄÖÜ]\.)?\s+(?P<n>{PARTIKEL_NAME}?{NT})(?!\w)")

    # ---- Hauptlauf ---------------------------------------------------------
    def dokument(self, einheiten: list[Einheit], name: str | None = None) -> list[Treffer]:
        self._muster()
        self._dok = name
        treffer: list[Treffer] = []
        aktiv = [e for e in einheiten if e.stil.lower() != "briefkopf"]

        # A: Präsenzliste und Verteiler
        doc_personen: dict[str, Person] = {}
        eintr = eintraege(aktiv, self.register)
        for x in eintr:
            treffer.extend(self._eintrag_treffer(x, doc_personen))
        fkarte = funktions_karte(eintr)

        # B: Muster (und Firmen, FR-47)
        for e in aktiv:
            treffer.extend(self._muster_treffer(e))
            if self.firmen:
                treffer.extend(self._firmen(e))

        # C/D: vollständige Namen (bekannt und unbekannt)
        for e in aktiv:
            treffer.extend(self._vollnamen(e, doc_personen))
            treffer.extend(self._unbekannte(e, doc_personen))

        # NER: Personen, die keine Regel kennt (FR-13)
        if self.ner_modell:
            treffer.extend(self._ner(aktiv, doc_personen))

        # C': Vollnamen der erst im Dokument gefundenen Personen (überall, auch weiter vorne)
        doc_re = self._doc_namen_re(doc_personen)
        if doc_re is not None:
            for e in aktiv:
                treffer.extend(self._vollnamen(e, doc_personen, doc_re))

        # E: Nachnamen allein, Vornamen allein, Funktionen
        for e in aktiv:
            treffer.extend(self._nachnamen_allein(e, doc_personen))
            treffer.extend(self._vornamen_allein(e, doc_personen))
            treffer.extend(self._funktionen(e, fkarte, doc_personen))

        treffer.extend(self._manuell(aktiv, doc_personen))
        treffer.extend(self._nachziehen(aktiv, treffer))
        self.doc_personen = doc_personen
        return self._aufloesen(treffer)

    def person_zu(self, schluessel: str | None) -> Person | None:
        if schluessel is None:
            return None
        if self.entscheidungen is not None:
            schluessel = self.entscheidungen.alias(schluessel)
        return self.register.personen.get(schluessel) or self.doc_personen.get(schluessel)

    # ---- Manuelle Erfassung aus der Review (FR-71) -----------------------------
    def _manuell(self, einheiten: list[Einheit], doc: dict[str, Person]) -> list[Treffer]:
        if self.entscheidungen is None:
            return []
        out: list[Treffer] = []
        for eintrag in self.entscheidungen.manuell(self._dok):
            text, art = eintrag["text"], eintrag["art"]
            if not text:
                continue
            rx = re.compile(r"(?<!\w)" + r"\s+".join(map(re.escape, text.split())) + r"(?!\w)")
            p = None
            if art == "PERSON":
                toks = text.split()
                vn, name = (toks[:-1], toks[-1]) if len(toks) > 1 else ([], toks[0])
                p = self.register.finden(vn, name) if vn else None
                p = p or doc.get(norm_name(text)) or Person(vn, name, "Person", set(), "manuell")
                doc.setdefault(p.schluessel, p)
            ersatz = {
                "PERSON": self.register.platzhalter(p) if p else "[PERSON]",
                "FIRMA": f"[FIRMA_{self.config.kurz_id('firma:' + norm_name(text))}]",
                "ADRESSE": "[ADRESSE]",
                "SONSTIGES": "[ENTFERNT]",
            }[art]
            for e in einheiten:
                for m in rx.finditer(e.norm):
                    out.append(Treffer(e, m.start(), m.end(), art, ersatz,
                                       p.schluessel if p else None, "manuell"))
        return out

    # ---- NER -------------------------------------------------------------------
    def _ner(self, einheiten: list[Einheit], doc: dict[str, Person]) -> list[Treffer]:
        from . import ner

        kandidaten = [e for e in einheiten if e.stil != "#feld" and len(e.norm.strip()) > 3]
        spannen = ner.personen([e.norm for e in kandidaten], self.ner_modell)
        out: list[Treffer] = []
        reg = self.register
        for e, liste in zip(kandidaten, spannen):
            for s, en in liste:
                text = e.norm[s:en]
                m = re.match(r"(?:(?:Herrn?|Frau|Dr\.|Prof\.)\s+)+", text)
                if m:
                    s += m.end()
                    text = e.norm[s:en]
                text = text.rstrip(".,;: ")
                en = s + len(text)
                toks = text.split()
                if not 1 <= len(toks) <= 4 or re.search(r"[\d@/()«»\"]", text):
                    continue
                namen = [t for t in toks if norm_name(t) not in ("von", "van", "de", "di", "da")]
                if not namen or not all(re.fullmatch(NT, t) for t in namen):
                    continue
                if any(reg.ist_stopwort(t) or ORG_WOERTER.fullmatch(t) or FUNKTION_RE.fullmatch(t)
                       or re.fullmatch(MONATE, t) for t in namen):
                    continue
                if len(namen) == 1:
                    # Einzelwörter sind bei NER zu oft Nomen oder Orte („Uri“, „Personelles“);
                    # Namen mit Anrede/Titel/Liste erkennen bereits die Regeln
                    continue
                vn, name = toks[:-1], toks[-1]
                # mehrteilig nur mit bekanntem Vornamen oder bekanntem Nachnamen
                if not (reg.ist_vorname(vn[0]) or self._kandidaten(name, doc)):
                    continue
                if len(toks) >= 3 and norm_name(toks[-2]) in ("von", "van", "de"):
                    vn, name = toks[:-2], " ".join(toks[-2:])
                p = reg.finden(vn, name) or doc.get(norm_name(" ".join(vn + [name])))
                if p is None:
                    p = Person(vn, name, "Person", set(), "ner")
                doc.setdefault(p.schluessel, p)
                out.append(Treffer(e, s, en, "PERSON", reg.platzhalter(p), p.schluessel, "ner"))
                out.extend(self._titel(e, s, p))
        return out

    # ---- Firmen (FR-47) --------------------------------------------------------
    def _firmen(self, e: Einheit) -> list[Treffer]:
        out = []
        for m in FIRMA_RE.finditer(e.norm):
            s = m.start("f")
            toks = list(re.finditer(r"\S+", m.group("f")))
            # führende Artikel/Präpositionen gehören nicht zum Firmennamen
            while toks and norm_name(toks[0].group()) in FIRMA_ARTIKEL:
                toks.pop(0)
            if not toks:
                continue
            s = m.start("f") + toks[0].start()
            text = e.norm[s:m.end()]
            if FIRMEN_ERLAUBT.search(text):
                continue
            out.append(Treffer(e, s, m.end(), "FIRMA",
                               f"[FIRMA_{self.config.kurz_id('firma:' + norm_name(text))}]"))
        return out

    def _nachziehen(self, einheiten: list[Einheit], treffer: list[Treffer]) -> list[Treffer]:
        """Exakt gleiche Werte überall im Dokument ersetzen (z. B. Adresse ohne PLZ)."""
        werte: dict[str, Treffer] = {}
        for tr in treffer:
            if tr.art not in NACHZIEHEN:
                continue
            if tr.art in ("PERSON", "STRUKTUR") and (tr.person is None or " " not in tr.text.strip()):
                continue  # nur mehrteilige Namen, keine Funktionen
            t = tr.text.strip()
            if len(t) >= 5 and not t.startswith("["):
                werte.setdefault(t, tr)
        if not werte:
            return []
        rx = re.compile(r"(?<!\w)(?:" + "|".join(
            re.escape(w) for w in sorted(werte, key=len, reverse=True)) + r")(?!\w)")
        out = []
        for e in einheiten:
            for m in rx.finditer(e.norm):
                vorlage = werte[m.group()]
                art = "PERSON" if vorlage.art == "STRUKTUR" else vorlage.art
                out.append(Treffer(e, m.start(), m.end(), art, vorlage.ersatz, vorlage.person))
        return out

    # ---- A -------------------------------------------------------------------
    def _eintrag_treffer(self, x: Eintrag, doc: dict[str, Person]) -> list[Treffer]:
        from .personen import gruppe_aus_funktion

        p = self.register.finden(x.vornamen, x.name)
        if p is None:
            p = Person(x.vornamen, x.name, gruppe_aus_funktion(x.funktion, x.kontext),
                       {x.funktion} if x.funktion else set(), "dokument")
        doc[p.schluessel] = p
        out = [Treffer(x.einheit, x.name_start, x.name_ende, "STRUKTUR",
                       self.register.platzhalter(p), p.schluessel)]
        rolle = self.register.rolle(p)
        if x.fkt_start is not None and x.fkt_ende and x.fkt_ende > x.fkt_start:
            out.append(Treffer(x.einheit, x.fkt_start, x.fkt_ende, "STRUKTUR", rolle))
        if x.praefix_start is not None:
            out.append(Treffer(x.einheit, x.praefix_start, x.praefix_ende, "STRUKTUR", rolle))
        return out

    # ---- B -------------------------------------------------------------------
    def _muster_treffer(self, e: Einheit) -> list[Treffer]:
        t = e.norm
        out: list[Treffer] = []
        kid = self.config.kurz_id

        def add(s: int, en: int, art: str, ersatz: str) -> None:
            out.append(Treffer(e, s, en, art, ersatz))

        for m in EMAIL_RE.finditer(t):
            add(m.start(), m.end(), "E-MAIL", "[E-MAIL]")
        for s, en in iban_finden(t):
            add(s, en, "IBAN", "[IBAN]")
        for m in AHV_RE.finditer(t):
            add(m.start(), m.end(), "AHV", "[AHV-NR]")
        for m in TELEFON_RE.finditer(t):
            add(m.start(), m.end(), "TELEFON", "[TELEFON]")
        for m in GEB_RE.finditer(t):
            add(m.start(1), m.end(1), "GEBURTSDATUM", "[GEBURTSDATUM]")
        for m in JAHRGANG_RE.finditer(t):
            add(m.start(1), m.end(1), "GEBURTSDATUM", "[JAHRGANG]")
        for m in TOD_RE.finditer(t):
            add(m.start(1), m.end(1), "STERBEDATUM", "[STERBEDATUM]")
        for m in LEDIG_RE.finditer(t):
            if not self.register.ist_stopwort(m.group(1)):
                add(m.start(1), m.end(1), "PERSON", "[NAME]")
        for m in STIMMEN_RE.finditer(t):
            add(m.start(), m.end(), "ABSTIMMUNG", "[ABSTIMMUNG]")
        for rx in ADRESSE_RES:
            for m in rx.finditer(t):
                add(m.start(), m.end(), "ADRESSE", "[ADRESSE]")
        for m in PARZELLE_RE.finditer(t):
            g = 1 if m.group(1) else 2
            add(m.start(g), m.end(g), "PARZELLE", "[PARZELLE]")
        for m in GRB_RE.finditer(t):
            nr = f"{m.group(1)}-{int(m.group(2))}"
            add(m.start(1), m.end(2), "BESCHLUSS", f"[BESCHLUSS_{kid('grb:' + nr)}]")
        if e.stil.lower().startswith("heading"):
            m = BESCHLUSS_KOPF_RE.match(t)
            if m:
                nr = f"{m.group(1)}-{int(m.group(2))}"
                add(m.start(1), m.end(2), "BESCHLUSS", f"[BESCHLUSS_{kid('grb:' + nr)}]")
        return out

    # ---- C: bekannte Personen, volle Formen ---------------------------------
    def _kandidaten(self, nachname: str, doc: dict[str, Person]) -> list[Person]:
        n = norm_name(nachname)
        kand = self.register.nach_nachname(nachname)
        kand += [p for p in doc.values()
                 if p not in kand and (norm_name(p.name) == n or norm_name(p.name).split("-")[0] == n)]
        return kand

    def _doc_namen_re(self, doc: dict[str, Person]) -> re.Pattern | None:
        namen = {p.name for p in doc.values() if len(p.name) >= 2}
        if not namen:
            return None
        alt = "|".join(sorted((name_muster(n) for n in namen), key=len, reverse=True))
        return re.compile(rf"\b(?P<n>{alt})(?P<x>-{NT})?(?P<g>s\b|'|\b)")

    def _vollnamen(self, e: Einheit, doc: dict[str, Person],
                   rx: re.Pattern | None = None) -> list[Treffer]:
        t = e.norm
        out: list[Treffer] = []
        for m in (rx or self._nachnamen_re).finditer(t):
            kand = self._kandidaten(m.group("n"), doc)
            if not kand:
                continue
            davor = t[:m.start()]
            danach = t[m.end():]
            gefunden = None
            # „Vorname [Vorname] Name“ oder „V. Name“
            mv = re.search(rf"((?:{NT}\s+){{1,3}})$", davor)
            if mv:
                tok_pos = [(x.group(), mv.start(1) + x.start())
                           for x in re.finditer(r"\S+", mv.group(1))]
                toks = [x for x, _ in tok_pos]
                for p in kand:
                    pv = [norm_name(v) for v in p.vornamen]
                    for k in range(len(toks), 0, -1):
                        tail = [norm_name(x) for x in toks[-k:]]
                        if tail == pv[:k] or tail == pv or (k == 1 and tail[0] in pv):
                            gefunden = (p, tok_pos[-k][1], m.end())
                            break
                    if gefunden:
                        break
            if not gefunden:
                mi = re.search(r"\b([A-ZÄÖÜ])\.\s*$", davor)
                if mi:
                    for p in kand:
                        if p.vornamen and p.vornamen[0][0].upper() == mi.group(1):
                            gefunden = (p, mi.start(1), m.end())
                            break
            if not gefunden:
                mn = re.match(rf",?\s+((?:{NT})(?:\s+{NT}){{0,2}})", danach)
                if mn:
                    toks = mn.group(1).split()
                    for p in kand:
                        pv = [norm_name(v) for v in p.vornamen]
                        for k in range(len(toks), 0, -1):
                            if [norm_name(x) for x in toks[:k]] in (pv, pv[:k]):
                                ende = m.end() + mn.start(1) + len(" ".join(toks[:k]))
                                gefunden = (p, m.start(), ende)
                                break
                        if gefunden:
                            break
            if gefunden:
                p, s, en = gefunden
                doc[p.schluessel] = p
                out.append(Treffer(e, s, en, "PERSON", self.register.platzhalter(p), p.schluessel))
                out.extend(self._titel(e, s, p))
        return out

    def _titel(self, e: Einheit, start: int, p: Person | None) -> list[Treffer]:
        """Funktionstitel direkt vor einer Person („GR Muster“, „Vizepräsident X“)."""
        mt = TITEL_VOR_RE.search(e.norm[:start])
        if not mt:
            return []
        ersatz = self.register.rolle(p) if p else "[Funktion]"
        return [Treffer(e, mt.start(1), mt.end(1), "FUNKTION", ersatz)]

    # ---- D: unbekannte Personen ---------------------------------------------
    def _unbekannte(self, e: Einheit, doc: dict[str, Person]) -> list[Treffer]:
        t = e.norm
        out: list[Treffer] = []
        reg = self.register

        def gut(tok: str) -> bool:
            return (not reg.ist_stopwort(tok) and not ORG_WOERTER.fullmatch(tok)
                    and not re.fullmatch(MONATE, tok) and not FUNKTION_RE.fullmatch(tok))

        def person(vn: list[str], name: str, s: int, en: int) -> None:
            p = reg.finden(vn, name) or doc.get(norm_name(" ".join(vn + [name])))
            if p is None:
                p = Person(vn, name, "Person", set(), "text")
            doc[p.schluessel] = p
            out.append(Treffer(e, s, en, "PERSON", reg.platzhalter(p), p.schluessel))
            out.extend(self._titel(e, s, p))

        # Vorname [Vorname] [X.] Nachname
        for m in self._vn_name_re.finditer(t):
            name = m.group("n")
            if not gut(name) or (m.group("v2") is None and reg.ist_vorname(name)
                                 and re.match(rf"\s+{NT}", t[m.end():])):
                continue
            vn = [m.group("v1")] + ([m.group("v2")] if m.group("v2") else [])
            if any(reg.ist_stopwort(v) for v in vn):
                continue
            person(vn, name, m.start(), m.end())

        # Herr/Frau Name
        for m in re.finditer(rf"\b(?:Herrn?|Frau)\s+(?:Dr\.\s+)?(?P<a>{NT})(?:\s+(?P<b>{NT}))?", t):
            a, b = m.group("a"), m.group("b")
            if b and reg.ist_vorname(a) and gut(b):
                person([a], b, m.start("a"), m.end("b"))
            elif gut(a):
                kand = self._kandidaten(a, doc)
                p = kand[0] if len(kand) == 1 else None
                ersatz = reg.platzhalter(p) if p else "[PERSON]"
                out.append(Treffer(e, m.start("a"), m.end("a"), "PERSON", ersatz,
                                   p.schluessel if p else None))

        # Initiale + Nachname: „R. Muster“
        for m in INITIAL_NAME_RE.finditer(t):
            n = m.group("n")
            if len(n) < 3 or not gut(n) or reg.ist_vorname(n):
                continue
            kand = [p for p in self._kandidaten(n, doc)
                    if p.vornamen and p.vornamen[0][:1].upper() == m.group(1)]
            p = kand[0] if len(kand) == 1 else Person([m.group(1) + "."], n, "Person", set(), "text")
            doc.setdefault(p.schluessel, p)
            out.append(Treffer(e, m.start(1), m.end("n"), "PERSON", reg.platzhalter(p), p.schluessel))
            out.extend(self._titel(e, m.start(1), p))

        # Listen-/Erbschaftsform: „Name, Vorname[ Vorname], geb.“ bzw. „Name Vorname, geb.“
        for m in re.finditer(rf"((?:{NT}[ ,]+){{1,5}}{NT}),?\s*[Gg]eb\.", t):
            toks = re.split(r"[ ,]+", m.group(1))
            while toks and not gut(toks[0]):
                toks.pop(0)
            if len(toks) < 2:
                continue
            s = t.find(toks[0], m.start(1))
            en = m.end(1)
            name, vn = toks[0], toks[1:]
            p = reg.finden(vn, name) or Person(vn, name, "Person", set(), "text")
            doc.setdefault(p.schluessel, p)
            out.append(Treffer(e, s, en, "PERSON", reg.platzhalter(p), p.schluessel))
        return out

    # ---- E: Kurzformen -------------------------------------------------------
    def _nachnamen_allein(self, e: Einheit, doc: dict[str, Person]) -> list[Treffer]:
        t = e.norm
        out: list[Treffer] = []
        doc_nachnamen = {norm_name(p.name): p for p in doc.values()}
        # bekannte Nachnamen (Liste) und Nachnamen der im Dokument gefundenen Personen
        muster = [self._nachnamen_re]
        extra = [re.escape(p.name) for p in doc.values()
                 if not self.register.ist_stopwort(p.name) and len(p.name) >= 3]
        if extra:
            muster.append(re.compile(
                rf"\b(?P<n>{'|'.join(sorted(set(extra), key=len, reverse=True))})(?P<x>-{NT})?(?P<g>s\b|'|\b)"))
        for rx in muster:
            for m in rx.finditer(t):
                n = m.group("n")
                if PLZ_VOR_RE.search(t[:m.start()]):
                    continue  # „6460 Ort“ – Ortsname, keine Person
                titel = TITEL_VOR_RE.search(t[:m.start()]) or ANREDE_VOR_RE.search(t[:m.start()])
                if self.register.ist_stopwort(n) and not titel:
                    continue
                kand = self._kandidaten(n, doc)
                im_doc = [p for p in kand if p.schluessel in doc]
                wahl = im_doc if im_doc else kand
                p = wahl[0] if len(wahl) == 1 else None
                if p is None and norm_name(n) in doc_nachnamen and len(im_doc) <= 1:
                    p = doc_nachnamen[norm_name(n)]
                ersatz = self.register.platzhalter(p) if p else "[PERSON]"
                start = m.start()
                # Rufname/unbekannter Vorname direkt davor („Begi Muster“) mit ersetzen
                # (nicht am Satzanfang: dort ist ein grossgeschriebenes Wort meist kein Name)
                mv = re.search(rf"(\S) +({NT}) +$", t[:m.start()])
                if mv and mv.group(1) not in ".:;!?" and self._rufname_moeglich(mv.group(2)):
                    start = mv.start(2)
                out.append(Treffer(e, start, m.end(), "NACHNAME", ersatz,
                                   p.schluessel if p else None))
                out.extend(self._titel(e, start, p))
        return out

    RUFNAME_NICHT = re.compile(
        r"(ung|ion|ät|keit|heit|schaft|er|in|ent|ant|ist|or|ur|ik|ie|eit|nis|tum|ss|en|ag|al|at|"
        r"um|us|ie|ei|amt|rat|ort|hof|haus|weg|platz)$", re.I)

    def _rufname_moeglich(self, tok: str) -> bool:
        reg = self.register
        return (3 <= len(tok) <= 8 and not reg.ist_stopwort(tok) and not ORG_WOERTER.fullmatch(tok)
                and not FUNKTION_RE.fullmatch(tok) and not TITEL_VOR_RE.search(tok + " ")
                and not re.fullmatch(MONATE, tok) and not self.RUFNAME_NICHT.search(tok))

    def _vornamen_allein(self, e: Einheit, doc: dict[str, Person]) -> list[Treffer]:
        """Vornamen bekannter Personen allein („da Jana nur 80 %“) – FR-15a."""
        t = e.norm
        out: list[Treffer] = []
        bekannte = {norm_name(v): [] for p in list(self.register.personen.values()) + list(doc.values())
                    for v in p.vornamen}
        # häufige Vornamen allein ebenfalls (Person ohne Listeneintrag, z. B. „von Vitus“)
        for v in VORNAMEN_BASIS:
            bekannte.setdefault(v, [])
        for p in list(self.register.personen.values()) + list(doc.values()):
            for v in p.vornamen:
                if p not in bekannte[norm_name(v)]:
                    bekannte[norm_name(v)].append(p)
        for m in re.finditer(rf"\b({NT})('|s\b)?", t):
            w = m.group(1)
            nw = norm_name(w)
            if nw not in bekannte or len(w) < 3 or self.register.ist_stopwort(w):
                continue
            if PLZ_VOR_RE.search(t[:m.start()]) or re.search(r"\b(St\.|Sankt)\s*$", t[:m.start()]):
                continue
            # nicht Teil eines längeren Namens (davor ein Vorname, danach ein möglicher Nachname)
            davor = re.search(rf"({NT})\s+$", t[:m.start()])
            danach = re.match(rf"\s+({NT})", t[m.end():])
            if davor and self.register.ist_vorname(davor.group(1)):
                continue
            genitiv = bool(m.group(2))
            if danach and not genitiv and not self.register.ist_stopwort(danach.group(1)):
                continue
            # Satzanfang mit Vorname, der auch Nachname ist, überspringen
            if self.register.nach_nachname(w):
                continue
            ps = bekannte[nw]
            p = ps[0] if len(ps) == 1 else None
            out.append(Treffer(e, m.start(), m.end(), "VORNAME",
                               self.register.platzhalter(p) if p else "[PERSON]",
                               p.schluessel if p else None))
        return out

    def _funktionen(self, e: Einheit, fkarte: dict[str, str], doc: dict[str, Person]) -> list[Treffer]:
        """Eigenständige Funktionen -> Rollen-Code der Person aus der Präsenzliste."""
        t = e.norm
        out: list[Treffer] = []
        nach_schluessel = {p.schluessel: p for p in doc.values()}

        def zuordnen(fkt: str) -> str:
            f = norm_name(fkt)
            basis = re.sub(r"(en)$", "", f)
            for kandidat in (f, basis, basis.removesuffix("in"), basis + "in"):
                key = fkarte.get(kandidat)
                if key and key in nach_schluessel:
                    return self.register.rolle(nach_schluessel[key])
            gruppe = "Verwaltung" if "schreiber" in f else "Ratsmitglied"
            return f"[{gruppe}]"

        for m in FUNKTION_RE.finditer(t):
            out.append(Treffer(e, m.start(), m.end(), "FUNKTION", zuordnen(m.group(1))))
        # mehrteilige Funktionen aus der Präsenzliste („Leiter Bauabteilung“)
        for fkt in fkarte:
            if " " not in fkt:
                continue
            for m in re.finditer(r"\b" + re.escape(fkt) + r"\b", t, re.I):
                out.append(Treffer(e, m.start(), m.end(), "FUNKTION", zuordnen(fkt)))
        return out

    # ---- Auflösen ------------------------------------------------------------
    def _aufloesen(self, treffer: list[Treffer]) -> list[Treffer]:
        nach_einheit: dict[int, list[Treffer]] = {}
        abgelehnt = self.entscheidungen.abgelehnt(self._dok) if self.entscheidungen else set()
        for tr in treffer:
            if tr.ende <= tr.start:
                continue
            if "\n" in tr.text or "\t" in tr.text:
                continue
            if norm_name(tr.text) in self.erlaubt:
                continue
            if tr.quelle != "manuell" and norm_name(tr.text) in abgelehnt:
                continue   # in der Review als „keine schützenswerte Angabe“ markiert
            nach_einheit.setdefault(id(tr.einheit), []).append(tr)
        result: list[Treffer] = []
        for liste in nach_einheit.values():
            liste.sort(key=lambda x: (-x.prio, -(x.ende - x.start), x.start))
            belegt: list[tuple[int, int]] = []
            for tr in liste:
                if any(tr.start < b and tr.ende > a for a, b in belegt):
                    continue
                belegt.append((tr.start, tr.ende))
                result.append(tr)
        return result
