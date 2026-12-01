"""Review-Oberfläche (Phase 3, FR-70 bis FR-74): lokaler Webserver nur auf 127.0.0.1.

Jede Anfrage braucht das beim Start erzeugte Zufalls-Token (NFR-04). Die Seite zeigt Klartext –
sie ist nur für die prüfende Person auf diesem Rechner gedacht.
"""
from __future__ import annotations

import json
import secrets
import threading
import time
from collections import Counter, defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .docxpkg import Paket
from .erkennung import Treffer
from .pipeline import Lauf
from .pseudo import Pseudonymisierer
from .struktur import ist_leere_vorlage
from .textmodel import einheiten

STUFE = {"STRUKTUR": "sicher", "E-MAIL": "sicher", "IBAN": "sicher", "AHV": "sicher",
         "TELEFON": "sicher", "BESCHLUSS": "sicher", "GEBURTSDATUM": "sicher", "STERBEDATUM": "sicher",
         "PERSON": "hoch", "FIRMA": "hoch", "FUNKTION": "hoch", "ADRESSE": "hoch", "PARZELLE": "hoch",
         "ABSTIMMUNG": "hoch", "NEUTRAL": "hoch", "NACHNAME": "unsicher", "VORNAME": "unsicher"}
QUELLE_TEXT = {"ner": "Sprachmodell (NER)", "manuell": "manuell erfasst", "": "Regel/Liste"}


def _treffer_schluessel(tr: Treffer) -> str:
    return f"{tr.einheit.teil}:{tr.einheit.index}:{tr.start}:{tr.text}"


class ReviewDienst:
    def __init__(self, lauf: Lauf, dateien: list[Path], basis: Path, ausgabe: Path):
        self.lauf = lauf
        self.dateien = dateien
        self.basis = basis
        self.ausgabe = ausgabe
        self.lock = threading.Lock()
        self._cache: dict[int, tuple[int, dict]] = {}
        self._leer: dict[int, bool] = {}

    # ---- Dokumente -------------------------------------------------------------
    def _ist_leer(self, i: int) -> bool:
        if i not in self._leer:
            p = Paket.oeffnen(self.dateien[i])
            self._leer[i] = ist_leere_vorlage(einheiten("word/document.xml", p.xml("word/document.xml")))
        return self._leer[i]

    def liste(self) -> list[dict]:
        ent = self.lauf.entscheidungen
        out = []
        for i, f in enumerate(self.dateien):
            frei = ent.daten["freigegeben"].get(f.name)
            status = frei["status"] if frei else "offen"
            if frei and frei.get("version") != ent.version and status == "ok":
                status = "veraltet"     # nach der Freigabe wurden Entscheidungen geändert
            out.append({"id": i, "name": f.name, "ordner": str(f.parent.relative_to(self.basis))
                        if f.parent != self.basis else "", "status": status,
                        "geprueft": len(ent.geprueft(f.name))})
        return out

    def dokument(self, i: int) -> dict:
        ent = self.lauf.entscheidungen
        with self.lock:
            gecacht = self._cache.get(i)
            if gecacht and gecacht[0] == ent.version:
                geprueft = ent.geprueft(self.dateien[i].name)   # Bestätigungen ändern die Erkennung nicht
                for a in gecacht[1]["absaetze"]:
                    for t in a["treffer"]:
                        t["geprueft"] = t["k"] in geprueft
                return gecacht[1]
            f = self.dateien[i]
            if self._ist_leer(i):
                daten = {"id": i, "name": f.name, "leer": True, "absaetze": [], "personen": []}
                self._cache[i] = (ent.version, daten)
                return daten
            alle, treffer = self.lauf.analysieren(Paket.oeffnen(f), f.name)
            daten = self._aufbereiten(i, f, alle, treffer)
            self._cache[i] = (ent.version, daten)
            return daten

    def _aufbereiten(self, i: int, f: Path, alle, treffer: list[Treffer]) -> dict:
        lauf, ent = self.lauf, self.lauf.entscheidungen
        geprueft = ent.geprueft(f.name)
        nach_einheit: dict[int, list[Treffer]] = defaultdict(list)
        for tr in treffer:
            nach_einheit[id(tr.einheit)].append(tr)
        personen: dict[str, dict] = {}
        absaetze = []
        for e in alle:
            if e.stil == "#feld" or not e.norm.strip():
                continue
            liste = []
            for tr in sorted(nach_einheit.get(id(e), []), key=lambda x: x.start):
                person = lauf.erkenner.person_zu(tr.person)
                ersatz = lauf.ersetzer.ersatz(tr, person)
                k = _treffer_schluessel(tr)
                liste.append({"s": tr.start, "e": tr.ende, "art": tr.art, "ersatz": ersatz,
                              "person": person.schluessel if person else None,
                              "quelle": QUELLE_TEXT.get(tr.quelle, tr.quelle),
                              "stufe": "sicher" if tr.quelle == "manuell" else
                              ("mittel" if tr.quelle == "ner" else STUFE.get(tr.art, "hoch")),
                              "k": k, "geprueft": k in geprueft})
                if person is not None and tr.art != "FUNKTION":
                    eintrag = personen.setdefault(person.schluessel, {
                        "schluessel": person.schluessel, "name": person.vollname,
                        "rolle": lauf.register.rolle(person) if person.gruppe != "Person"
                        or person.schluessel in lauf.register.personen else "",
                        "pseudo": self._pseudo(person), "anzahl": 0, "varianten": Counter(),
                        "aliase": [k2 for k2, v in ent.daten["alias"].items() if v == person.schluessel]})
                    eintrag["anzahl"] += 1
                    eintrag["varianten"][tr.text] += 1
            absaetze.append({"i": e.index, "teil": e.teil, "stil": e.stil, "text": e.norm, "treffer": liste})
        for p in personen.values():
            p["varianten"] = [t for t, _ in p["varianten"].most_common()]
        return {"id": i, "name": f.name, "leer": False, "absaetze": absaetze,
                "personen": sorted(personen.values(), key=lambda x: (-x["anzahl"], x["name"])),
                "modus": lauf.ersetzer.modus}

    def _pseudo(self, person) -> str:
        e = self.lauf.ersetzer
        if isinstance(e, Pseudonymisierer):
            vn, nn = e._person_pseudo(person)
            return " ".join(vn + [nn])
        return self.lauf.register.platzhalter(person)

    # ---- Freigabe (FR-74) -----------------------------------------------------
    def freigeben(self, i: int) -> dict:
        f = self.dateien[i]
        with self.lock:
            ziel = self.ausgabe / f.resolve().relative_to(self.basis)
            bericht = self.lauf.datei(f, ziel)
            self.lauf.ersetzer.abschliessen()
            self.lauf.entscheidungen.freigabe_setzen(f.name, bericht["status"], bericht.get("ausgabe"))
        return bericht


