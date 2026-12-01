"""Ersetzungsstrategien: Platzhalter (Phase 1) und realistische Pseudonyme (Phase 2, FR-40 ff.)."""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import re
from importlib import resources

from .config import Config
from .erkennung import PARTIKEL_RE
from .personen import Person, Register, norm_name
from .zuordnung import Zuordnung

PERSONEN_ARTEN = {"PERSON", "NACHNAME", "VORNAME"}
MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September",
          "Oktober", "November", "Dezember"]
BEHALTEN = {"herr", "herrn", "frau", "dr.", "dr", "sel.", "sel", "prof.", "von", "van", "de", "und"}


def _liste(datei: str) -> list[str]:
    t = resources.files("anonyminizer.data").joinpath(datei).read_text(encoding="utf-8")
    return [z.strip() for z in t.splitlines() if z.strip() and not z.startswith("#")]


def _abschnitte(datei: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    aktuell = None
    for z in _liste(datei):
        m = re.fullmatch(r"\[(\w+)\]", z)
        if m:
            aktuell = out.setdefault(m.group(1), [])
        elif aktuell is not None:
            aktuell.append(z)
    return out


VORNAMEN_W = _liste("vornamen_w.txt")
VORNAMEN_M = _liste("vornamen_m.txt")
GESCHLECHT = {norm_name(v): "w" for v in VORNAMEN_W} | {norm_name(v): "m" for v in VORNAMEN_M}
POOLS = _abschnitte("pseudo.txt")


def ascii_klein(s: str) -> str:
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("é", "e"), ("è", "e"), ("à", "a"), ("ç", "c")):
        s = s.replace(a, b).replace(a.upper(), b)
    return re.sub(r"[^a-z]", "", s.lower())


class Platzhalter:
    """Phase-1-Verhalten: typisierte Platzhalter, keine Zuordnungstabelle."""
    modus = "platzhalter"

    def __init__(self, register: Register | None = None):
        self.register = register

    def ersatz(self, tr, person: Person | None) -> str:
        # Person neu bestimmen (z. B. nach „zusammenführen“ in der Review)
        if self.register and person is not None and (
                tr.art in PERSONEN_ARTEN or (tr.art == "STRUKTUR" and tr.person is not None)) \
                and tr.ersatz != "[NAME]":
            return self.register.platzhalter(person)
        return tr.ersatz

    def beschluesse_vorbereiten(self, nummern: set[str]) -> None:
        pass

    def abschliessen(self) -> bool:
        return False


