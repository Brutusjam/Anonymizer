"""Personenregister: bekannte Personen, Rollen-Codes, Platzhalter-IDs.

Quellen:
  * Excel-Personenliste (Räte/Kommissionen, Verwaltungspersonal)
  * Präsenzlisten und Verteiler der Protokolle (Ernte über den ganzen Korpus)
  * im Text gefundene unbekannte Personen (nur dokumentweit)

Rollen-Codes (E-06): Ratsmitglied A, Verwaltung A, Kommissionsmitglied A, Person A.
Die Zuordnung wird nur als HMAC-Hash gespeichert, nie im Klartext.
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

from .config import Config

GRUPPEN = ["Ratsmitglied", "Verwaltung", "Kommissionsmitglied", "Person"]
GRUPPEN_RANG = {g: i for i, g in enumerate(GRUPPEN)}


def norm_name(s: str) -> str:
    s = unicodedata.normalize("NFC", s).replace("’", "'").replace(" ", " ")
    s = re.sub(r"\s+", " ", s).strip()
    return s.casefold()


def _liste(datei: str) -> list[str]:
    text = resources.files("anonyminizer.data").joinpath(datei).read_text(encoding="utf-8")
    return [z.strip() for z in text.splitlines() if z.strip() and not z.startswith("#")]


STOPWOERTER = {norm_name(w) for w in _liste("stopwoerter.txt")}
VORNAMEN_BASIS = {norm_name(w) for w in _liste("vornamen.txt")}

# Funktionswörter, die auf ein Mitglied des Gemeinderats hinweisen
RAT_FUNKTION_RE = re.compile(
    r"(gemeinde)?(vize)?präsident(in)?$|^verwalter(in)?$|sozialvorsteher(in)?$|^mitglied$|"
    r"^gemeinder(at|ätin)$|ressortleiter(in)?|^gr$",
    re.I,
)
VERWALTUNG_FUNKTION_RE = re.compile(
    r"gemeindeschreiber|leiter|leitung|sachbearbeit|\bsb\b|hauswart|abteilung|bereich|"
    r"brunnenmeister|werkhof|weibel|betreibung|jugendarbeit|sekretariat|kanzlei|"
    r"vorarbeiter|feuerwehrkommandant|technische|technischer|lernende|praktikant|"
    r"mitarbeiter|fachperson|fachfrau|fachmann|beauftragte|stv\.",
    re.I,
)


def gruppe_aus_funktion(funktion: str, kontext: str = "") -> str:
    f = funktion.strip().strip(",;").strip()
    erstes = f.split(",")[0].strip()
    if kontext in ("anwesend", "abwesend") and RAT_FUNKTION_RE.search(erstes or "mitglied"):
        return "Ratsmitglied"
    if re.search(r"gemeinder(at|ätin)|gemeinde(vize)?präsident|ressortleiter", f, re.I):
        return "Ratsmitglied"
    if VERWALTUNG_FUNKTION_RE.search(f) or kontext == "gaeste":
        return "Verwaltung"
    return "Person"


@dataclass
class Person:
    vornamen: list[str]
    name: str
    gruppe: str = "Person"
    funktionen: set[str] = field(default_factory=set)
    quelle: str = "liste"

    @property
    def schluessel(self) -> str:
        return norm_name(" ".join(self.vornamen + [self.name]))

    @property
    def vollname(self) -> str:
        return " ".join(self.vornamen + [self.name])


def levenshtein(a: str, b: str) -> int:
    if abs(len(a) - len(b)) > 2:
        return 3
    vorher = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        akt = [i]
        for j, cb in enumerate(b, 1):
            akt.append(min(vorher[j] + 1, akt[j - 1] + 1, vorher[j - 1] + (ca != cb)))
        vorher = akt
    return vorher[-1]


def buchstaben(n: int) -> str:
    """0 -> A, 25 -> Z, 26 -> AA ..."""
    s = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


class Register:
    def __init__(self, config: Config):
        self.config = config
        self.personen: dict[str, Person] = {}
        self.vornamen: set[str] = set(VORNAMEN_BASIS)
        self._rollen: dict[str, list] = {}
        self._rollen_geladen = False

    # ---- Aufbau ------------------------------------------------------------
    def hinzufuegen(self, vornamen: list[str], name: str, gruppe: str = "Person",
                    funktion: str = "", quelle: str = "liste", stark: bool = False) -> Person | None:
        """stark=True: Angabe aus der Präsenzliste (Anwesend/Abwesend) – darf die Liste übersteuern."""
        vornamen = [v for v in vornamen if v]
        name = name.strip()
        if not name or not vornamen:
            return None
        p = Person(vornamen, name, gruppe, {funktion} if funktion else set(), quelle)
        vorhanden = self.finden(p.vornamen, p.name)
        if vorhanden:
            # Die Personenliste hat Vorrang; Protokolle dürfen deren Gruppe nicht überschreiben
            listen_vorrang = vorhanden.quelle == "liste" and quelle != "liste" and not stark
            if not listen_vorrang and GRUPPEN_RANG[gruppe] < GRUPPEN_RANG[vorhanden.gruppe]:
                vorhanden.gruppe = gruppe
            if funktion:
                vorhanden.funktionen.add(funktion)
            return vorhanden
        self.personen[p.schluessel] = p
        for v in vornamen:
            self.vornamen.add(norm_name(v))
        return p

    def finden(self, vornamen: list[str], name: str) -> Person | None:
        key = norm_name(" ".join(vornamen + [name]))
        if key in self.personen:
            return self.personen[key]
        # Doppelname „Muster-Beispiel“ vs. Liste „Muster“ (oder umgekehrt)
        nv = norm_name(" ".join(vornamen))
        nn = norm_name(name)
        for p in self.personen.values():
            if norm_name(" ".join(p.vornamen)) != nv:
                continue
            pn = norm_name(p.name)
            if nn.split("-")[0] == pn.split("-")[0]:
                return p
        # Tippfehler im Vornamen („Sebatian“), gleicher Nachname
        if len(nv) >= 5:
            for p in self.personen.values():
                if norm_name(p.name).split("-")[0] != nn.split("-")[0]:
                    continue
                pv = norm_name(" ".join(p.vornamen))
                if len(pv) >= 5 and levenshtein(pv, nv) <= (1 if len(nv) < 7 else 2):
                    return p
        return None

    def personenliste_laden(self, pfad: Path) -> int:
        from openpyxl import load_workbook

        wb = load_workbook(pfad, read_only=True, data_only=True)
        anzahl = 0
        for ws in wb.worksheets:
            zeilen = ws.iter_rows(values_only=True)
            try:
                kopf = [str(c or "").strip().lower() for c in next(zeilen)]
            except StopIteration:
                continue
            if "name" not in kopf or "vorname" not in kopf:
                continue
            i_name, i_vn = kopf.index("name"), kopf.index("vorname")
            i_gremium = kopf.index("gremium") if "gremium" in kopf else None
            i_abt = kopf.index("abteilung") if "abteilung" in kopf else None
            i_fkt = kopf.index("funktion") if "funktion" in kopf else None
            for z in zeilen:
                name = str(z[i_name] or "").strip()
                vn = str(z[i_vn] or "").strip()
                if not name or not vn:
                    continue
                fkt = str(z[i_fkt] or "").strip() if i_fkt is not None else ""
                if i_gremium is not None:
                    gremium = str(z[i_gremium] or "")
                    if gremium.lower() == "gemeinderat":
                        gruppe = ("Verwaltung" if re.search(r"schreiber|weibel", fkt, re.I)
                                  else "Ratsmitglied")
                    else:
                        gruppe = "Kommissionsmitglied"
                elif i_abt is not None:
                    gruppe = "Verwaltung"
                else:
                    gruppe = "Person"  # Übersichtsblatt: nur Namen
                self.hinzufuegen(vn.split(), name, gruppe, fkt, "liste")
                anzahl += 1
        return anzahl

    # ---- IDs und Rollen ----------------------------------------------------
    def platzhalter(self, person: Person) -> str:
        return f"[PERSON_{self.config.kurz_id('person:' + person.schluessel)}]"

    def _rollen_laden(self) -> None:
        if self._rollen_geladen:
            return
        pfad = self.config.rollen_pfad
        if pfad and pfad.exists():
            self._rollen = json.loads(pfad.read_text(encoding="utf-8"))
        self._rollen_geladen = True

    def rollen_speichern(self) -> None:
        pfad = self.config.rollen_pfad
        if pfad:
            pfad.parent.mkdir(parents=True, exist_ok=True)
            pfad.write_text(json.dumps(self._rollen, indent=1, sort_keys=True), encoding="utf-8")

    def rollen_vergeben(self) -> None:
        """Vergibt stabile Buchstaben: zuerst Listenreihenfolge, dann geerntete Personen."""
        self._rollen_laden()
        reihenfolge = sorted(
            self.personen.values(),
            key=lambda p: (0 if p.quelle == "liste" else 1,
                           0 if p.quelle == "liste" else self.config.kurz_id(p.schluessel, 12)),
        )
        for p in reihenfolge:
            self.rolle(p)

    def rolle(self, person: Person) -> str:
        self._rollen_laden()
        h = self.config.kurz_id("rolle:" + person.schluessel, 16)
        eintrag = self._rollen.get(h)
        if eintrag and eintrag[0] == person.gruppe:
            return f"{eintrag[0]} {eintrag[1]}"
        belegt = {e[1] for e in self._rollen.values() if e[0] == person.gruppe}
        i = 0
        while buchstaben(i) in belegt:
            i += 1
        self._rollen[h] = [person.gruppe, buchstaben(i)]
        return f"{person.gruppe} {buchstaben(i)}"

    # ---- Abfragen ----------------------------------------------------------
    def nach_nachname(self, name: str) -> list[Person]:
        n = norm_name(name)
        return [p for p in self.personen.values()
                if norm_name(p.name) == n or norm_name(p.name).split("-")[0] == n]

    def nach_vorname(self, vorname: str) -> list[Person]:
        n = norm_name(vorname)
        return [p for p in self.personen.values() if n in [norm_name(v) for v in p.vornamen]]

    def ist_vorname(self, wort: str) -> bool:
        return norm_name(wort) in self.vornamen

    def ist_stopwort(self, wort: str) -> bool:
        n = norm_name(wort)
        return n in STOPWOERTER or n in self.orte

    orte: set[str] = set()

    def ort_hinzufuegen(self, ort: str) -> None:
        """Gemeindename (aus dem Briefkopf) – nie als Person behandeln (E-05)."""
        if ort:
            self.orte = set(self.orte) | {norm_name(ort)}
