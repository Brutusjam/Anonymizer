"""Verschlüsselte Zuordnungstabelle Original -> Pseudonym (FR-90 bis FR-92).

Format: b"ANZ1" | salt(16) | nonce(12) | AES-256-GCM(JSON)
Schlüssel: scrypt(Passphrase, salt). Ohne Passphrase wird nichts gespeichert; die Pseudonyme
sind trotzdem stabil, weil sie per HMAC aus dem geheimen Schlüssel abgeleitet werden.
"""
from __future__ import annotations

import json
import os
import secrets
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

MAGIC = b"ANZ1"
ENV_PASSPHRASE = "ANONYMINIZER_PASSPHRASE"


def _schluessel(passphrase: str, salt: bytes) -> bytes:
    return Scrypt(salt=salt, length=32, n=2**15, r=8, p=1).derive(passphrase.encode("utf-8"))


class Zuordnung:
    def __init__(self, pfad: Path | None, passphrase: str | None):
        self.pfad = pfad
        self.passphrase = passphrase
        self.daten: dict[str, dict[str, object]] = {}
        self.geaendert = False

    @classmethod
    def oeffnen(cls, pfad: Path | None, passphrase: str | None = None) -> "Zuordnung":
        passphrase = passphrase if passphrase is not None else os.environ.get(ENV_PASSPHRASE)
        z = cls(pfad, passphrase or None)
        if pfad and pfad.exists():
            if not z.passphrase:
                raise PermissionError(
                    f"Zuordnungstabelle {pfad.name} ist verschlüsselt – Passphrase in {ENV_PASSPHRASE} setzen")
            z.daten = z._entschluesseln(pfad.read_bytes())
        return z

    @property
    def aktiv(self) -> bool:
        return bool(self.pfad and self.passphrase)

    def _entschluesseln(self, roh: bytes) -> dict:
        if not roh.startswith(MAGIC):
            raise ValueError("unbekanntes Dateiformat")
        salt, nonce, ct = roh[4:20], roh[20:32], roh[32:]
        klar = AESGCM(_schluessel(self.passphrase, salt)).decrypt(nonce, ct, MAGIC)
        return json.loads(klar.decode("utf-8"))

    def holen(self, art: str, original: str):
        return self.daten.get(art, {}).get(original)

    def setzen(self, art: str, original: str, pseudo) -> None:
        bereich = self.daten.setdefault(art, {})
        if bereich.get(original) != pseudo:
            bereich[original] = pseudo
            self.geaendert = True

    def belegt(self, art: str) -> set:
        """Bereits vergebene Pseudonyme einer Art (Kollisionsschutz)."""
        return {json.dumps(v, ensure_ascii=False) for v in self.daten.get(art, {}).values()}

    def speichern(self) -> bool:
        if not self.aktiv or not self.geaendert:
            return False
        salt, nonce = secrets.token_bytes(16), secrets.token_bytes(12)
        klar = json.dumps(self.daten, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ct = AESGCM(_schluessel(self.passphrase, salt)).encrypt(nonce, klar, MAGIC)
        self.pfad.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.pfad.with_suffix(".tmp")
        tmp.write_bytes(MAGIC + salt + nonce + ct)
        tmp.replace(self.pfad)
        self.geaendert = False
        return True

    ARTEN_TEXT = {"person": "Person", "nachname": "Nachname", "vorname": "Vorname",
                  "beschluss": "Beschlussnummer", "E-MAIL": "E-Mail", "TELEFON": "Telefon",
                  "ADRESSE": "Adresse", "IBAN": "IBAN", "AHV": "AHV-Nr.", "PARZELLE": "Parzelle",
                  "GEBURTSDATUM": "Geburtsdatum", "STERBEDATUM": "Sterbedatum",
                  "ABSTIMMUNG": "Abstimmung", "FIRMA": "Firma"}

    def zeilen(self, suche: str = "") -> list[tuple[str, str, str]]:
        """Lesbare Zeilen (Art, Original, Ersatz) für die Ansicht, optional gefiltert."""
        s = suche.strip().casefold()
        out = []
        for art, bereich in self.daten.items():
            name = self.ARTEN_TEXT.get(art, art)
            for original, pseudo in bereich.items():
                if art == "person" and isinstance(pseudo, list):
                    ersatz = " ".join(list(pseudo[0]) + [pseudo[1]])
                    original = " ".join(w[:1].upper() + w[1:] for w in str(original).split())
                elif art in ("nachname", "vorname"):
                    ersatz = str(pseudo)
                    original = " ".join(w[:1].upper() + w[1:] for w in str(original).split())
                else:
                    ersatz = str(pseudo)
                if s and s not in f"{name} {original} {ersatz}".casefold():
                    continue
                out.append((name, str(original), ersatz))
        return sorted(out, key=lambda z: (z[0], z[1].casefold()))

    def statistik(self) -> dict[str, int]:
        return {k: len(v) for k, v in sorted(self.daten.items())}

    def vernichten(self) -> bool:
        """FR-92: Mapping löschen – danach sind die Daten nicht mehr re-identifizierbar."""
        if self.pfad and self.pfad.exists():
            groesse = self.pfad.stat().st_size
            with open(self.pfad, "r+b") as f:   # überschreiben, dann löschen
                f.write(secrets.token_bytes(groesse))
            self.pfad.unlink()
            self.daten = {}
            return True
        return False
