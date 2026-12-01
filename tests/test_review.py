"""Phase 3: Review-Server und Prüfentscheidungen (nur fiktive Daten)."""
from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from anonyminizer.pipeline import Lauf
from anonyminizer.review import ReviewDienst, starten

from conftest import docx_bauen, para, run
from test_anonymisierung import _dokument_text


@pytest.fixture
def server(config, tmp_path):
    config.entscheidungen_pfad = tmp_path / "privat" / "entscheidungen.json"
    body = (para(run("2091-60"), stil="Heading1")
            + para(run("Das Gesuch von Peter Probst betrifft die Firma Seeblick. Ruedi Quandt ist einverstanden."))
            + para(run("Die Projektleitung hat Pet. Probst übernommen.")))
    quelle = docx_bauen(tmp_path / "ein" / "r.docx", body=body, mit_kommentar=False)
    lauf = Lauf(config)
    lauf.ernten([quelle])
    dienst = ReviewDienst(lauf, [quelle.resolve()], quelle.parent.resolve(), (tmp_path / "aus").resolve())
    srv, url = starten(dienst, 0, oeffnen=False)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    token = url.split("t=")[1]
    basis = url.split("/?")[0]

    def anfrage(pfad, body=None, mit_token=True):
        req = urllib.request.Request(basis + pfad, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"X-Token": token if mit_token else "", "Content-Type": "application/json"})
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read()) if r.headers.get_content_type() == "application/json" else r.read()

    yield anfrage, lauf, quelle, tmp_path
    srv.shutdown()
    srv.server_close()


def _texte(dok, art=None):
    return [a["text"][t["s"]:t["e"]] for a in dok["absaetze"] for t in a["treffer"] if art in (None, t["art"])]


def test_token_pflicht(server):
    anfrage, *_ = server
    with pytest.raises(urllib.error.HTTPError) as e:
        anfrage("/api/dokumente", mit_token=False)
    assert e.value.code == 403
    assert anfrage("/api/dokumente")[0]["status"] == "offen"


def test_dokument_und_entscheide(server):
    anfrage, lauf, quelle, tmp_path = server
    dok = anfrage("/api/dokument/0")
    assert "Peter Probst" in _texte(dok)
    assert "Seeblick" not in _texte(dok)                          # nicht erkannt

    # übersehene Firma manuell erfassen, Fehlerkennung ablehnen
    anfrage("/api/hinzufuegen", {"text": "Seeblick", "art": "FIRMA", "dokument": quelle.name})
    nachname = [t for t in _texte(dok) if "Quandt" in t][0]
    anfrage("/api/ablehnen", {"text": nachname, "dokument": quelle.name})
    dok = anfrage("/api/dokument/0")
    assert "Seeblick" in _texte(dok, "FIRMA")
    assert nachname not in _texte(dok)

    # Personen zusammenführen -> derselbe Ersatz
    personen = {p["name"]: p for p in dok["personen"]}
    assert len(personen) >= 2
    a, b = list(personen.values())[:2]
    anfrage("/api/zusammenfuehren", {"von": a["schluessel"], "nach": b["schluessel"]})
    dok = anfrage("/api/dokument/0")
    ersatz = {t["ersatz"] for x in dok["absaetze"] for t in x["treffer"] if t["person"] == b["schluessel"]}
    assert len(ersatz) == 1

    # Entscheide gelten auch für normale Läufe (FR-73)
    lauf2 = Lauf(lauf.config)
    lauf2.ernten([quelle])
    lauf2.datei(quelle, tmp_path / "aus2" / quelle.name)
    doc = _dokument_text(tmp_path / "aus2" / quelle.name)
    assert "Seeblick" not in doc and "[FIRMA_" in doc


def test_freigabe(server):
    anfrage, lauf, quelle, tmp_path = server
    bericht = anfrage("/api/freigeben/0", {})
    assert bericht["status"] == "ok"
    assert Path(bericht["ausgabe"]).exists()
    assert anfrage("/api/dokumente")[0]["status"] == "ok"
    # spätere Änderung an den Entscheiden -> Freigabe als veraltet markiert
    anfrage("/api/ablehnen", {"text": "Probst", "dokument": quelle.name})
    assert anfrage("/api/dokumente")[0]["status"] == "veraltet"


def test_seite_wird_ausgeliefert(server):
    anfrage, *_ = server
    html = anfrage("/")
    assert b"Anonymizer Review" in html
