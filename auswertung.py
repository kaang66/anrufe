#!/usr/bin/env python3
"""Stats over all calls in daten/anrufe.jsonl.

    python3 auswertung.py          # numbers in the terminal
In the server: /auswertung as a page, /api/auswertung as JSON.
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import datetime

import eintragen

ERG = ("interesse", "spaeter", "nein", "nicht_erreicht")
ERG_TEXT = eintragen.ERGEBNIS_TEXT
GRUND_TEXT = {"keiner_ran": "No answer", "besetzt": "Busy", "mailbox": "Voicemail",
              "nummer_falsch": "Wrong number", "geschlossen": "Closed?"}
MODUS_TEXT = {"diktat": "dictate after", "ansage": "record with notice"}


def zahlen() -> dict:
    alle = [a for l in eintragen.anrufe_je_lead().values() for a in l]
    titel = eintragen.karten_titel()
    erg = Counter(a.get("ergebnis") for a in alle)
    n = len(alle)
    erreicht = sum(1 for a in alle if a.get("ergebnis") != "nicht_erreicht")
    interesse = erg.get("interesse", 0)

    def quote(x, y):
        return round(100.0 * x / y) if y else 0

    stunden = defaultdict(lambda: {"anrufe": 0, "erreicht": 0, "interesse": 0})
    tage = defaultdict(lambda: {"anrufe": 0, "erreicht": 0, "interesse": 0, "whatsapp": 0})
    branche = defaultdict(lambda: {"anrufe": 0, "erreicht": 0, "interesse": 0})
    ort = defaultdict(lambda: {"anrufe": 0, "erreicht": 0, "interesse": 0})
    einw = Counter()
    einw_nein = Counter()
    dauern = []
    wa = 0
    wa_gesendet = 0
    modus = Counter()
    for a in alle:
        z = a.get("zeit_start", "")
        try:
            dt = datetime.fromisoformat(z)
            h = f"{dt.hour:02d}"
            t = dt.strftime("%Y-%m-%d")
        except ValueError:
            h, t = "??", z[:10]
        e = a.get("ergebnis")
        for d in (stunden[h], tage[t], branche[a.get("branche") or "?"], ort[a.get("ort") or "?"]):
            d["anrufe"] += 1
            if e != "nicht_erreicht":
                d["erreicht"] += 1
            if e == "interesse":
                d["interesse"] += 1
        for k in a.get("einwaende") or []:
            einw[titel.get(k, k)] += 1
            if e == "nein":
                einw_nein[titel.get(k, k)] += 1
        w = a.get("whatsapp") or {}
        if w.get("ok"):
            wa += 1
            tage[t]["whatsapp"] += 1
            if a.get("whatsapp_gesendet"):
                wa_gesendet += 1
        modus[a.get("modus", "diktat")] += 1
        try:
            d0 = datetime.fromisoformat(a["zeit_start"])
            d1 = datetime.fromisoformat(a.get("zeit_ende_gespraech") or a["zeit_ende"])
            s = (d1 - d0).total_seconds()
            if 0 < s < 3600 and e != "nicht_erreicht":
                dauern.append(s)
        except (KeyError, ValueError):
            pass

    def tabelle(d):
        return [{"schluessel": k, **v, "erreicht_q": quote(v["erreicht"], v["anrufe"]),
                 "interesse_q": quote(v["interesse"], v["erreicht"])} for k, v in sorted(d.items())]

    return {
        "gesamt": n, "erreicht": erreicht, "erreicht_q": quote(erreicht, n),
        "interesse": interesse, "interesse_q": quote(interesse, erreicht),
        "ergebnisse": {k: erg.get(k, 0) for k in ERG},
        "whatsapp_ok": wa, "whatsapp_gesendet": wa_gesendet,
        "modus": dict(modus),
        "dauer_mittel_s": round(sum(dauern) / len(dauern)) if dauern else 0,
        "stunden": tabelle(stunden), "tage": tabelle(tage), "branchen": tabelle(branche), "orte": tabelle(ort),
        "einwaende": [{"einwand": k, "anzahl": v, "davon_nein": einw_nein.get(k, 0)} for k, v in einw.most_common()],
        "nicht_erreicht_gruende": dict(Counter(a.get("nicht_erreicht_grund") for a in alle if a.get("nicht_erreicht_grund"))),
    }


def html() -> str:
    z = zahlen()

    def tab(zeilen, spalten, kopf):
        if not zeilen:
            return ""
        s = f"<h2>{kopf}</h2><table><tr>" + "".join(f"<th>{c[1]}</th>" for c in spalten) + "</tr>"
        for r in zeilen:
            s += "<tr>" + "".join(f"<td>{r.get(c[0], '')}</td>" for c in spalten) + "</tr>"
        return s + "</table>"

    sp = [("schluessel", ""), ("anrufe", "Calls"), ("erreicht", "Reached"), ("erreicht_q", "%"), ("interesse", "Interested"), ("interesse_q", "% of reached")]
    body = f"""<p class="satz"><b>{z['gesamt']}</b> calls, <b>{z['erreicht_q']} %</b> reached, <b>{z['interesse']}</b> interested ({z['interesse_q']} % of those reached). WhatsApp allowed: {z['whatsapp_ok']}, {z['whatsapp_gesendet']} of them sent.</p>
<p class="mut">Results: {', '.join(f"{ERG_TEXT[k]} {v}" for k, v in z['ergebnisse'].items())}. Average call length {z['dauer_mittel_s']} s. Mode: {', '.join(f"{MODUS_TEXT.get(k, k)} {v}" for k, v in z['modus'].items()) or '-'}.</p>"""
    body += tab(z["einwaende"], [("einwand", "Objection"), ("anzahl", "heard"), ("davon_nein", "of which No")], "Objections")
    body += tab(z["stunden"], sp, "By hour (best time to reach people)")
    body += tab(z["tage"], sp + [("whatsapp", "WhatsApp")], "By day")
    body += tab(z["branchen"], sp, "By industry")
    body += tab(z["orte"], sp, "By city")
    if z["nicht_erreicht_gruende"]:
        body += "<h2>Not reached, reasons</h2><p>" + ", ".join(f"{GRUND_TEXT.get(k, k)}: {v}" for k, v in z["nicht_erreicht_gruende"].items()) + "</p>"
    css = """body{background:#f7f4ec;color:#1a2230;font:16px/1.45 "Helvetica Neue",Helvetica,Arial,sans-serif;padding:18px;max-width:900px;margin:0 auto}
h1,.satz b{font-family:"DIN Alternate","Bahnschrift","DIN Condensed","Arial Narrow",sans-serif}h1{font-size:24px;border-bottom:2px solid #1a2230;padding-bottom:8px}
h2{font-size:14px;font-weight:400;color:#1d4f91;margin:26px 0 6px}table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
td,th{border-bottom:1px solid rgba(26,34,48,.22);padding:6px 8px 6px 0;text-align:left}th{color:#5d6470;font-weight:400;font-size:14px}.mut{color:#5d6470}
.satz{font-size:18px}.satz b{font-size:22px}a{color:#1d4f91}"""
    return f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Stats</title><style>{css}</style></head><body><h1>Stats <a href="/" style="font:400 14px Helvetica,Arial,sans-serif">back to the list</a></h1>{body}</body></html>'


if __name__ == "__main__":
    print(json.dumps(zahlen(), ensure_ascii=False, indent=1))
