"""Kommandozeile: anonyminizer scan | run | verify"""
from __future__ import annotations

import argparse
import json
import socket
import sys
from collections import Counter
from pathlib import Path

from .config import Config
from .pipeline import Lauf, docx_dateien


def _netz_sperren() -> None:
    """NFR-01: Während der Verarbeitung keine Netzwerkverbindungen zulassen."""
    def verboten(*_a, **_k):
        raise RuntimeError("Netzwerkzugriff ist in anonyminizer gesperrt")
    socket.socket.connect = verboten  # type: ignore[method-assign]
    socket.create_connection = verboten  # type: ignore[assignment]


def _zusammenfassung(berichte: list[dict]) -> str:
    status = Counter(b.get("status") for b in berichte)
    ers: Counter = Counter()
    bilder = 0
    for b in berichte:
        ers.update(b.get("ersetzungen", {}))
        bilder += b.get("bereinigung", {}).get("bilder", 0)
    zeilen = [f"Dateien: {len(berichte)}  " + "  ".join(f"{k}: {v}" for k, v in sorted(status.items()))]
    if ers:
        zeilen.append("Ersetzungen: " + ", ".join(f"{k} {v}" for k, v in sorted(ers.items())))
    zeilen.append(f"Bilder entfernt: {bilder}")
    return "\n".join(zeilen)


def main(argv: list[str] | None = None) -> int:
    for strom in (sys.stdout, sys.stderr):
        try:
            strom.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except Exception:
            pass
    ap = argparse.ArgumentParser(prog="anonyminizer",
                                 description="Lokale Anonymisierung von Gemeinderatsprotokollen (DOCX)")
    ap.add_argument("--config", type=Path, help="Pfad zu anonyminizer.toml")
    ap.add_argument("--personen", type=Path, help="Excel-Personenliste (überschreibt Konfiguration)")
    sub = ap.add_subparsers(dest="befehl", required=True)

    p_run = sub.add_parser("run", help="Protokolle anonymisieren")
    p_run.add_argument("eingabe", type=Path, help="DOCX-Datei oder Ordner")
    p_run.add_argument("-o", "--ausgabe", type=Path, required=True, help="Ausgabeordner")

    p_scan = sub.add_parser("scan", help="nur erkennen und Bericht ausgeben (keine Ausgabe)")
    p_scan.add_argument("eingabe", type=Path)

    p_ver = sub.add_parser("verify", help="bestehende Ausgaben prüfen (Leak-Check)")
    p_ver.add_argument("eingabe", type=Path)

    args = ap.parse_args(argv)
    _netz_sperren()

    config = Config.laden(args.config)
    lauf = Lauf(config, args.personen)
    dateien = docx_dateien(args.eingabe)
    if not dateien:
        print("Keine DOCX-Dateien gefunden.", file=sys.stderr)
        return 1
    print(f"Personenliste: {lauf.liste_anzahl} Einträge, {len(lauf.register.personen)} Personen")

    if args.befehl == "verify":
        berichte = [lauf.verifizieren(f) for f in dateien]
        for b in berichte:
            print(f"{b['pruefung']['status']:10} {b['datei']}  Rest: {b['resterkennung']}")
        return 2 if any(b["pruefung"]["status"] != "ok" for b in berichte) else 0

    neu = lauf.ernten(dateien)
    print(f"Aus Präsenzlisten/Verteilern ergänzt: {neu} Personen")

    if args.befehl == "scan":
        berichte = []
        for f in dateien:
            b = lauf.datei(f, None)
            berichte.append(b)
            print(f"{b['status']:10} {f.name}")
        print(_zusammenfassung(berichte))
        return 0

    # run
    eingabe = args.eingabe.resolve()
    ausgabe = args.ausgabe.resolve()
    basis = eingabe if eingabe.is_dir() else eingabe.parent
    if ausgabe == basis or basis in ausgabe.parents:
        print("Ausgabeordner darf nicht im Eingabeordner liegen.", file=sys.stderr)
        return 1
    berichte = []
    for f in dateien:
        rel = f.resolve().relative_to(basis)
        if (ausgabe / rel).resolve() == f.resolve():
            print("Ausgabe würde Original überschreiben – abgebrochen.", file=sys.stderr)
            return 1
        try:
            b = lauf.datei(f, ausgabe / rel)
        except Exception as ex:  # eine defekte Datei soll den Lauf nicht stoppen
            b = {"datei": f.name, "status": "fehler", "fehler": type(ex).__name__}
        berichte.append(b)
        print(f"{b['status']:10} {f.name}")
    ausgabe.mkdir(parents=True, exist_ok=True)
    (ausgabe / "bericht.json").write_text(json.dumps(berichte, ensure_ascii=False, indent=1),
                                          encoding="utf-8")
    print(_zusammenfassung(berichte))
    print(f"Bericht: {ausgabe / 'bericht.json'}")
    return 2 if any(b["status"] in ("blockiert", "fehler") for b in berichte) else 0


if __name__ == "__main__":
    raise SystemExit(main())
