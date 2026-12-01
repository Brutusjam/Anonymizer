"""Ablauf: Ernten -> Erkennen -> Ersetzen -> Bereinigen -> Prüfen -> Schreiben."""
from __future__ import annotations

import re
import time
from collections import Counter
from pathlib import Path

from .bereinigen import bereinigen
from .config import Config
from .docxpkg import Paket, text_teile
from .entscheidungen import Entscheidungen
from .erkennung import GRB_RE, Erkenner, Treffer
from .neutral import neutralisieren
from .personen import Register, gruppe_aus_funktion
from .pruefung import pruefen
from .pseudo import Platzhalter, Pseudonymisierer
from .struktur import (BESCHLUSS_KOPF_RE, HOCHRISIKO_RE, eintraege, ist_beschluss_kopf,
                       ist_leere_vorlage)
from .textmodel import Einheit, einheiten, ersetzen
from .zuordnung import Zuordnung


def docx_dateien(eingabe: Path) -> list[Path]:
    if eingabe.is_file():
        return [eingabe]
    return sorted(p for p in eingabe.rglob("*.docx") if not p.name.startswith("~$"))


def basis_pruefen(eingabe: Path, ausgabe: Path) -> Path:
    """Basisordner der Eingabe; verhindert, dass Ausgaben Originale überschreiben."""
    eingabe, ausgabe = eingabe.resolve(), ausgabe.resolve()
    basis = eingabe if eingabe.is_dir() else eingabe.parent
    if ausgabe == basis or basis in ausgabe.parents:
        raise ValueError("Ausgabeordner darf nicht im Eingabeordner liegen.")
    return basis


def verarbeiten(lauf: "Lauf", dateien: list[Path], eingabe: Path, ausgabe: Path,
                melden=None, abbrechen=None) -> list[dict]:
    """Alle Dateien anonymisieren, Bericht schreiben. melden(i, n, bericht) nach jeder Datei."""
    import json

    basis = basis_pruefen(eingabe, ausgabe)
    ausgabe = ausgabe.resolve()
    berichte = []
    for i, f in enumerate(dateien):
        if abbrechen and abbrechen():
            break
        ziel = ausgabe / f.resolve().relative_to(basis)
        if ziel.resolve() == f.resolve():
            raise ValueError("Ausgabe würde Original überschreiben – abgebrochen.")
        try:
            b = lauf.datei(f, ziel)
        except Exception as ex:  # eine defekte Datei soll den Lauf nicht stoppen
            b = {"datei": f.name, "status": "fehler", "fehler": type(ex).__name__}
        berichte.append(b)
        if melden:
            melden(i + 1, len(dateien), b)
    ausgabe.mkdir(parents=True, exist_ok=True)
    (ausgabe / "bericht.json").write_text(json.dumps(berichte, ensure_ascii=False, indent=1),
                                          encoding="utf-8")
    return berichte


