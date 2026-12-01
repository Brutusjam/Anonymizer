"""Konfiguration und geheimer Schlüssel."""
from __future__ import annotations

import hashlib
import hmac
import secrets
import tomllib
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Config:
    basis: Path
    personenliste: Path | None = None
    schluessel_pfad: Path | None = None
    rollen_pfad: Path | None = None
    bild_hinweis: str = "[Bild entfernt]"
    hinweis_in_kopfzeile: bool = False
    erlaubte_texte: list[str] = field(default_factory=list)
    modus: str = "pseudonym"                    # pseudonym | platzhalter (E-04: Standard pseudonym)
    ner_modell: str | None = "de_core_news_lg"  # None = ohne NER
    firmen: bool = True                         # FR-47
    zuordnung_pfad: Path | None = None
    entscheidungen_pfad: Path | None = None     # Prüfentscheidungen aus der Review (Phase 3)
    _schluessel: bytes | None = None

    @classmethod
    def laden(cls, pfad: Path | None) -> "Config":
        if pfad is None:
            kandidat = Path.cwd() / "anonyminizer.toml"
            pfad = kandidat if kandidat.exists() else None
        if pfad is None:
            return cls(basis=Path.cwd())
        daten = tomllib.loads(pfad.read_text(encoding="utf-8"))
        basis = pfad.parent
        p = daten.get("pfade", {})
        t = daten.get("texte", {})
        e = daten.get("erlaubt", {})
        a = daten.get("ablauf", {})

        def pf(name: str) -> Path | None:
            return (basis / p[name]).resolve() if p.get(name) else None

        return cls(
            basis=basis,
            personenliste=pf("personenliste"),
            schluessel_pfad=pf("schluessel"),
            rollen_pfad=pf("rollen"),
            bild_hinweis=t.get("bild_hinweis", "[Bild entfernt]"),
            hinweis_in_kopfzeile=bool(t.get("hinweis_in_kopfzeile", False)),
            erlaubte_texte=list(e.get("texte", [])),
            modus=a.get("modus", "pseudonym"),
            ner_modell=a.get("ner_modell", "de_core_news_lg") or None,
            firmen=bool(a.get("firmen", True)),
            zuordnung_pfad=pf("zuordnung"),
            entscheidungen_pfad=pf("entscheidungen"),
        )

    @property
    def schluessel(self) -> bytes:
        """Geheimer Schlüssel; wird beim ersten Zugriff erzeugt und gespeichert."""
        if self._schluessel is None:
            if self.schluessel_pfad is None:
                self._schluessel = secrets.token_bytes(32)  # nur für diesen Lauf
            elif self.schluessel_pfad.exists():
                self._schluessel = bytes.fromhex(self.schluessel_pfad.read_text().strip())
            else:
                self.schluessel_pfad.parent.mkdir(parents=True, exist_ok=True)
                self._schluessel = secrets.token_bytes(32)
                self.schluessel_pfad.write_text(self._schluessel.hex())
        return self._schluessel

    def kurz_id(self, wert: str, laenge: int = 6) -> str:
        """Stabile, nicht umkehrbare Kurz-ID (HMAC-SHA256) für Platzhalter."""
        d = hmac.new(self.schluessel, wert.encode("utf-8"), hashlib.sha256).hexdigest()
        return d[:laenge].upper()
