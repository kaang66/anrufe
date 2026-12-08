#!/usr/bin/env python3
"""Diktat glaetten und WhatsApp-Entwurf schreiben, ueber ein beliebiges KI-Kommandozeilenwerkzeug.

Der Befehl steht in einstellungen.json unter "ki_befehl", z. B. ["claude", "-p"] oder
["codex", "exec"]. Der Prompt geht auf stdin, die Antwort kommt als Text auf stdout.
Laeuft nach jedem gespeicherten Anruf im Hintergrund. Ist kein Befehl gesetzt oder faellt
er aus, steht das Roh-Diktat trotzdem schon im Log.

    python3 glaetten.py '<anruf-json>'     # Test von Hand
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys

import eintragen


def prompt_bauen(a: dict, karten: list[dict], texte: dict) -> str:
    einw = [k.get("titel", k.get("id")) for k in karten if k.get("id") in (a.get("einwaende") or [])]
    w = a.get("whatsapp") or {}
    teile = [
        f"Du bist der Assistent von {texte.get('name', '')} ({texte.get('firma', '')}). Angebot: {texte.get('produkt', '')}",
        "Gerade wurde ein Akquise-Anruf bei einem Betrieb gefuehrt und danach frei ins Mikro diktiert, was war.",
        "Deine Aufgabe: das Diktat in eine saubere Notiz bringen. Nichts erfinden, nichts weglassen, was geschaeftlich wichtig ist. Keine Einschaetzungen zur Person.",
        "",
        f"Betrieb: {a.get('name', '')} ({', '.join(x for x in (a.get('branche'), a.get('ort')) if x)})",
        f"Ergebnis (getippt): {a.get('ergebnis', '')}",
        f"Ansprechpartner (getippt): {a.get('ansprechpartner') or 'unbekannt'}",
        f"Einwaende (getippt): {', '.join(einw) or 'keine'}",
        f"WhatsApp-Einwilligung: {'JA, an ' + str(w.get('nummer') or '?') + ' (' + str(w.get('von') or '?') + ')' if w.get('ok') else 'nein'}",
        f"Wiedervorlage: {a.get('wiedervorlage') or 'keine'}",
        "",
        "Diktat (Transkript, kann Erkennungsfehler enthalten):",
        '"""' + (a.get("diktat") or "").strip() + '"""',
    ]
    if a.get("gespraech"):
        teile += ["", "Gespraechstranskript (mit Einwilligung aufgenommen):", '"""' + a["gespraech"].strip() + '"""']
    teile += [
        "",
        "Antworte NUR mit einem JSON-Objekt, ohne Markdown, mit genau diesen Schluesseln:",
        '{"zusammenfassung": "<1-2 Saetze, was rauskam>", "details": "<das Diktat als saubere Stichpunkte in einem String, Zeilen mit \\n getrennt, Erkennungsfehler still korrigiert>", "whatsapp_entwurf": "<Text oder leerer String>"}',
        "",
        "whatsapp_entwurf nur fuellen, wenn WhatsApp-Einwilligung JA ist. Sonst leerer String.",
        "Regeln fuer den WhatsApp-Text: " + texte.get("whatsapp_regeln", "kurz, hoeflich per Sie, keine Emojis."),
        "Beispiel fuer Ton und Inhalt: " + texte.get("whatsapp_vorlage", "").replace("{gruss}", "Guten Tag"),
    ]
    return "\n".join(teile)


def glaetten(a: dict, karten: list[dict], texte: dict, zeit_s: int = 120) -> dict | None:
    befehl = eintragen.einstellungen().get("ki_befehl") or []
    if not isinstance(befehl, list) or not befehl:
        return None
    env = dict(os.environ)
    env.pop("CLAUDECODE", None)  # sonst verweigert ein Agenten-CLI den Start aus einer laufenden Sitzung
    try:
        r = subprocess.run([str(x) for x in befehl], input=prompt_bauen(a, karten, texte), capture_output=True,
                           text=True, timeout=zeit_s, cwd=str(eintragen.HIER), env=env)
    except (subprocess.TimeoutExpired, OSError) as ex:
        print(f"glaetten: {ex}", file=sys.stderr)
        return None
    if r.returncode != 0:
        print(f"glaetten: Rueckgabe {r.returncode}: {r.stderr.strip()[:300]}", file=sys.stderr)
        return None
    m = re.search(r"\{[\s\S]*\}", r.stdout)
    try:
        g = json.loads(m.group(0)) if m else None
    except json.JSONDecodeError:
        g = None
    if not isinstance(g, dict):
        return None
    aus = {
        "zusammenfassung": str(g.get("zusammenfassung") or "").strip(),
        "details": str(g.get("details") or "").strip(),
        "whatsapp_entwurf": str(g.get("whatsapp_entwurf") or "").strip(),
        "ki": " ".join(str(x) for x in befehl),
    }
    if not (a.get("whatsapp") or {}).get("ok"):
        aus["whatsapp_entwurf"] = ""
    return aus


if __name__ == "__main__":
    import server
    a = json.loads(sys.argv[1]) if len(sys.argv) > 1 else {
        "name": "Bäckerei Muster", "branche": "Bäckerei", "ort": "Musterstadt",
        "ergebnis": "interesse", "ansprechpartner": "Frau Beispiel, Inhaberin", "einwaende": [],
        "whatsapp": {"ok": True, "nummer": "+493023125001", "von": "Frau Beispiel, Inhaberin"},
        "diktat": "Also die Chefin war selber dran, die machen Termine noch auf Papier, sie will sich das mal anschauen, ich soll ihr was schicken auf die Nummer",
    }
    print(json.dumps(glaetten(a, server.lade_json("karten.json", []), server.texte_laden()), ensure_ascii=False, indent=1))