class Pseudonymisierer:
    modus = "pseudonym"

    def __init__(self, config: Config, register: Register, zuordnung: Zuordnung):
        self.config = config
        self.register = register
        self.z = zuordnung
        echte = {norm_name(t) for p in register.personen.values() for t in [p.name] + p.name.split("-")}
        kombi = [a + b for a in POOLS["silben_a"] for b in POOLS["silben_b"]]
        self.nachnamen = [n for n in dict.fromkeys(POOLS["nachnamen"] + kombi) if norm_name(n) not in echte]
        # Originalname -> Pseudoname (1:1), damit Verwandtschaften und Kurzformen konsistent bleiben
        self._nn_belegt = set(self.z.daten.get("nachname", {}).values())
        self._vn_belegt = set(self.z.daten.get("vorname", {}).values())

    # ---- Hilfen -------------------------------------------------------------
    def _h(self, *teile: str) -> int:
        d = hmac.new(self.config.schluessel, "\x1f".join(teile).encode("utf-8"), hashlib.sha256)
        return int.from_bytes(d.digest()[:8], "big")

    def _wahl(self, pool: list[str], *teile: str, ausser: set[str] = frozenset()) -> str:
        kandidaten = [x for x in pool if norm_name(x) not in ausser] or pool
        return kandidaten[self._h(*teile) % len(kandidaten)]

    def _geschlecht(self, vorname: str, p: Person | None) -> str:
        g = GESCHLECHT.get(norm_name(vorname))
        if g:
            return g
        if p and any(re.search(r"(in|frau)\b", f) for f in p.funktionen):
            return "w"
        return "w" if self._h("g", vorname) % 2 else "m"

    # ---- Personen -----------------------------------------------------------
    def _nachname(self, original: str) -> str:
        k = norm_name(original)
        v = self.z.holen("nachname", k)
        if v:
            return v
        for versuch in range(400):
            c = self._wahl(self.nachnamen, "nn", k, str(versuch))
            if c not in self._nn_belegt:
                break
        self._nn_belegt.add(c)
        self.z.setzen("nachname", k, c)
        return c

    def _vorname(self, original: str, geschlecht: str) -> str:
        k = norm_name(original)
        v = self.z.holen("vorname", k)
        if v:
            return v
        pool = VORNAMEN_W if geschlecht == "w" else VORNAMEN_M
        for versuch in range(400):
            c = self._wahl(pool, "vn", k, str(versuch), ausser={k})
            if c not in self._vn_belegt:
                break
        self._vn_belegt.add(c)
        self.z.setzen("vorname", k, c)
        return c

    def _person_pseudo(self, p: Person) -> tuple[list[str], str]:
        vn = []
        for v in p.vornamen:
            g = self._geschlecht(v, p)
            # Initiale („R.“): eigener, vom Nachnamen abhängiger Vorname
            vn.append(self._vorname(v + " " + p.name if re.fullmatch(r"[A-ZÄÖÜ]\.", v) else v, g))
        if PARTIKEL_RE.match(p.name):
            name = self._nachname(p.name)
        else:
            name = "-".join(self._nachname(t) for t in p.name.split("-") if t)
        self.z.setzen("person", p.schluessel, [vn, name])
        return vn, name

    def _person_text(self, p: Person, text: str) -> str:
        pv, pn = self._person_pseudo(p)
        marken: list[str] = []

        def marke(wert: str) -> str:
            marken.append(wert)
            return f"\x00{len(marken) - 1}\x00"

        out = text
        # Nachname (inkl. Partikel, Doppelname, Genitiv)
        teile_o = [x for x in re.split(r"-", p.name) if x]
        teile_p = pn.split("-")
        name_rx = r"\s+".join(map(re.escape, p.name.split()))
        out = re.sub(rf"(?i)(?<!\w){name_rx}(?=s\b|'|\b)", lambda m: marke(pn), out)
        for i, t in enumerate(teile_o):
            if " " in t:
                continue
            ersatz = teile_p[min(i, len(teile_p) - 1)]
            out = re.sub(rf"(?<![\w\x00]){re.escape(t)}(?=s\b|'|\b)", lambda m, e=ersatz: marke(e), out)
        # Vornamen und Initialen
        for i, v in enumerate(p.vornamen):
            ersatz = pv[min(i, len(pv) - 1)] if pv else "Alex"
            if re.fullmatch(r"[A-ZÄÖÜ]\.", v):
                continue
            out = re.sub(rf"(?<![\w\x00]){re.escape(v)}(?=s\b|'|\b)", lambda m, e=ersatz: marke(e), out)
        out = re.sub(r"(?<![\w\x00])([A-ZÄÖÜ])\.", lambda m: marke((pv[0] if pv else "A")[0] + "."), out)
        # Rest: unbekannte Namensteile (Rufname, Tippfehler) -> erster Pseudo-Vorname
        def rest(m: re.Match) -> str:
            w = m.group(0)
            if norm_name(w) in BEHALTEN:
                return w
            return marke(pv[0] if pv else pn)
        out = re.sub(r"(?<![\w\x00])[A-ZÄÖÜ][\w'\-]*[\w]", rest, out)
        return re.sub(r"\x00(\d+)\x00", lambda m: marken[int(m.group(1))], out)

    def _person_aus_text(self, art: str, text: str) -> str:
        toks = [t for t in re.split(r"[\s,]+", text.strip()) if t]
        toks_n = [t for t in toks if norm_name(t) not in BEHALTEN]
        def grundform(t: str, bekannt) -> str:
            t = t.rstrip("'")
            if t.endswith("s") and not bekannt(t) and bekannt(t[:-1]):
                return t[:-1]          # Genitiv „Markus“ bleibt, „Brunners“ -> „Brunner“
            return t

        if art == "VORNAME" or (len(toks_n) == 1 and self.register.ist_vorname(toks_n[0]) and art != "NACHNAME"):
            w = grundform(toks_n[0], self.register.ist_vorname) if toks_n else text
            return text.replace(w, self._vorname(w, self._geschlecht(w, None)))
        if len(toks_n) == 1:
            w = grundform(toks_n[0], lambda x: bool(self.register.nach_nachname(x)))
            return text.replace(w, self._nachname(w))
        p = Person(toks_n[:-1], toks_n[-1], "Person", set(), "text")
        return self._person_text(p, text)

    # ---- Werte --------------------------------------------------------------
    def _datum(self, text: str, art: str) -> str:
        if re.fullmatch(r"\d{4}", text.strip()):           # Jahrgang
            return str(int(text) + (self._h("jg", text) % 5) - 2)
        m = re.fullmatch(r"(\d{1,2})\.(\s*)(\d{1,2})(\.?)(\s*)(\d{2,4})", text.strip())
        verschiebung = dt.timedelta(days=(self._h("datum", art, text) % 361) - 180)
        try:
            if m:
                jahr = int(m.group(6)) + (1900 if len(m.group(6)) == 2 else 0)
                d = dt.date(jahr, int(m.group(3)), int(m.group(1))) + verschiebung
                tag = f"{d.day:02d}" if len(m.group(1)) == 2 else str(d.day)
                mon = f"{d.month:02d}" if len(m.group(3)) == 2 else str(d.month)
                return f"{tag}.{m.group(2)}{mon}{m.group(4)}{m.group(5)}{d.year}"
            m = re.fullmatch(r"(\d{1,2})\.\s*(\w+)\s+(\d{4})", text.strip())
            if m and m.group(2) in MONATE:
                d = dt.date(int(m.group(3)), MONATE.index(m.group(2)) + 1, int(m.group(1))) + verschiebung
                return f"{d.day}. {MONATE[d.month - 1]} {d.year}"
        except ValueError:
            pass
        return "[GEBURTSDATUM]" if art == "GEBURTSDATUM" else "[STERBEDATUM]"

    def _ziffern(self, text: str, art: str, ab: int = 0) -> str:
        """Ziffern ab Position `ab` (gezählt in Ziffern) durch HMAC-Ziffern ersetzen, Format bleibt."""
        quelle = str(self._h(art, text)).rjust(20, "7")
        out, n = [], 0
        for c in text:
            if c.isdigit():
                out.append(c if n < ab else quelle[n % len(quelle)])
                n += 1
            else:
                out.append(c)
        return "".join(out)

    def _iban(self, text: str) -> str:
        konto = str(self._h("iban", text)).rjust(12, "3")[:12]
        bban = "00000" + konto
        pruef = 98 - int("".join(str(int(c, 36)) for c in bban + "CH00")) % 97
        roh = f"CH{pruef:02d}{bban}"
        return " ".join(roh[i:i + 4] for i in range(0, len(roh), 4)) if " " in text else roh

    def _email(self, text: str) -> str:
        lokal = text.split("@")[0]
        nn = ascii_klein(self._wahl(self.nachnamen, "mail", text))
        domain = self._wahl(POOLS["domains"], "domain", text.split("@")[-1])
        if re.search(r"[._]", lokal):
            vn = ascii_klein(self._wahl(VORNAMEN_W + VORNAMEN_M, "mailvn", text))
            return f"{vn}.{nn}@{domain}"
        return f"kontakt.{nn}@{domain}"

    def _adresse(self, text: str) -> str:
        m = re.search(r"(\d{1,4})(\s?)([a-zA-Z])?$", text.strip())
        strasse = self._wahl(POOLS["strassen"], "strasse", text)
        nr = 1 + self._h("nr", text) % 60
        zusatz = (m.group(2) + m.group(3)) if m and m.group(3) else ""
        return f"{strasse} {nr}{zusatz}"

    def _abstimmung(self, text: str) -> str:
        m = re.search(r"(\d{1,2})\s*:\s*(\d{1,2})", text)
        if not m:
            return self._ziffern(text, "abst")
        a, b = int(m.group(1)), int(m.group(2))
        total = a + b
        if a == b or total < 3:
            return text
        mehr, minder = max(a, b), min(a, b)
        moegliche = [x for x in range(total // 2 + 1, total) if x != mehr] or [mehr]
        neu_mehr = moegliche[self._h("abst", text) % len(moegliche)]
        na, nb = (neu_mehr, total - neu_mehr) if a > b else (total - neu_mehr, neu_mehr)
        return text[:m.start()] + f"{na}:{nb}" + text[m.end():]

    def _firma(self, text: str) -> str:
        m = re.search(r"\b(AG|GmbH|SA|Sàrl|KLG|Genossenschaft)\b", text)
        stamm = self._wahl(POOLS["firmen"], "firma", text)
        branche = re.findall(r"\b(Architekten|Ingenieure|Planer|Bau|Holzbau|Treuhand|Elektro|"
                             r"Gartenbau|Immobilien|Transport|Garage|Sanitär|Malerei|Consulting|"
                             r"Informatik|Brandschutz|Baugeschäft)\b", text)
        teile = [stamm] + list(dict.fromkeys(branche))
        return " ".join(teile + ([m.group(1)] if m else []))

    def beschluesse_vorbereiten(self, nummern: set[str]) -> None:
        """Pro Jahr monoton umnummerieren, damit die Reihenfolge erhalten bleibt (FR-42)."""
        jahre: dict[str, list[int]] = {}
        for nr in nummern:
            j, n = nr.split("-")
            jahre.setdefault(j, []).append(int(n))
        for j, liste in jahre.items():
            vorhanden = {int(k.split("-")[1]): int(v.split("-")[1])
                         for k, v in self.z.daten.get("beschluss", {}).items() if k.startswith(j + "-")}
            akt = max(vorhanden.values(), default=self._h("bstart", j) % 9)
            for n in sorted(set(liste)):
                if n in vorhanden:
                    continue
                akt += 1 + self._h("bschritt", j, str(n)) % 3
                self.z.setzen("beschluss", f"{j}-{n}", f"{j}-{akt}")

    def _beschluss(self, text: str) -> str:
        m = re.search(r"((?:19|20)\d{2})\s*-\s*(\d{1,4})", text)
        if not m:
            return text
        key = f"{m.group(1)}-{int(m.group(2))}"
        neu = self.z.holen("beschluss", key)
        if not neu:
            self.beschluesse_vorbereiten({key})
            neu = self.z.holen("beschluss", key)
        return text[:m.start()] + neu + text[m.end():]

    # ---- Einstieg -----------------------------------------------------------
    def ersatz(self, tr, person: Person | None) -> str:
        art, text = tr.art, tr.text
        if art in PERSONEN_ARTEN or (art == "STRUKTUR" and tr.person is not None):
            if tr.ersatz == "[NAME]":
                return self._person_aus_text("NACHNAME", text)
            if person is not None:
                return self._person_text(person, text)
            return self._person_aus_text(art, text)
        bekannt = self.z.holen(art, text)
        if bekannt is not None and art not in ("BESCHLUSS",):
            return bekannt
        if art == "BESCHLUSS":
            return self._beschluss(text)
        neu = {
            "E-MAIL": self._email,
            "IBAN": self._iban,
            "ADRESSE": self._adresse,
            "ABSTIMMUNG": self._abstimmung,
            "FIRMA": self._firma,
            "TELEFON": lambda t: self._ziffern(t, "tel", ab=3),
            "AHV": lambda t: self._ziffern(t, "ahv", ab=3),
            "PARZELLE": lambda t: self._ziffern(t, "parz"),
            "GEBURTSDATUM": lambda t: self._datum(t, "GEBURTSDATUM"),
            "STERBEDATUM": lambda t: self._datum(t, "STERBEDATUM"),
        }.get(art)
        if neu is None:
            return tr.ersatz
        wert = neu(text)
        self.z.setzen(art, text, wert)
        return wert

    def abschliessen(self) -> bool:
        return self.z.speichern()
