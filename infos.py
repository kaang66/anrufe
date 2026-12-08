#!/usr/bin/env python3
"""Kurzbeschreibung der Leads auf der Tagesliste, von ihrer eigenen Website (meta description).

Nur ein normaler GET auf die oeffentliche Startseite, ehrlicher User-Agent, keine Umgehung
von Sperren. Blockt eine Seite, bleibt der Eintrag leer. Ergebnis in daten/lead-infos.json.
Der Server ruft holen() im Hintergrund auf; abschalten mit "website_infos": false in
einstellungen.json.

  python3 infos.py          # alle Leads der heutigen Liste nachholen
"""
from __future__ import annotations

import html
import json
import re
import threading
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import eintragen

CACHE = eintragen.DATEN / "lead-infos.json"
UA = "Anrufe/1.0 (lokales Werkzeug, liest nur die Startseite)"
_sperre = threading.Lock()


def laden() -> dict:
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _meta(seite: str, *namen: str) -> str:
    for n in namen:
        for muster in (
            r'<meta[^>]+(?:name|property)=["\']%s["\'][^>]*content=["\']([^"\']*)["\']' % re.escape(n),
            r'<meta[^>]+content=["\']([^"\']*)["\'][^>]*(?:name|property)=["\']%s["\']' % re.escape(n),
        ):
            m = re.search(muster, seite, re.I)
            if m and m.group(1).strip():
                return html.unescape(m.group(1)).strip()
    return ""


def _sauber(s: str, n: int) -> str:
    s = re.sub(r"\s+", " ", s).strip()
    return s if len(s) <= n else s[: n - 1].rsplit(" ", 1)[0] + " …"


MUELL = re.compile(r"WordPress|domain (is|ist|may be)|zu verkaufen|for sale|coming soon|under construction|"
                   r"im Aufbau|Baustelle|parked|Hosting|outdated browser|upgrade your browser|veraltete[nr]? Browser", re.I)


def eins(lead: dict) -> dict:
    web = (lead.get("website") or "").strip()
    info = {"geholt_am": datetime.now().isoformat(timespec="seconds"), "beschreibung": ""}
    if not web:
        info["fehler"] = "keine Website"
        return info
    if not web.startswith("http"):
        web = "http://" + web
    try:
        req = urllib.request.Request(web, headers={"User-Agent": UA, "Accept-Language": "de,en;q=0.8"})
        with urllib.request.urlopen(req, timeout=8) as r:
            seite = r.read(600_000).decode("utf-8", "replace")
        info["beschreibung"] = _sauber(_meta(seite, "description", "og:description", "twitter:description"), 260)
        if not info["beschreibung"]:
            ohne = re.sub(r"<(script|style|nav|header|footer)[^>]*>.*?</\1>", " ", seite, flags=re.I | re.S)
            for m in re.finditer(r"<p[^>]*>(.*?)</p>", ohne, re.I | re.S):
                t = _sauber(html.unescape(re.sub(r"<[^>]+>", " ", m.group(1))), 260)
                if len(t) >= 60 and not re.search(r"cookie|datenschutz|javascript", t, re.I):
                    info["beschreibung"] = t
                    break
    except Exception as ex:  # Seite tot, blockt oder zu langsam: dann eben ohne
        info["fehler"] = str(ex)[:120]
    if MUELL.search(info["beschreibung"]):
        info.update(beschreibung="", fehler="Platzhalter-Seite")
    return info


def holen(leads: list[dict]) -> int:
    """Holt fehlende Infos parallel nach. Gibt die Zahl neuer Eintraege zurueck."""
    offen = [l for l in leads if l.get("id") and l["id"] not in laden()]
    if not offen:
        return 0
    with ThreadPoolExecutor(max_workers=6) as ex:
        ergebnisse = list(ex.map(eins, offen))
    with _sperre:
        cache = laden()
        for l, i in zip(offen, ergebnisse):
            cache[l["id"]] = i
        eintragen.atomar_schreiben(CACHE, json.dumps(cache, ensure_ascii=False, indent=1))
    return len(offen)


def fuer_liste(liste: dict) -> list[dict]:
    return [e for t in ("wiedervorlage", "nochmal", "neu") for e in liste.get(t, [])]


if __name__ == "__main__":
    import tagesliste
    l = tagesliste.tagesliste(40)
    n = holen(fuer_liste(l))
    c = laden()
    mit = sum(1 for e in fuer_liste(l) if c.get(e["id"], {}).get("beschreibung"))
    print(f"{n} neu geholt, {mit} von {len(fuer_liste(l))} mit Beschreibung")
