#!/usr/bin/env python3
"""Clean up the dictation and draft a WhatsApp message, using any AI command-line tool.

The command is set in einstellungen.json under "ki_befehl", e.g. ["claude", "-p"] or
["codex", "exec"]. The prompt goes to stdin, the answer comes back as text on stdout.
Runs in the background after every saved call. If no command is set or it fails,
the raw dictation is already in the log anyway.

    python3 glaetten.py '<call-json>'     # manual test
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
        f"You are the assistant of {texte.get('name', '')} ({texte.get('firma', '')}). Offer: {texte.get('produkt', '')}",
        "A cold call to a business just ended. Afterwards the caller dictated freely into the mic what happened.",
        "Your job: turn the dictation into a clean note. Make nothing up, leave out nothing that matters for the business. No judgments about the person.",
        "Write the summary, notes and WhatsApp draft in the same language as the dictation.",
        "",
        f"Business: {a.get('name', '')} ({', '.join(x for x in (a.get('branche'), a.get('ort')) if x)})",
        f"Result (tapped): {a.get('ergebnis', '')}",
        f"Contact (tapped): {a.get('ansprechpartner') or 'unknown'}",
        f"Objections (tapped): {', '.join(einw) or 'none'}",
        f"WhatsApp consent: {'YES, to ' + str(w.get('nummer') or '?') + ' (' + str(w.get('von') or '?') + ')' if w.get('ok') else 'no'}",
        f"Follow-up date: {a.get('wiedervorlage') or 'none'}",
        "",
        "Dictation (transcript, may contain recognition errors):",
        '"""' + (a.get("diktat") or "").strip() + '"""',
    ]
    if a.get("gespraech"):
        teile += ["", "Call transcript (recorded with consent):", '"""' + a["gespraech"].strip() + '"""']
    teile += [
        "",
        "Reply ONLY with a JSON object, no Markdown, with exactly these keys:",
        '{"zusammenfassung": "<1-2 sentences: what came out of the call>", "details": "<the dictation as clean bullet points in one string, lines separated by \\n, recognition errors quietly fixed>", "whatsapp_entwurf": "<text or empty string>"}',
        "",
        "Only fill whatsapp_entwurf if WhatsApp consent is YES. Otherwise an empty string.",
        "Rules for the WhatsApp text: " + texte.get("whatsapp_regeln", "short, polite, no emojis."),
        "Example for tone and content: " + texte.get("whatsapp_vorlage", "").replace("{gruss}", "Hi"),
    ]
    return "\n".join(teile)


def glaetten(a: dict, karten: list[dict], texte: dict, zeit_s: int = 120) -> dict | None:
    befehl = eintragen.einstellungen().get("ki_befehl") or []
    if not isinstance(befehl, list) or not befehl:
        return None
    env = dict(os.environ)
    env.pop("CLAUDECODE", None)  # otherwise an agent CLI refuses to start from inside a running session
    try:
        r = subprocess.run([str(x) for x in befehl], input=prompt_bauen(a, karten, texte), capture_output=True,
                           text=True, timeout=zeit_s, cwd=str(eintragen.HIER), env=env)
    except (subprocess.TimeoutExpired, OSError) as ex:
        print(f"glaetten: {ex}", file=sys.stderr)
        return None
    if r.returncode != 0:
        print(f"glaetten: exit code {r.returncode}: {r.stderr.strip()[:300]}", file=sys.stderr)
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
        "name": "Maple Street Bakery", "branche": "Bakery", "ort": "Springfield",
        "ergebnis": "interesse", "ansprechpartner": "Owner, Ms. Rivera", "einwaende": [],
        "whatsapp": {"ok": True, "nummer": "+12125550101", "von": "Owner, Ms. Rivera"},
        "diktat": "So the owner picked up herself, they still do bookings on paper, she wants to take a look, I should send her something to this number",
    }
    print(json.dumps(glaetten(a, server.lade_json("karten.json", []), server.texte_laden()), ensure_ascii=False, indent=1))