def _handler(dienst: ReviewDienst, token: str):
    seite = resources.files("anonyminizer.web").joinpath("review.html").read_bytes()

    class Handler(BaseHTTPRequestHandler):
        server_version = "anonyminizer"

        def log_message(self, *args):   # keine Zugriffsprotokolle mit Pfaden/Namen in der Konsole
            pass

        def _senden(self, code: int, daten, typ="application/json; charset=utf-8"):
            roh = daten if isinstance(daten, bytes) else json.dumps(daten, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", typ)
            self.send_header("Content-Length", str(len(roh)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'")
            self.end_headers()
            self.wfile.write(roh)

        def _erlaubt(self) -> bool:
            if self.headers.get("Host", "").split(":")[0] not in ("127.0.0.1", "localhost"):
                return False
            if secrets.compare_digest(self.headers.get("X-Token", ""), token):
                return True
            q = parse_qs(urlparse(self.path).query)
            return secrets.compare_digest(q.get("t", [""])[0], token)

        def _json(self) -> dict:
            n = int(self.headers.get("Content-Length", 0) or 0)
            return json.loads(self.rfile.read(n) or b"{}") if n else {}

        def do_GET(self):
            if not self._erlaubt():
                return self._senden(403, {"fehler": "Zugriff verweigert"})
            pfad = urlparse(self.path).path
            try:
                if pfad == "/":
                    return self._senden(200, seite, "text/html; charset=utf-8")
                if pfad == "/api/dokumente":
                    return self._senden(200, dienst.liste())
                if pfad.startswith("/api/dokument/"):
                    return self._senden(200, dienst.dokument(int(pfad.rsplit("/", 1)[1])))
                if pfad == "/api/entscheidungen":
                    return self._senden(200, dienst.lauf.entscheidungen.liste())
                return self._senden(404, {"fehler": "unbekannt"})
            except Exception as ex:
                return self._senden(500, {"fehler": type(ex).__name__})

        def do_POST(self):
            if not self._erlaubt() or not self.headers.get("X-Token"):
                return self._senden(403, {"fehler": "Zugriff verweigert"})
            pfad = urlparse(self.path).path
            ent = dienst.lauf.entscheidungen
            try:
                d = self._json()
                dok = d.get("dokument") if not d.get("alle") else None
                if pfad == "/api/ablehnen":
                    return self._senden(200, ent.ablehnen(d["text"], dok))
                if pfad == "/api/hinzufuegen":
                    return self._senden(200, ent.hinzufuegen(d["text"], d["art"], dok))
                if pfad == "/api/zusammenfuehren":
                    ent.zusammenfuehren(d["von"], d["nach"])
                    return self._senden(200, {"ok": True})
                if pfad == "/api/trennen":
                    ent.trennen(d["von"])
                    return self._senden(200, {"ok": True})
                if pfad == "/api/bestaetigen":
                    for k in d.get("schluessel", []):
                        ent.bestaetigen(d["dokument"], k)
                    return self._senden(200, {"ok": True})
                if pfad == "/api/loeschen":
                    return self._senden(200, {"ok": ent.loeschen(d["id"])})
                if pfad.startswith("/api/freigeben/"):
                    return self._senden(200, dienst.freigeben(int(pfad.rsplit("/", 1)[1])))
                return self._senden(404, {"fehler": "unbekannt"})
            except (KeyError, ValueError) as ex:
                return self._senden(400, {"fehler": str(ex)})
            except Exception as ex:
                return self._senden(500, {"fehler": type(ex).__name__})

    return Handler


def starten(dienst: ReviewDienst, port: int = 0, oeffnen: bool = True) -> tuple[ThreadingHTTPServer, str]:
    token = secrets.token_urlsafe(24)
    server = ThreadingHTTPServer(("127.0.0.1", port), _handler(dienst, token))
    url = f"http://127.0.0.1:{server.server_address[1]}/?t={token}"
    if oeffnen:
        import webbrowser
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    return server, url
