#!/usr/bin/env python3
"""Baut die Anrufliste des Tages aus daten/leads.json und dem Anruf-Log.

Reihenfolge:
  1. Wiedervorlagen, die heute oder frueher faellig sind
  2. Nicht erreichte Leads (heute noch nicht versucht, hoechstens 3 Versuche)
  3. Neue Leads in der Reihenfolge von leads.json
Nummern aus daten/sperre.json werden nie angezeigt.

    python3 tagesliste.py [--anzahl 40]     # zeigt die Liste
"""
from __future__ import annotations

import json
import re
import sys
from datetime import date

import eintragen

MAX_VERSUCHE = 3
NIE_ANRUFEN = {"excluded_optout", "kunde", "termin"}


def tel_e164(t: str) -> str:
    t = (t or "").split(";")[0].split(",")[0].split(" / ")[0].strip()  # mehrere Nummern: die erste
    t = re.sub(r"[^\d+]", "", t.replace("(0)", ""))
    if not t:
        return ""
    if t.startswith("00"):
        t = "+" + t[2:]
    elif t.startswith("0"):
        t = "+49" + t[1:]
    elif not t.startswith("+"):
        t = "+49" + t
    return t if len(t) >= 9 else ""


def tel_anzeige(t: str) -> str:
    roh = (t or "").split(";")[0].split(",")[0].split(" / ")[0].strip()
    if tel_e164(roh) and re.search(r"\d[ -]\d", roh):
        return roh  # in der Liste schon gegliedert, z. B. 030 23125001
    e = tel_e164(t)
    if e.startswith("+49"):
        m = re.match(r"(1[5-7]\d)(\d+)", e[3:])
        return "0" + m.group(1) + " " + m.group(2) if m else "0" + e[3:]
    return e


def sperre_laden() -> set:
    """daten/sperre.json: Liste von Telefonnummern, die nie angerufen werden."""
    try:
        roh = json.loads(eintragen.SPERRE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return set()
    return {tel_e164(str(n)) for n in roh if tel_e164(str(n))} if isinstance(roh, list) else set()


def eintrag(x: dict, grund: str, anrufe: list[dict]) -> dict:
    letzte = anrufe[-1] if anrufe else None
    return {
        "id": x.get("id", ""),
        "name": x.get("name", ""),
        "ort": x.get("ort", ""),
        "branche": x.get("branche", ""),
        "website": x.get("website", ""),
        "notiz": x.get("notiz", ""),
        "tel": tel_e164(x.get("telefon", "")),
        "tel_anzeige": tel_anzeige(x.get("telefon", "")),
        "hinweise": [],
        "status": x.get("status", ""),
        "grund": grund,
        "versuche": len(anrufe),
        "letzter": {
            "zeit": letzte.get("zeit_start", "")[:16].replace("T", " "),
            "ergebnis": letzte.get("ergebnis", ""),
            "diktat": (letzte.get("diktat") or "")[:200],
            "einwaende": letzte.get("einwaende") or [],
        } if letzte else None,
        "ansprechpartner": x.get("ansprechpartner") or (letzte or {}).get("ansprechpartner") or "",
    }


def tagesliste(anzahl: int = 40, heute_str: str | None = None) -> dict:
    heute_str = heute_str or date.today().isoformat()
    sperre = sperre_laden()
    leads = eintragen.leads_laden()
    je = eintragen.anrufe_je_lead()
    heute_erledigt = {d for d, l in je.items() if any(a.get("zeit_start", "").startswith(heute_str) for a in l)}

    wieder, nochmal, neu = [], [], []
    for x in leads:
        d, st, anr = x.get("id", ""), x.get("status") or "neu", je.get(x.get("id", ""), [])
        tel = tel_e164(x.get("telefon", ""))
        if not tel or tel in sperre or st in NIE_ANRUFEN or d in heute_erledigt:
            continue
        if x.get("wiedervorlage") and x["wiedervorlage"] <= heute_str:
            wieder.append(eintrag(x, "Wiedervorlage " + x["wiedervorlage"], anr))
        elif st == "nicht_erreicht" and len(anr) < MAX_VERSUCHE:
            nochmal.append(eintrag(x, f"{len(anr) + 1}. Versuch", anr))
        elif st == "neu" and len(neu) < anzahl:
            neu.append(eintrag(x, "Neu", anr))
    wieder.sort(key=lambda e: e["grund"])
    nochmal.sort(key=lambda e: e["versuche"])  # stabil: sonst Dateireihenfolge

    by_id = {x.get("id"): x for x in leads}
    erledigt = [eintrag(by_id[d], "Heute erledigt", je.get(d, [])) for d in heute_erledigt if d in by_id]
    erledigt.sort(key=lambda e: (e["letzter"] or {}).get("zeit", ""), reverse=True)

    return {"datum": heute_str, "wiedervorlage": wieder, "nochmal": nochmal, "neu": neu, "erledigt": erledigt}


if __name__ == "__main__":
    n = 40
    if "--anzahl" in sys.argv:
        n = int(sys.argv[sys.argv.index("--anzahl") + 1])
    t = tagesliste(n)
    for teil in ("wiedervorlage", "nochmal", "neu"):
        if t[teil]:
            print(f"== {teil} ({len(t[teil])})")
            for e in t[teil]:
                print(f"  {e['name'][:36]:<36} {e['branche'][:22]:<22} {e['ort'][:14]:<14} {e['tel_anzeige']:<18} {e['grund']}")
    print(f"== heute erledigt: {len(t['erledigt'])}")
