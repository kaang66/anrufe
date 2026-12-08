#!/usr/bin/env python3
"""Anrufsystem: lokaler Server auf dem Mac, Handy verbindet sich im WLAN.

  /              Handy: Liste, Anrufen, Ergebnis, Diktat, Pruefen
  /schreibtisch  Mac: aktiver Lead gross, Einwand-Karten, Live-Transkript
  /auswertung    Stufe 2: Zahlen ueber alle Anrufe
  /api/...       JSON, Server-Sent Events unter /api/ereignisse

Start: ./start.sh   (oder python3 server.py [--port 8791])
Nur Python-Standardbibliothek. Daten liegen in daten/ (oder $ANRUFE_DATEN).
"""
from __future__ import annotations

import json
import pathlib
import queue
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import auswertung
import eintragen
import glaetten
import infos
import tagesliste

HIER = pathlib.Path(__file__).resolve().parent
PROTOKOLL = eintragen.DATEN / "anrufe-server.log"
PORT_AKTIV = 8791


def lade_json(name: str, standard):
    try:
        return json.loads((HIER / name).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return standard


def texte_laden() -> dict:
    """texte.json plus einstellungen.json; {name} und {firma} werden in allen Texten ersetzt."""
    e = eintragen.einstellungen()
    t = {**lade_json("texte.json", {}), **{k: v for k, v in e.items() if k not in ("ki_befehl", "port")}}
    for k, v in t.items():
        if isinstance(v, str):
            t[k] = v.replace("{name}", str(e.get("name", ""))).replace("{firma}", str(e.get("firma", "")))
        elif k == "leitfaden" and isinstance(v, list):
            t[k] = [{a: str(b).replace("{name}", str(e.get("name", ""))).replace("{firma}", str(e.get("firma", ""))) for a, b in x.items()} for x in v]
    return t


def protokoll(text: str) -> None:
    try:
        with open(PROTOKOLL, "a", encoding="utf-8") as f:
            f.write(f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} {text}\n")
    except OSError:
        pass


# ------------------------------------------------------------------ Hoerer
class Hoerer:
    """Startet ./hoeren (Mac-Mikro -> Transkript) und meldet Zeilen an den Zustand."""

    def __init__(self, zustand: "Zustand"):
        self.z = zustand
        self.proz: subprocess.Popen | None = None
        self.zweck = ""
        self.final: dict | None = None
        self.lock = threading.Lock()

    def laeuft(self) -> bool:
        return self.proz is not None and self.proz.poll() is None

    def start(self, zweck: str, stille: float, maximal: float) -> bool:
        with self.lock:
            self.stop_intern(warten=2)
            bin_ = HIER / "hoeren"
            if not bin_.exists():
                self.z.setze(mikro="hoeren fehlt: swiftc -O hoeren.swift -o hoeren")
                return False
            cmd = [str(bin_), "--stille", str(stille), "--max", str(maximal)]
            geraet = self.z.texte.get("mikro_geraet")
            if geraet:
                cmd += ["--geraet", str(geraet)]
            try:
                self.proz = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                             stderr=subprocess.DEVNULL, text=True, bufsize=1)
            except OSError as ex:
                self.z.setze(mikro=f"hoeren startet nicht: {ex}")
                return False
            self.zweck = zweck
            self.final = None
            self.z.setze(mikro="startet", transkript="", pegel=-100)
            threading.Thread(target=self._lesen, args=(self.proz, zweck), daemon=True).start()
            return True

    def _lesen(self, proz: subprocess.Popen, zweck: str) -> None:
        for zeile in proz.stdout:
            try:
                m = json.loads(zeile)
            except json.JSONDecodeError:
                continue
            t = m.get("t")
            if t == "bereit":
                self.z.setze(mikro="bereit: " + str(m.get("geraet", "")))
            elif t == "hinweis":
                self.z.setze(mikro=str(m.get("text", "")))
            elif t == "pegel":
                self.z.setze(pegel=m.get("db", -100), still=True)
            elif t == "zwischen":
                self.z.setze(transkript=m.get("text", ""))
            elif t == "fehler":
                self.z.setze(mikro="FEHLER: " + str(m.get("text", "")))
                protokoll("hoeren: " + str(m.get("text", "")))
            elif t == "final":
                self.final = m
                self.z.setze(transkript=m.get("text", ""), mikro="aus", pegel=-100)
                self.z.hoerer_fertig(zweck, m)
        proz.wait()
        if self.final is None:
            self.z.setze(mikro="aus", pegel=-100)
            self.z.hoerer_fertig(zweck, {"text": self.z.lese("transkript"), "grund": "abbruch"})

    def stop_intern(self, warten: float = 8) -> dict | None:
        p = self.proz
        if p is None:
            return self.final
        if p.poll() is None:
            try:
                p.stdin.close()
            except OSError:
                pass
            ende = time.time() + warten
            while p.poll() is None and time.time() < ende:
                time.sleep(0.05)
            if p.poll() is None:
                p.kill()
        self.proz = None
        return self.final

    def stop(self) -> dict | None:
        with self.lock:
            return self.stop_intern()