class Lauf:
    def __init__(self, config: Config, personenliste: Path | None = None,
                 zuordnung: Zuordnung | None = None):
        self.config = config
        self.register = Register(config)
        self.liste_anzahl = 0
        pfad = personenliste or config.personenliste
        if pfad and pfad.exists():
            self.liste_anzahl = self.register.personenliste_laden(pfad)
        self._erkenner: Erkenner | None = None
        self._ersetzer = None
        self._zuordnung = zuordnung
        self._beschluesse: set[str] = set()
        # Prüfentscheidungen aus der Review gelten auch für normale Läufe (FR-73)
        self.entscheidungen = Entscheidungen(config.entscheidungen_pfad)

    @property
    def erkenner(self) -> Erkenner:
        if self._erkenner is None:
            self._erkenner = Erkenner(self.config, self.register, self.config.ner_modell,
                                      self.config.firmen, self.entscheidungen)
        return self._erkenner

    @property
    def ersetzer(self):
        """Platzhalter oder Pseudonymisierer – erst nach der Ernte anlegen (Register vollständig)."""
        if self._ersetzer is None:
            if self.config.modus == "platzhalter":
                self._ersetzer = Platzhalter(self.register)
            else:
                z = self._zuordnung or Zuordnung.oeffnen(self.config.zuordnung_pfad)
                self._ersetzer = Pseudonymisierer(self.config, self.register, z)
                self._ersetzer.beschluesse_vorbereiten(self._beschluesse)
        return self._ersetzer

    def _ort(self, ein: list[Einheit]) -> None:
        """Gemeindename aus dem Briefkopf („6999 Musterdorf“) als Nicht-Person merken."""
        for e in ein:
            if e.stil.lower() == "briefkopf":
                m = re.search(r"\b\d{4}\s+([A-ZÄÖÜ][\w\-]+)", e.norm)
                if m:
                    self.register.ort_hinzufuegen(m.group(1))

    # ---- Korpus-Ernte --------------------------------------------------------
    def ernten(self, dateien: list[Path]) -> int:
        """Personen aus Präsenzlisten/Verteilern aller Protokolle ins Register übernehmen."""
        vorher = len(self.register.personen)
        for f in dateien:
            try:
                paket = Paket.oeffnen(f)
            except Exception:
                continue
            ein = einheiten("word/document.xml", paket.xml("word/document.xml"))
            self._ort(ein)
            if ist_leere_vorlage(ein):
                continue
            for e in ein:   # alle Beschlussnummern: Umnummerierung in Reihenfolge (FR-42)
                if ist_beschluss_kopf(e):
                    m = BESCHLUSS_KOPF_RE.match(e.norm)
                    self._beschluesse.add(f"{m.group(1)}-{int(m.group(2))}")
                for m in GRB_RE.finditer(e.norm):
                    self._beschluesse.add(f"{m.group(1)}-{int(m.group(2))}")
            for x in eintraege(ein, self.register):
                self.register.hinzufuegen(x.vornamen, x.name,
                                          gruppe_aus_funktion(x.funktion, x.kontext),
                                          x.funktion, "protokoll",
                                          stark=x.kontext in ("anwesend", "abwesend"))
        self.register.rollen_vergeben()
        self.register.rollen_speichern()
        return len(self.register.personen) - vorher

    # ---- Einzeldatei ---------------------------------------------------------
    def analysieren(self, paket: Paket, name: str | None = None) -> tuple[list[Einheit], list[Treffer]]:
        alle: list[Einheit] = []
        for teil in text_teile(paket):
            alle.extend(einheiten(teil, paket.xml(teil)))
        treffer = self.erkenner.dokument(alle, name)
        treffer, self.neutralisiert = neutralisieren(alle, treffer)
        return alle, treffer

    def datei(self, quelle: Path, ziel: Path | None) -> dict:
        t0 = time.time()
        bericht: dict = {"datei": quelle.name}
        paket = Paket.oeffnen(quelle)
        doc_ein = einheiten("word/document.xml", paket.xml("word/document.xml"))
        self._ort(doc_ein)
        if ist_leere_vorlage(doc_ein):
            bericht["status"] = "leer"
            bericht["hinweis"] = "übersprungen – leere Vorlage"
            return bericht

        alle, treffer = self.analysieren(paket, quelle.name)
        bericht["hochrisiko_traktanden"] = _hochrisiko(doc_ein)

        # Ersetzen
        nach_einheit: dict[int, list[Treffer]] = {}
        for tr in treffer:
            nach_einheit.setdefault(id(tr.einheit), []).append(tr)
        angewandt: Counter = Counter()
        originale: list[tuple[str, str]] = []
        for e in alle:
            liste = nach_einheit.get(id(e), [])
            if not liste:
                continue
            reps = []
            for tr in liste:
                os_, oe = e.orig_span(tr.start, tr.ende)
                ersatz = self.ersetzer.ersatz(tr, self.erkenner.person_zu(tr.person))
                reps.append((os_, oe, ersatz))
            n = ersetzen(e, reps)
            if n == len(reps):
                for tr in liste:
                    angewandt[tr.art] += 1
            else:
                angewandt["nicht_ersetzt"] += len(reps) - n
            for tr in liste:
                if tr.art not in ("FUNKTION", "NEUTRAL") and not (tr.art == "STRUKTUR" and tr.person is None):
                    originale.append((tr.art, tr.text))
        bericht["modus"] = self.ersetzer.modus
        bericht["ersetzungen"] = dict(sorted(angewandt.items()))

        # Bereinigen
        stat = bereinigen(paket, self.config.bild_hinweis, self.config.hinweis_in_kopfzeile)
        bericht["bereinigung"] = dict(stat)

        # Neu laden (prüft auch, dass das Ergebnis wohlgeformt ist) und Leak-Check
        daten = paket.als_bytes()
        erg = pruefen(Paket.aus_bytes(daten), originale, self.register)
        bericht["pruefung"] = erg.als_dict()
        bericht["status"] = "blockiert" if erg.blockiert else "ok"

        if ziel is not None:
            if erg.blockiert:
                ziel = ziel.parent / "_blockiert" / ziel.name
            ziel.parent.mkdir(parents=True, exist_ok=True)
            ziel.write_bytes(daten)
            bericht["ausgabe"] = str(ziel)
        bericht["sekunden"] = round(time.time() - t0, 2)
        return bericht

    # ---- Nachprüfung bestehender Ausgaben (FR-61, FR-83) -----------------------
    def verifizieren(self, datei: Path) -> dict:
        paket = Paket.oeffnen(datei)
        erg = pruefen(paket, [], self.register)
        _, treffer = self.analysieren(paket)
        rest = Counter(tr.art for tr in treffer if not tr.text.startswith("["))
        return {"datei": datei.name, "pruefung": erg.als_dict(),
                "resterkennung": dict(sorted(rest.items()))}


def _hochrisiko(doc_ein: list[Einheit]) -> int:
    n = 0
    aktuell = False
    for e in doc_ein:
        if ist_beschluss_kopf(e):
            aktuell = False
            if HOCHRISIKO_RE.search(e.norm):
                n += 1
                aktuell = True
            continue
        if not aktuell and HOCHRISIKO_RE.search(e.norm) and re.search(r"\w", e.norm):
            # Schlüsselwort im Text des laufenden Traktandums
            n += 1
            aktuell = True
    return n
