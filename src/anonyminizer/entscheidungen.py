"""Prüfentscheidungen aus der Review-Oberfläche (FR-71 bis FR-74).

Entscheidungen gelten für ein Dokument oder den ganzen Bestand und fliessen in jeden späteren
Lauf ein (FR-73). Die Datei enthält Klartext (abgelehnte/ergänzte Begriffe) und liegt deshalb
im privaten, nicht versionierten Ordner.
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
import uuid
from pathlib import Path

from .personen import norm_name

ARTEN_MANUELL = ("PERSON", "FIRMA", "ADRESSE", "SONSTIGES")


class Entscheidungen:
    def __init__(self, pfad: Path | None):
        self.pfad = pfad
        self._lock = threading.Lock()
        self.daten: dict = {"abgelehnt": [], "manuell": [], "alias": {}, "geprueft": {}, "freigegeben": {}}
        if pfad and pfad.exists():
            geladen = json.loads(pfad.read_text(encoding="utf-8"))
            self.daten.update(geladen)

    # ---- Speichern ------------------------------------------------------------
    @property
    def version(self) -> str:
        """Stand der Entscheide (Inhalt-Hash) – bleibt über Neustarts gleich."""
        roh = json.dumps(self.liste(), ensure_ascii=False, sort_keys=True).encode("utf-8")
        return hashlib.sha256(roh).hexdigest()[:16]

    def _speichern(self, aenderung: bool = True) -> None:
        if not self.pfad:
            return
        self.pfad.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.pfad.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.daten, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.pfad)

    # ---- Ändern ---------------------------------------------------------------
    def ablehnen(self, text: str, dokument: str | None) -> dict:
        """Treffer ist keine schützenswerte Angabe -> nie ersetzen (Dokument oder alle)."""
        e = {"id": uuid.uuid4().hex[:8], "text": text.strip(), "dokument": dokument, "zeit": time.time()}
        with self._lock:
            self.daten["abgelehnt"].append(e)
            self._speichern()
        return e

    def hinzufuegen(self, text: str, art: str, dokument: str | None) -> dict:
        """Nicht erkannte Angabe manuell erfassen."""
        if art not in ARTEN_MANUELL:
            raise ValueError(f"unbekannte Art {art}")
        e = {"id": uuid.uuid4().hex[:8], "text": text.strip(), "art": art, "dokument": dokument,
             "zeit": time.time()}
        with self._lock:
            self.daten["manuell"].append(e)
            self._speichern()
        return e

    def zusammenfuehren(self, von: str, nach: str) -> None:
        """Zwei Personen sind dieselbe (z. B. Tippfehler im Vornamen)."""
        if von == nach:
            return
        with self._lock:
            # Ketten auflösen, Zyklen verhindern
            ziel = self.daten["alias"].get(nach, nach)
            if ziel == von:
                return
            self.daten["alias"][von] = ziel
            for k, v in list(self.daten["alias"].items()):
                if v == von:
                    self.daten["alias"][k] = ziel
            self._speichern()

    def trennen(self, von: str) -> None:
        with self._lock:
            self.daten["alias"].pop(von, None)
            self._speichern()

    def bestaetigen(self, dokument: str, schluessel: str) -> None:
        """Treffer als geprüft markieren (Fortschritt der Durchsicht)."""
        with self._lock:
            self.daten["geprueft"].setdefault(dokument, [])
            if schluessel not in self.daten["geprueft"][dokument]:
                self.daten["geprueft"][dokument].append(schluessel)
            self._speichern(aenderung=False)

    def loeschen(self, eid: str) -> bool:
        with self._lock:
            for liste in ("abgelehnt", "manuell"):
                vorher = len(self.daten[liste])
                self.daten[liste] = [e for e in self.daten[liste] if e["id"] != eid]
                if len(self.daten[liste]) != vorher:
                    self._speichern()
                    return True
        return False

    def freigabe_setzen(self, dokument: str, status: str, ausgabe: str | None) -> None:
        with self._lock:
            self.daten["freigegeben"][dokument] = {"status": status, "zeit": time.time(),
                                                   "ausgabe": ausgabe, "version": self.version}
            self._speichern(aenderung=False)

    # ---- Abfragen ---------------------------------------------------------------
    def abgelehnt(self, dokument: str | None) -> set[str]:
        return {norm_name(e["text"]) for e in self.daten["abgelehnt"]
                if e["dokument"] in (None, dokument)}

    def manuell(self, dokument: str | None) -> list[dict]:
        return [e for e in self.daten["manuell"] if e["dokument"] in (None, dokument)]

    def alias(self, schluessel: str | None) -> str | None:
        if schluessel is None:
            return None
        return self.daten["alias"].get(schluessel, schluessel)

    def geprueft(self, dokument: str) -> set[str]:
        return set(self.daten["geprueft"].get(dokument, []))

    def liste(self) -> dict:
        return {k: self.daten[k] for k in ("abgelehnt", "manuell", "alias")}

    def __repr__(self) -> str:
        return f"Entscheidungen({self.pfad}, Stand {self.version})"