# ------------------------------------------------------------------ Zustand
class Zustand:
    PHASEN = ("liste", "anruf", "ansage", "aufnahme", "diktat", "pruefen")

    def __init__(self):
        self.lock = threading.RLock()
        self.v = 0
        self.abos: list[queue.Queue] = []
        self.karten = lade_json("karten.json", [])
        self.texte = texte_laden()
        self.d = {
            "phase": "liste", "modus": "diktat", "aktiv": None, "anruf": None,
            "transkript": "", "gespraech": "", "pegel": -100, "mikro": "aus",
            "meldung": "", "glaettung_laeuft": [],
        }
        alt = eintragen.zustand_laden()
        for k in ("phase", "modus", "aktiv", "anruf", "transkript", "gespraech"):
            if k in alt:
                self.d[k] = alt[k]
        if self.d["phase"] in ("diktat", "aufnahme"):
            # Mikro laeuft nach Neustart nicht mehr: sauber auf Pruefen
            self.d["phase"] = "pruefen" if self.d["phase"] == "diktat" else "anruf"
        self.liste = {}
        self.hoerer = Hoerer(self)
        self.liste_neu()

    # --- Grundfunktionen
    def lese(self, k):
        with self.lock:
            return self.d.get(k)

    def setze(self, still: bool = False, **kw) -> None:
        with self.lock:
            self.d.update(kw)
            if not still:
                self.v += 1
                self._sichern()
        self._melden()

    def _sichern(self) -> None:
        try:
            eintragen.zustand_speichern({k: self.d[k] for k in ("phase", "modus", "aktiv", "anruf", "transkript", "gespraech")})
        except OSError:
            pass

    def _melden(self) -> None:
        with self.lock:
            abos = list(self.abos)
        for q in abos:
            try:
                q.put_nowait(1)
            except queue.Full:
                pass

    def abonnieren(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=50)
        with self.lock:
            self.abos.append(q)
        return q

    def abbestellen(self, q: queue.Queue) -> None:
        with self.lock:
            if q in self.abos:
                self.abos.remove(q)

    # --- Liste
    def liste_neu(self) -> None:
        anzahl = int(self.texte.get("anzahl_neu", 40))
        weg = uebersprungen_heute()
        try:
            l = tagesliste.tagesliste(anzahl + len(weg))
        except Exception as ex:
            protokoll(f"tagesliste: {ex}")
            l = {"datum": date.today().isoformat(), "wiedervorlage": [], "nochmal": [], "neu": [], "erledigt": []}
        # Heute uebersprungene Leads raus; "neu" wird aus den Nachruecken wieder aufgefuellt
        for teil in ("wiedervorlage", "nochmal", "neu"):
            l[teil] = [e for e in l.get(teil, []) if e["id"] not in weg]
        l["neu"] = l["neu"][:anzahl]
        l["uebersprungen"] = len(weg)
        vor = vorrang_eintraege()
        if vor:
            ids = {e["id"] for e in vor}
            for teil in ("wiedervorlage", "nochmal", "neu"):
                l[teil] = [e for e in l.get(teil, []) if e["id"] not in ids]
            l["wiedervorlage"] = vor + l["wiedervorlage"]
        l["nachfassen"] = self.nachfassen()
        cache = infos.laden()
        for e in infos.fuer_liste(l):
            e["info_text"] = (cache.get(e["id"]) or {}).get("beschreibung", "")
        if (self.texte.get("website_infos", True) and any(e["id"] not in cache for e in infos.fuer_liste(l))
                and not getattr(self, "_infos_laeuft", False)):
            self._infos_laeuft = True
            threading.Thread(target=self._infos_holen, args=(infos.fuer_liste(l),), daemon=True).start()
        with self.lock:
            self.liste = l
            self.v += 1
        self._melden()

    def _infos_holen(self, leads: list[dict]) -> None:
        try:
            n = infos.holen(leads)
            protokoll(f"infos: {n} Websites nachgeholt")
        except Exception as ex:
            protokoll(f"infos: {ex!r}")
        finally:
            self._infos_laeuft = False
        self.liste_neu()

    def nachfassen(self) -> list[dict]:
        aus = []
        for lead_id, anrufe in eintragen.anrufe_je_lead().items():
            for a in anrufe:
                w = a.get("whatsapp") or {}
                if w.get("ok") and not a.get("whatsapp_gesendet"):
                    g = a.get("glaettung") or {}
                    aus.append({
                        "anruf_id": a["id"], "lead_id": lead_id, "name": a.get("name", ""),
                        "nummer": w.get("nummer", ""), "von": w.get("von", ""),
                        "zeit": a.get("zeit_start", "")[:16].replace("T", " "),
                        "entwurf": g.get("whatsapp_entwurf", ""),
                        "laeuft": a["id"] in self.d.get("glaettung_laeuft", []),
                    })
        aus.sort(key=lambda x: x["zeit"], reverse=True)
        return aus

    def lead_finden(self, id_: str) -> dict | None:
        with self.lock:
            for teil in ("wiedervorlage", "nochmal", "neu", "erledigt"):
                for e in self.liste.get(teil, []):
                    if e["id"] == id_:
                        return e
        # nicht in der Tagesliste: direkt aus leads.json
        for x in eintragen.leads_laden():
            if x.get("id") == id_:
                return tagesliste.eintrag(x, "Direkt", eintragen.anrufe_je_lead().get(id_, []))
        return None

    def ueberspringen(self, id_: str) -> None:
        """Lead fuer heute aus der Liste nehmen. Kein Anruf, kein Log-Eintrag; morgen ist er wieder da."""
        if not id_:
            return
        with self.lock:
            if self.d.get("aktiv") and self.d["aktiv"].get("id") == id_ and self.d.get("phase") != "liste":
                raise ValueError("Lead ist gerade im Anruf")
        d = uebersprungen_laden()
        heute = date.today().isoformat()
        liste = d.get(heute, [])
        if id_ not in liste:
            liste.append(id_)
        UEBERSPRUNGEN.write_text(json.dumps({heute: liste}, ensure_ascii=False, indent=1), encoding="utf-8")
        protokoll(f"uebersprungen: {id_}")
        self.liste_neu()

    def ueberspringen_zurueck(self) -> None:
        """Alle heute uebersprungenen Leads wieder in die Liste holen."""
        UEBERSPRUNGEN.write_text("{}", encoding="utf-8")
        self.liste_neu()

    # --- Ablauf
    def start(self, id_: str, modus: str) -> bool:
        lead = self.lead_finden(id_)
        if not lead:
            return False
        modus = "ansage" if modus == "ansage" else "diktat"
        self.hoerer.stop()
        anruf = {
            "id": eintragen.neue_id(), "zeit_start": eintragen.jetzt_iso(),
            "lead_id": lead["id"], "name": lead["name"], "telefon": lead["tel"],
            "branche": lead["branche"], "ort": lead["ort"],
            "modus": modus, "einwaende": [], "einwilligung_aufnahme": None,
        }
        self.setze(phase="ansage" if modus == "ansage" else "anruf", aktiv=lead, anruf=anruf,
                   modus=modus, transkript="", gespraech="", meldung="")
        protokoll(f"start {lead['name']} ({modus})")
        return True

    def einwand(self, karte: str) -> None:
        with self.lock:
            a = self.d.get("anruf")
            if not a:
                return
            e = a.setdefault("einwaende", [])
            if karte in e:
                e.remove(karte)
            else:
                e.append(karte)
        self.setze(anruf=a)

    def ja_erhalten(self) -> None:
        with self.lock:
            a = self.d.get("anruf")
            if not a:
                return
            a["einwilligung_aufnahme"] = {"zeit": eintragen.jetzt_iso(), "ansage": self.texte.get("ansage", "")}
        self.setze(anruf=a, phase="aufnahme")
        self.hoerer.start("gespraech", 0, float(self.texte.get("gespraech_max_sekunden", 900)))

    def ohne_aufnahme(self) -> None:
        with self.lock:
            a = self.d.get("anruf")
            if a:
                a["modus"] = "diktat"
                a["ansage_versucht"] = True
        self.setze(anruf=a, phase="anruf")

    def ergebnis(self, erg: str) -> None:
        if erg not in ("interesse", "nein", "nicht_erreicht", "spaeter"):
            return
        with self.lock:
            a = self.d.get("anruf")
            if not a:
                return
            a["ergebnis"] = erg
            a["zeit_ende_gespraech"] = eintragen.jetzt_iso()
            phase = self.d["phase"]
        if phase == "aufnahme":
            fin = self.hoerer.stop()
            self.setze(gespraech=(fin or {}).get("text", self.lese("transkript")), transkript="")
        if erg == "nicht_erreicht":
            self.setze(anruf=a, phase="pruefen", transkript="")
        else:
            self.setze(anruf=a, phase="diktat", transkript="")
            self.hoerer.start("diktat", float(self.texte.get("stille_sekunden", 4)),
                              float(self.texte.get("diktat_max_sekunden", 120)))

    def hoerer_fertig(self, zweck: str, fin: dict) -> None:
        if zweck == "diktat" and self.lese("phase") == "diktat":
            self.setze(phase="pruefen", transkript=fin.get("text", ""), aufnahme_grund=fin.get("grund", ""))

    def diktat_stopp(self) -> None:
        fin = self.hoerer.stop()
        if self.lese("phase") == "diktat":
            self.setze(phase="pruefen", transkript=(fin or {}).get("text", self.lese("transkript")))

    def diktat_nochmal(self) -> None:
        self.hoerer.stop()
        self.setze(phase="diktat", transkript="")
        self.hoerer.start("diktat", float(self.texte.get("stille_sekunden", 4)),
                          float(self.texte.get("diktat_max_sekunden", 120)))

    def diktat_ueberspringen(self) -> None:
        self.hoerer.stop()
        self.setze(phase="pruefen", transkript="")

    def abbrechen(self) -> None:
        self.hoerer.stop()
        a = self.lese("anruf")
        if a:
            eintragen.log_anhaengen({"typ": "abbruch", "anruf_id": a.get("id"), "lead_id": a.get("lead_id"),
                                     "name": a.get("name"), "zeit": eintragen.jetzt_iso(),
                                     "transkript": self.lese("transkript") or ""})
        self.setze(phase="liste", aktiv=None, anruf=None, transkript="", gespraech="", meldung="Abgebrochen, nichts eingetragen.")

    def speichern(self, f: dict) -> dict:
        self.hoerer.stop()
        with self.lock:
            a = dict(self.d.get("anruf") or {})
        if not a:
            return {"ok": False, "fehler": "kein Anruf aktiv"}
        a["ergebnis"] = f.get("ergebnis") or a.get("ergebnis") or "nein"
        a["diktat"] = str(f.get("diktat") or self.lese("transkript") or "").strip()
        if self.lese("gespraech"):
            a["gespraech"] = self.lese("gespraech")
        a["ansprechpartner"] = str(f.get("ansprechpartner") or "").strip()[:120]
        gueltig = {k["id"] for k in self.karten}
        a["einwaende"] = [e for e in (f.get("einwaende") or a.get("einwaende") or []) if e in gueltig]
        a["nicht_erreicht_grund"] = str(f.get("nicht_erreicht_grund") or "")[:60] if a["ergebnis"] == "nicht_erreicht" else ""
        wv = str(f.get("wiedervorlage") or "")
        a["wiedervorlage"] = wv if re.fullmatch(r"\d{4}-\d{2}-\d{2}", wv) else None
        w = f.get("whatsapp") or {}
        if w.get("opt_out"):
            a["whatsapp"] = {"ok": False, "opt_out": True, "am": eintragen.jetzt_iso()}
        elif w.get("ok"):
            a["whatsapp"] = {
                "ok": True, "am": eintragen.jetzt_iso(),
                "von": str(w.get("von") or "")[:120],
                "nummer": tagesliste.tel_e164(str(w.get("nummer") or "")),
                "frage": self.texte.get("whatsapp_frage", ""),
                "umfang": self.texte.get("whatsapp_umfang", ""),
                "beleg": "Transkript" if a.get("gespraech") else "Diktat",
            }
        else:
            a["whatsapp"] = None
        a["zeit_ende"] = eintragen.jetzt_iso()
        erg = eintragen.anruf_eintragen(a)
        protokoll(f"gespeichert {a['name']}: {a['ergebnis']} -> {erg}")
        meldung = f"{a['name']}: {eintragen.ERGEBNIS_TEXT.get(a['ergebnis'], a['ergebnis'])} gespeichert"
        if not erg.get("leads_ok"):
            meldung += " (leads.json nicht aktualisiert, steht im Log)"
        if eintragen.einstellungen().get("ki_befehl") and (a["diktat"] or a.get("gespraech") or (a["whatsapp"] and a["whatsapp"].get("ok"))):
            with self.lock:
                self.d["glaettung_laeuft"] = list(self.d.get("glaettung_laeuft", [])) + [a["id"]]
            threading.Thread(target=self._glaetten, args=(a,), daemon=True).start()
        self.setze(phase="liste", aktiv=None, anruf=None, transkript="", gespraech="", meldung=meldung)
        self.liste_neu()
        return {"ok": True, **erg}

    def _glaetten(self, a: dict) -> None:
        try:
            g = glaetten.glaetten(a, self.karten, self.texte)
        except Exception as ex:
            protokoll(f"glaetten: {ex}")
            g = None
        if g:
            eintragen.glaettung_eintragen(a["id"], g)
            protokoll(f"geglaettet {a['name']}")
        else:
            protokoll(f"glaettung fehlgeschlagen {a['name']}")
        with self.lock:
            self.d["glaettung_laeuft"] = [x for x in self.d.get("glaettung_laeuft", []) if x != a["id"]]
        self.liste_neu()

    def whatsapp_gesendet(self, anruf_id: str) -> None:
        for n in self.nachfassen():
            if n["anruf_id"] == anruf_id:
                eintragen.whatsapp_gesendet(anruf_id, n["lead_id"])
                protokoll(f"whatsapp gesendet {n['name']}")
        self.liste_neu()

    def fuer_client(self) -> dict:
        with self.lock:
            heute = self.liste.get("datum", "")
            erledigt = self.liste.get("erledigt", [])
            return {
                "v": self.v, **self.d, "liste": self.liste, "karten": self.karten, "texte": self.texte,
                "heute_anrufe": len(erledigt), "hoerer_laeuft": self.hoerer.laeuft(),
                "heute": heute, "zeit": datetime.now().strftime("%H:%M"),
                "url_handy": handy_url(PORT_AKTIV),
            }


