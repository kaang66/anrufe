#!/usr/bin/env python3
"""Leads aus einer CSV-Datei nach daten/leads.json uebernehmen.

Spalten (Kopfzeile): name,telefon,ort,branche,website,notiz
Pflicht sind nur name und telefon. Trenner ; oder , (wird erkannt), UTF-8 mit oder ohne BOM.

Mehrfach aufrufen ist sicher: Leads werden ueber die Telefonnummer erkannt, bekannte
bekommen nur Name/Ort/Branche/Website/Notiz aktualisiert, Anrufstatus bleibt.

    python3 leads_import.py [leads.csv]
"""
from __future__ import annotations

import csv
import hashlib
import io
import sys

import eintragen
from tagesliste import tel_e164

SPALTEN = ("name", "telefon", "ort", "branche", "website", "notiz")


def lead_id(tel: str) -> str:
    return "l-" + hashlib.sha1(tel.encode()).hexdigest()[:10]


def importieren(pfad: str) -> dict:
    with open(pfad, encoding="utf-8-sig", newline="") as f:
        text = f.read()
    kopf = text.split("\n", 1)[0]
    trenner = ";" if kopf.count(";") > kopf.count(",") else ","
    zeilen = list(csv.DictReader(io.StringIO(text), delimiter=trenner))
    leads = eintragen.leads_laden()
    je_tel = {tel_e164(x.get("telefon", "")): x for x in leads}
    neu = aktualisiert = 0
    fehler = []
    for nr, z in enumerate(zeilen, 2):
        z = {k.strip().lower(): (v or "").strip() for k, v in z.items() if isinstance(k, str)}
        tel = tel_e164(z.get("telefon", ""))
        if not z.get("name") or not tel:
            fehler.append(f"Zeile {nr}: name oder telefon fehlt/ungueltig")
            continue
        daten = {k: z[k] for k in SPALTEN if k in z}  # nur Spalten, die in der Datei stehen
        daten["telefon"] = z["telefon"]  # Schreibweise aus der Liste behalten (Anzeige), gewaehlt wird immer tel_e164
        if tel in je_tel:
            je_tel[tel].update(daten)
            aktualisiert += 1
        else:
            x = {"id": lead_id(tel), **{k: "" for k in SPALTEN}, **daten, "status": "neu"}
            leads.append(x)
            je_tel[tel] = x
            neu += 1
    eintragen.daten_anlegen()
    eintragen.leads_speichern(leads)
    return {"neu": neu, "aktualisiert": aktualisiert, "fehler": fehler, "gesamt": len(leads)}


if __name__ == "__main__":
    e = importieren(sys.argv[1] if len(sys.argv) > 1 else "leads.csv")
    for f in e["fehler"]:
        print(f)
    print(f"{e['neu']} neu, {e['aktualisiert']} aktualisiert, {len(e['fehler'])} uebersprungen. "
          f"{e['gesamt']} Leads in {eintragen.LEADS}")
