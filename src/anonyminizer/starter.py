"""Startfenster für den Desktop: Ordner wählen, prüfen oder alle anonymisieren.

Start ohne Konsolenfenster:  .venv\\Scripts\\pythonw.exe -m anonyminizer.starter
"""
from __future__ import annotations

import json
import os
import queue
import threading
import tkinter as tk
import webbrowser
from collections import Counter
from importlib import resources
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

from .config import Config
from .pipeline import Lauf, basis_pruefen, docx_dateien, verarbeiten
from .zuordnung import ENV_PASSPHRASE

PROJEKT = Path(__file__).resolve().parents[2]
CONFIG_PFAD = PROJEKT / "anonyminizer.toml"
EINSTELLUNGEN = PROJEKT / "data" / "private" / "starter.json"


def _netz_sperren() -> None:
    from .cli import _netz_sperren as sperren
    sperren()


class Starter:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.q: queue.Queue = queue.Queue()
        self.arbeit: threading.Thread | None = None
        self.abbruch = False
        self.server = None
        self.url: str | None = None
        self.lauf: Lauf | None = None

        root.title("Anonymizer – Gemeinderatsprotokolle")
        root.minsize(640, 520)
        try:
            bild = tk.PhotoImage(data=resources.files("anonyminizer.web").joinpath("anonymizer.png").read_bytes())
            root.iconphoto(True, bild)
        except Exception:
            pass

        gesp = self._laden()
        self.eingabe = tk.StringVar(value=gesp.get("eingabe", r"D:\Proto"))
        self.ausgabe = tk.StringVar(value=gesp.get("ausgabe", str(PROJEKT / "data" / "private" / "ausgabe")))
        self.modus = tk.StringVar(value=gesp.get("modus", "pseudonym"))
        self.ner = tk.BooleanVar(value=gesp.get("ner", True))
        self.firmen = tk.BooleanVar(value=gesp.get("firmen", True))
        self.pass_ = tk.StringVar(value="")
        self._aufbauen()
        root.protocol("WM_DELETE_WINDOW", self.beenden)
        root.after(150, self._abholen)

    # ---- Oberfläche ---------------------------------------------------------------
    def _aufbauen(self) -> None:
        r = self.root
        pad = {"padx": 10, "pady": 4}
        rahmen = ttk.Frame(r, padding=12)
        rahmen.pack(fill="both", expand=True)
        rahmen.columnconfigure(1, weight=1)

        ttk.Label(rahmen, text="Protokolle (Ordner)").grid(row=0, column=0, sticky="w", **pad)
        ttk.Entry(rahmen, textvariable=self.eingabe).grid(row=0, column=1, sticky="ew", **pad)
        ttk.Button(rahmen, text="Wählen …", command=lambda: self._ordner(self.eingabe)).grid(row=0, column=2, **pad)

        ttk.Label(rahmen, text="Ausgabe (Ordner)").grid(row=1, column=0, sticky="w", **pad)
        ttk.Entry(rahmen, textvariable=self.ausgabe).grid(row=1, column=1, sticky="ew", **pad)
        ttk.Button(rahmen, text="Wählen …", command=lambda: self._ordner(self.ausgabe)).grid(row=1, column=2, **pad)

        opt = ttk.LabelFrame(rahmen, text="Einstellungen", padding=8)
        opt.grid(row=2, column=0, columnspan=3, sticky="ew", **pad)
        ttk.Radiobutton(opt, text="Pseudonyme (realistische Ersatznamen)", value="pseudonym",
                        variable=self.modus).grid(row=0, column=0, sticky="w")
        ttk.Radiobutton(opt, text="Platzhalter ([PERSON_…])", value="platzhalter",
                        variable=self.modus).grid(row=0, column=1, sticky="w", padx=12)
        ttk.Checkbutton(opt, text="Sprachmodell für unbekannte Namen (langsamer)",
                        variable=self.ner).grid(row=1, column=0, sticky="w")
        ttk.Checkbutton(opt, text="Firmen ersetzen", variable=self.firmen).grid(row=1, column=1, sticky="w", padx=12)
        ttk.Label(opt, text="Passphrase Zuordnungstabelle (optional)").grid(row=2, column=0, sticky="w", pady=(6, 0))
        ttk.Entry(opt, textvariable=self.pass_, show="•", width=32).grid(row=2, column=1, sticky="w", padx=12, pady=(6, 0))

        knoepfe = ttk.Frame(rahmen)
        knoepfe.grid(row=3, column=0, columnspan=3, sticky="ew", **pad)
        self.k_review = ttk.Button(knoepfe, text="Prüfoberfläche öffnen", command=self.review)
        self.k_review.pack(side="left")
        self.k_run = ttk.Button(knoepfe, text="Alle anonymisieren", command=self.alle)
        self.k_run.pack(side="left", padx=8)
        self.k_stopp = ttk.Button(knoepfe, text="Abbrechen", command=self.stoppen, state="disabled")
        self.k_stopp.pack(side="left")
        ttk.Button(knoepfe, text="Ausgabe öffnen", command=self.ausgabe_oeffnen).pack(side="right")
        ttk.Button(knoepfe, text="Zuordnung anzeigen", command=self.zuordnung_anzeigen).pack(side="right", padx=8)

        self.balken = ttk.Progressbar(rahmen, mode="determinate")
        self.balken.grid(row=4, column=0, columnspan=3, sticky="ew", **pad)
        self.status = tk.StringVar(value="Bereit. Alles läuft lokal auf diesem Rechner.")
        ttk.Label(rahmen, textvariable=self.status).grid(row=5, column=0, columnspan=3, sticky="w", **pad)
        self.log = ScrolledText(rahmen, height=12, state="disabled", font=("Consolas", 9))
        self.log.grid(row=6, column=0, columnspan=3, sticky="nsew", **pad)
        rahmen.rowconfigure(6, weight=1)

    def _ordner(self, var: tk.StringVar) -> None:
        pfad = filedialog.askdirectory(initialdir=var.get() or None)
        if pfad:
            var.set(str(Path(pfad)))

    def _schreiben(self, text: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _beschaeftigt(self, ja: bool) -> None:
        for k in (self.k_review, self.k_run):
            k.configure(state="disabled" if ja else "normal")
        self.k_stopp.configure(state="normal" if ja else "disabled")

    # ---- Einstellungen merken (nur Pfade und Schalter, keine Passphrase) ------------
    def _laden(self) -> dict:
        try:
            return json.loads(EINSTELLUNGEN.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _merken(self) -> None:
        try:
            EINSTELLUNGEN.parent.mkdir(parents=True, exist_ok=True)
            EINSTELLUNGEN.write_text(json.dumps({"eingabe": self.eingabe.get(), "ausgabe": self.ausgabe.get(),
                                                 "modus": self.modus.get(), "ner": self.ner.get(),
                                                 "firmen": self.firmen.get()}, indent=1), encoding="utf-8")
        except Exception:
            pass

    # ---- Vorbereitung ----------------------------------------------------------------
    def _pruefen(self) -> tuple[Path, Path] | None:
        eingabe, ausgabe = Path(self.eingabe.get().strip()), Path(self.ausgabe.get().strip())
        if not eingabe.exists():
            messagebox.showerror("Anonymizer", "Der Protokoll-Ordner existiert nicht.")
            return None
        try:
            basis_pruefen(eingabe, ausgabe)
        except ValueError as ex:
            messagebox.showerror("Anonymizer", str(ex))
            return None
        self._merken()
        return eingabe, ausgabe

    def _optionen(self) -> dict:
        """Im Hauptthread lesen – tkinter-Variablen sind nicht threadsicher."""
        return {"pass": self.pass_.get(), "modus": self.modus.get(), "firmen": self.firmen.get(),
                "ner": self.ner.get()}

    def _lauf(self, dateien: list[Path], opt: dict) -> Lauf:
        """Im Arbeits-Thread: Konfiguration, Personenliste, Ernte."""
        if opt["pass"]:
            os.environ[ENV_PASSPHRASE] = opt["pass"]
        else:
            os.environ.pop(ENV_PASSPHRASE, None)
        config = Config.laden(CONFIG_PFAD if CONFIG_PFAD.exists() else None)
        config.modus = opt["modus"]
        config.firmen = opt["firmen"]
        if not opt["ner"]:
            config.ner_modell = None
        elif config.ner_modell:
            from . import ner
            self.q.put(("status", "Sprachmodell wird geladen …"))
            if not ner.verfuegbar(config.ner_modell):
                self.q.put(("log", "Sprachmodell nicht installiert – ohne NER."))
                config.ner_modell = None
        lauf = Lauf(config)
        self.q.put(("log", f"Personenliste: {len(lauf.register.personen)} Personen"))
        self.q.put(("status", f"Personen aus {len(dateien)} Protokollen werden gesammelt …"))
        neu = lauf.ernten(dateien)
        self.q.put(("log", f"Aus Präsenzlisten/Verteilern ergänzt: {neu} Personen"))
        lauf.ersetzer   # Zuordnungstabelle jetzt öffnen (Passphrase-Fehler früh melden)
        return lauf

    def _im_hintergrund(self, ziel) -> None:
        self.abbruch = False
        self._beschaeftigt(True)

        def huelle():
            try:
                ziel()
            except PermissionError as ex:
                self.q.put(("fehler", str(ex)))
            except Exception as ex:
                self.q.put(("fehler", f"{type(ex).__name__}: {ex}"))
            finally:
                self.q.put(("fertig", None))

        self.arbeit = threading.Thread(target=huelle, daemon=True)
        self.arbeit.start()

    # ---- Aktionen ----------------------------------------------------------------------
    def alle(self) -> None:
        pfade = self._pruefen()
        if not pfade:
            return
        eingabe, ausgabe = pfade
        opt = self._optionen()

        def arbeit():
            dateien = docx_dateien(eingabe)
            if not dateien:
                self.q.put(("fehler", "Keine DOCX-Dateien gefunden."))
                return
            lauf = self._lauf(dateien, opt)
            self.q.put(("max", len(dateien)))

            def melden(i, n, b):
                self.q.put(("fortschritt", i))
                self.q.put(("status", f"{i}/{n} verarbeitet"))
                self.q.put(("log", f"{b['status']:10} {b['datei']}"))

            berichte = verarbeiten(lauf, dateien, eingabe, ausgabe, melden, lambda: self.abbruch)
            if lauf.ersetzer.abschliessen():
                self.q.put(("log", "Zuordnungstabelle verschlüsselt gespeichert."))
            st = Counter(b["status"] for b in berichte)
            zusammen = ", ".join(f"{k}: {v}" for k, v in sorted(st.items()))
            self.q.put(("log", f"Fertig – {len(berichte)} Dateien ({zusammen})"))
            self.q.put(("status", "Fertig" + (" – abgebrochen" if self.abbruch else "") + f". {zusammen}"))
            if st.get("blockiert"):
                self.q.put(("hinweis", f"{st['blockiert']} Datei(en) wurden blockiert (Leak-Check) und liegen in "
                                      "„_blockiert“. Bitte in der Prüfoberfläche ansehen."))

        self._im_hintergrund(arbeit)

    def review(self) -> None:
        if self.server is not None:
            webbrowser.open(self.url)
            return
        pfade = self._pruefen()
        if not pfade:
            return
        eingabe, ausgabe = pfade
        opt = self._optionen()

        def arbeit():
            from .review import ReviewDienst, starten

            dateien = docx_dateien(eingabe)
            if not dateien:
                self.q.put(("fehler", "Keine DOCX-Dateien gefunden."))
                return
            lauf = self._lauf(dateien, opt)
            basis = basis_pruefen(eingabe, ausgabe)
            dienst = ReviewDienst(lauf, [f.resolve() for f in dateien], basis, ausgabe.resolve())
            server, url = starten(dienst, 0, oeffnen=True)
            self.lauf, self.server, self.url = lauf, server, url
            threading.Thread(target=server.serve_forever, daemon=True).start()
            self.q.put(("review", url))

        self._im_hintergrund(arbeit)

    def zuordnung_anzeigen(self) -> None:
        """Verschlüsselte Zuordnungstabelle nur ansehen (kein Export)."""
        from tkinter import simpledialog

        from .zuordnung import Zuordnung

        config = Config.laden(CONFIG_PFAD if CONFIG_PFAD.exists() else None)
        pfad = config.zuordnung_pfad
        if not pfad or not pfad.exists():
            messagebox.showinfo("Anonymizer", "Es gibt noch keine Zuordnungstabelle.\n\n"
                                "Sie entsteht, wenn Sie im Modus „Pseudonyme“ mit einer Passphrase anonymisieren.")
            return
        passphrase = self.pass_.get() or simpledialog.askstring(
            "Zuordnung anzeigen", "Passphrase der Zuordnungstabelle:", show="•", parent=self.root)
        if not passphrase:
            return
        try:
            z = Zuordnung.oeffnen(pfad, passphrase)
        except Exception:
            messagebox.showerror("Anonymizer", "Die Passphrase ist falsch oder die Datei ist beschädigt.")
            return
        ZuordnungsFenster(self.root, z)

    def stoppen(self) -> None:
        self.abbruch = True
        self.status.set("Wird nach der aktuellen Datei abgebrochen …")

    def ausgabe_oeffnen(self) -> None:
        pfad = Path(self.ausgabe.get())
        if pfad.exists():
            os.startfile(pfad)  # type: ignore[attr-defined]
        else:
            messagebox.showinfo("Anonymizer", "Der Ausgabeordner existiert noch nicht.")

    def beenden(self) -> None:
        if self.arbeit and self.arbeit.is_alive():
            if not messagebox.askyesno("Anonymizer", "Es läuft noch eine Verarbeitung. Trotzdem beenden?"):
                return
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            if self.lauf:
                self.lauf.ersetzer.abschliessen()
        self.root.destroy()

    # ---- Meldungen aus dem Arbeits-Thread -------------------------------------------------
    def _abholen(self) -> None:
        try:
            while True:
                art, wert = self.q.get_nowait()
                if art == "log":
                    self._schreiben(wert)
                elif art == "status":
                    self.status.set(wert)
                elif art == "max":
                    self.balken.configure(maximum=wert, value=0)
                elif art == "fortschritt":
                    self.balken.configure(value=wert)
                elif art == "fehler":
                    self._schreiben("Fehler: " + wert)
                    messagebox.showerror("Anonymizer", wert)
                elif art == "hinweis":
                    messagebox.showwarning("Anonymizer", wert)
                elif art == "review":
                    self.status.set("Prüfoberfläche läuft im Browser. Fenster offen lassen, solange Sie prüfen.")
                    self._schreiben("Prüfoberfläche gestartet (nur auf diesem Rechner erreichbar).")
                    self.k_review.configure(text="Prüfoberfläche erneut im Browser öffnen")
                elif art == "fertig":
                    self._beschaeftigt(False)
                    if self.server is not None:
                        self.k_run.configure(state="disabled")   # nicht gleichzeitig mit der Review
        except queue.Empty:
            pass
        self.root.after(150, self._abholen)


class ZuordnungsFenster:
    """Ansicht Original -> Ersatz mit Suche. Inhalt bleibt nur im Speicher und wird beim Schliessen verworfen."""

    def __init__(self, eltern: tk.Tk, zuordnung):
        self.z = zuordnung
        self.w = tk.Toplevel(eltern)
        self.w.title("Zuordnungstabelle – vertraulich")
        self.w.geometry("760x520")
        self.w.transient(eltern)
        rahmen = ttk.Frame(self.w, padding=10)
        rahmen.pack(fill="both", expand=True)

        oben = ttk.Frame(rahmen)
        oben.pack(fill="x")
        ttk.Label(oben, text="Suchen:").pack(side="left")
        self.suche = tk.StringVar()
        feld = ttk.Entry(oben, textvariable=self.suche, width=40)
        feld.pack(side="left", padx=6)
        feld.focus_set()
        self.anzahl = tk.StringVar()
        ttk.Label(oben, textvariable=self.anzahl).pack(side="left", padx=10)

        spalten = ("art", "original", "ersatz")
        self.liste = ttk.Treeview(rahmen, columns=spalten, show="headings")
        for s, titel, breite in (("art", "Art", 130), ("original", "Original", 300), ("ersatz", "Ersatz", 300)):
            self.liste.heading(s, text=titel)
            self.liste.column(s, width=breite, anchor="w")
        rollen = ttk.Scrollbar(rahmen, orient="vertical", command=self.liste.yview)
        self.liste.configure(yscrollcommand=rollen.set)
        self.liste.pack(side="left", fill="both", expand=True, pady=(8, 0))
        rollen.pack(side="right", fill="y", pady=(8, 0))

        ttk.Label(self.w, text="Enthält Klartext der Originale. Nur am eigenen Bildschirm ansehen – "
                               "es wird nichts gespeichert oder exportiert.", padding=(10, 4)).pack(anchor="w")
        self.suche.trace_add("write", lambda *_: self.fuellen())
        self.w.protocol("WM_DELETE_WINDOW", self.schliessen)
        self.fuellen()

    def fuellen(self) -> None:
        self.liste.delete(*self.liste.get_children())
        zeilen = self.z.zeilen(self.suche.get())
        for z in zeilen[:5000]:
            self.liste.insert("", "end", values=z)
        gesamt = sum(len(v) for v in self.z.daten.values())
        mehr = " (erste 5000)" if len(zeilen) > 5000 else ""
        self.anzahl.set(f"{len(zeilen)} von {gesamt} Einträgen{mehr}")

    def schliessen(self) -> None:
        self.z.daten = {}
        self.w.destroy()


def main() -> None:
    _netz_sperren()
    root = tk.Tk()
    try:
        ttk.Style().theme_use("vista")
    except Exception:
        pass
    Starter(root)
    root.mainloop()


if __name__ == "__main__":
    main()