# ------------------------------------------------------------------ HTML (web/)
WEB = HIER / "web"
STATISCH = {".css": "text/css; charset=utf-8", ".js": "application/javascript; charset=utf-8",
            ".html": "text/html; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png"}


def seite(mode: str) -> str:
    return (WEB / ("handy.html" if mode == "handy" else "mac.html")).read_text(encoding="utf-8")


def handy_url(port: int) -> str:
    host = ""
    try:
        host = subprocess.run(["scutil", "--get", "LocalHostName"], capture_output=True, text=True, timeout=3).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    if not host:
        host = socket.gethostname().split(".")[0]
    return f"http://{host}.local:{port}/"


def qr_svg(port: int) -> bytes | None:
    """QR-Code zur Handy-Adresse als SVG, ueber segno (uv, falls installiert), einmal erzeugt und in daten/ abgelegt."""
    ziel = eintragen.DATEN / "handy-qr.svg"
    url = handy_url(port)
    if ziel.exists() and url in ziel.read_text(encoding="utf-8", errors="ignore"):
        return ziel.read_bytes()
    for uv in (pathlib.Path.home() / ".local/bin/uv", pathlib.Path("/opt/homebrew/bin/uv")):
        if not uv.exists():
            continue
        try:
            r = subprocess.run([str(uv), "run", "--with", "segno", "python3", "-c",
                                "import segno,sys; print(segno.make(sys.argv[1]).svg_inline(scale=4, dark='#111', light='#fff'))", url],
                               capture_output=True, text=True, timeout=20)
        except (subprocess.TimeoutExpired, OSError):
            continue
        if r.returncode == 0 and "<svg" in r.stdout:
            svg = r.stdout.strip().replace("<svg ", "<svg data-url=\"" + url + "\" ", 1) + "<!-- " + url + " -->"
            try:
                ziel.write_text(svg, encoding="utf-8")
            except OSError:
                pass
            return svg.encode("utf-8")
    return None


# ------------------------------------------------------------------ Server
Z: Zustand


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # ruhig, nur Fehler ins Protokoll
        if args and str(args[1:2]) not in ("('200',)", "('204',)"):
            protokoll("http " + (fmt % args))

    def _send(self, code: int, body: bytes, ct: str = "application/json; charset=utf-8") -> None:
        self.send_response(code)
        self.send_header("Content-Type", ct)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code: int = 200) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def do_GET(self):
        p = urllib.parse.urlparse(self.path).path
        if p == "/":
            return self._send(200, seite("handy").encode("utf-8"), "text/html; charset=utf-8")
        if p == "/schreibtisch":
            return self._send(200, seite("mac").encode("utf-8"), "text/html; charset=utf-8")
        if p == "/auswertung":
            return self._send(200, auswertung.html().encode("utf-8"), "text/html; charset=utf-8")
        if p == "/api/zustand":
            return self._json(Z.fuer_client())
        if p == "/api/auswertung":
            return self._json(auswertung.zahlen())
        if p == "/api/ereignisse":
            return self._sse()
        if p == "/gesund":
            return self._send(200, b"ok", "text/plain")
        if p.startswith("/web/") and "/.." not in p:
            f = WEB / p[5:]
            if f.is_file() and f.suffix in STATISCH:
                return self._send(200, f.read_bytes(), STATISCH[f.suffix])
        if p == "/qr.svg":
            svg = qr_svg(self.server.server_address[1])
            return self._send(200, svg, "image/svg+xml") if svg else self._send(404, b"", "text/plain")
        return self._send(404, b"nicht da", "text/plain")

    def _sse(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        q = Z.abonnieren()
        try:
            self.wfile.write(b"data: hallo\n\n")
            self.wfile.flush()
            while True:
                try:
                    q.get(timeout=15)
                    while True:
                        try:
                            q.get_nowait()
                        except queue.Empty:
                            break
                    self.wfile.write(b"data: v\n\n")
                except queue.Empty:
                    self.wfile.write(b": leben\n\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            Z.abbestellen(q)

    def do_POST(self):
        p = urllib.parse.urlparse(self.path).path
        n = int(self.headers.get("Content-Length") or 0)
        roh = self.rfile.read(n) if n else b""
        try:
            b = json.loads(roh.decode("utf-8")) if roh.strip() else {}
        except json.JSONDecodeError:
            b = {}
        if not isinstance(b, dict):
            b = {}
        akt = p[len("/api/"):] if p.startswith("/api/") else ""
        try:
            if akt == "start":
                return self._json({"ok": Z.start(str(b.get("id", "")), str(b.get("modus", "diktat")))})
            if akt == "modus":
                Z.setze(modus="ansage" if b.get("modus") == "ansage" else "diktat")
            elif akt == "einwand":
                Z.einwand(str(b.get("karte", "")))
            elif akt == "ja_erhalten":
                Z.ja_erhalten()
            elif akt == "ohne_aufnahme":
                Z.ohne_aufnahme()
            elif akt == "ergebnis":
                Z.ergebnis(str(b.get("ergebnis", "")))
            elif akt == "diktat_stopp":
                Z.diktat_stopp()
            elif akt == "diktat_nochmal":
                Z.diktat_nochmal()
            elif akt == "diktat_ueberspringen":
                Z.diktat_ueberspringen()
            elif akt == "abbrechen":
                Z.abbrechen()
            elif akt == "speichern":
                return self._json(Z.speichern(b))
            elif akt == "whatsapp_gesendet":
                Z.whatsapp_gesendet(str(b.get("anruf_id", "")))
            elif akt == "liste_neu":
                Z.liste_neu()
            elif akt == "ueberspringen":
                Z.ueberspringen(str(b.get("id", "")))
            elif akt == "ueberspringen_zurueck":
                Z.ueberspringen_zurueck()
            else:
                return self._json({"ok": False, "fehler": "unbekannt"}, 404)
        except Exception as ex:
            protokoll(f"FEHLER {akt}: {ex!r}")
            return self._json({"ok": False, "fehler": str(ex)}, 500)
        return self._json({"ok": True})


UEBERSPRUNGEN = eintragen.DATEN / "anrufe-uebersprungen.json"


def uebersprungen_laden() -> dict:
    try:
        d = json.loads(UEBERSPRUNGEN.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def uebersprungen_heute() -> set:
    return set(uebersprungen_laden().get(date.today().isoformat(), []))


VORRANG = eintragen.DATEN / "anrufe-vorrang.json"


def vorrang_eintraege() -> list[dict]:
    """daten/anrufe-vorrang.json: [{id, telefon, hinweis, seit}], ganz oben in der Liste, mit eigener Nummer.
    Faellt raus, sobald nach "seit" ein Anruf auf den Lead gespeichert ist."""
    try:
        roh = json.loads(VORRANG.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(roh, list) or not roh:
        return []
    je = eintragen.anrufe_je_lead()
    leads = {x.get("id"): x for x in eintragen.leads_laden()}
    offen, aus = [], []
    for v in roh:
        d, seit = v.get("id", ""), v.get("seit", "")
        if any(a.get("zeit_start", "") > seit for a in je.get(d, [])) or d not in leads:
            continue
        offen.append(v)
        e = tagesliste.eintrag(leads[d], "Vorrang · " + (v.get("hinweis") or "neue Nummer"), je.get(d, []))
        if v.get("telefon"):
            e["tel"], e["tel_anzeige"] = tagesliste.tel_e164(v["telefon"]), tagesliste.tel_anzeige(v["telefon"])
        aus.append(e)
    if len(offen) != len(roh):
        VORRANG.write_text(json.dumps(offen, ensure_ascii=False, indent=1), encoding="utf-8")
    return aus


def eigene_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.254.254.254", 80))  # UDP: sendet nichts, fragt nur die Route ab
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"


def main() -> int:
    global Z, PORT_AKTIV
    eintragen.daten_anlegen()
    port = int(eintragen.einstellungen().get("port") or 8791)
    if "--port" in sys.argv:
        port = int(sys.argv[sys.argv.index("--port") + 1])
    PORT_AKTIV = port
    if not eintragen.LEADS.exists():
        import leads_import
        quelle = HIER / "leads.csv" if (HIER / "leads.csv").exists() else HIER / "beispiel" / "leads.csv"
        print(f"Noch keine Leads, importiere {quelle.relative_to(HIER)}: {leads_import.importieren(str(quelle))}")
    Z = Zustand()
    srv = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    srv.daemon_threads = True
    print(f"Anrufsystem laeuft.")
    print(f"  Handy:   {handy_url(port)}    oder  http://{eigene_ip()}:{port}/")
    print(f"  Mac:     http://localhost:{port}/schreibtisch")
    print(f"  Zahlen:  http://localhost:{port}/auswertung")
    print(f"  Log:     {PROTOKOLL}")
    protokoll(f"server start port {port}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        Z.hoerer.stop()
        protokoll("server ende")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
