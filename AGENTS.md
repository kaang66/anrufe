# Anleitung für KI-Agenten (Claude Code, Codex und andere)

Dieses Repo ist **Anrufe**, ein lokales Werkzeug für Kaltakquise am Telefon. Ein Python-Server
(nur Standardbibliothek) läuft auf dem Mac, das Handy ruft über `tel:`-Links an, der Mac zeigt
Leitfaden und Einwand-Karten und schreibt das Diktat nach dem Gespräch mit (Mac-Mikrofon,
Spracherkennung auf dem Gerät). Ergebnisse landen in `daten/`.

Deine Aufgabe: das Werkzeug für die Person einrichten, die dich gerade benutzt. Geh die
Schritte der Reihe nach durch und frag nach, wo dir etwas fehlt.

## Schritt 1: Fragen

Frag die Person, bevor du etwas änderst:

1. Was verkaufst du? (Produkt oder Dienstleistung, in zwei Sätzen)
2. An wen? (Branche, Größe der Betriebe, Region)
3. Wie heißt du, und wie heißt deine Firma?
4. Was soll am Ende eines guten Anrufs stehen? (z. B. Vorführtermin, Rückruf, Angebot per WhatsApp)
5. Welche Einwände hörst du oft?
6. Welche Lead-Liste hast du, und in welchem Format?

## Schritt 2: Texte in ihrer Stimme

**`texte.json`**

- `produkt`: ein Satz, was verkauft wird. Geht in den Prompt der KI-Glättung.
- `ziel`: der konkrete nächste Schritt, z. B. „Ziel: ein Vorführtermin von 15 Minuten“.
- `leitfaden`: genau fünf Schritte `{schritt, satz, tipp}`. Begrüßung, ehrlich sagen, dass es
  ein Akquise-Anruf ist, was man macht (ein Satz), eine offene Frage, nächster Schritt.
  `satz` ist zum Vorlesen gedacht: kurz und gesprochen, keine Werbesprache.
  `{name}` und `{firma}` werden aus `einstellungen.json` eingesetzt.
- `ansage`: Text für den Modus „Mit Ansage aufnehmen“. Muss sagen, dass aufgezeichnet wird, und
  um Zustimmung bitten. Wird eine KI genutzt (`ki_befehl`), muss die Ansage das auch erwähnen.
- `whatsapp_regeln`: Stilregeln für den KI-Entwurf der WhatsApp-Nachricht.
- Die übrigen Felder (`diktat_tipp`, `stille_sekunden` …) kannst du so lassen.

**`karten.json`**: 8 bis 12 Einwände, je `{id, titel, antwort, hinweis}`.

- `id`: kurz, klein, ohne Leerzeichen; einmal genutzt nicht mehr ändern (steht im Log).
- `titel`: der Einwand, wie der Kunde ihn sagt („Keine Zeit gerade“).
- `antwort`: 1 bis 3 gesprochene Sätze, endet möglichst mit einer Frage.
- `hinweis` (optional): Notiz nur für den Anrufer, was er danach tippen soll.
- „Rufen Sie nicht mehr an“ bleibt immer drin.

## Schritt 3: Leads importieren

Wandle die Liste der Person (Excel, CRM-Export, Text, Visitenkarten …) in `leads.csv` im
Repo-Ordner um:

```
name,telefon,ort,branche,website,notiz
```

Nur `name` und `telefon` sind Pflicht. Trenner `,` oder `;`, UTF-8. Dann:

```bash
python3 leads_import.py leads.csv
```

- Mehrfach ausführen ist sicher; Leads werden über die Telefonnummer erkannt.
- Stehen in `daten/leads.json` noch die zehn Beispiel-Leads („Bäckerei Muster“ …) und es gibt
  noch keine `daten/anrufe.jsonl`, lösche vorher den Ordner `daten/`, sonst bleiben sie in der Liste.
- Server vorher stoppen (`./start.sh stop` oder App schließen).
- Nur Geschäftsnummern von Betrieben. Keine Privatpersonen (siehe Rechtliches).

## Schritt 4: Einstellungen

`einstellungen.json` (wird beim ersten Start aus `einstellungen.beispiel.json` angelegt, du kannst
sie auch selbst kopieren):

| Schlüssel | Bedeutung |
|---|---|
| `name`, `firma` | Für Leitfaden, Ansage und WhatsApp-Vorlage |
| `port` | Standard 8791 |
| `ki_befehl` | KI-Kommandozeile für die Glättung, Prompt auf stdin, Text auf stdout. Z. B. `["claude", "-p"]` oder `["codex", "exec"]`. Leer = keine Glättung, alles andere geht trotzdem |
| `website_infos` | `true`: holt die Kurzbeschreibung von der Website eines Leads. `false`: keine Anfragen ins Netz |
| `mikro_geraet` | Leer = Standardmikrofon. Namen zeigt `./hoeren --liste` |
| `zeiten_hinweis` | Satz über gute Anrufzeiten, steht über der Liste |
| `whatsapp_vorlage` | Nachricht, wenn es keinen KI-Entwurf gibt. `{gruss}`, `{name}`, `{firma}` werden ersetzt |

Vor dem Setzen von `ki_befehl` der Person sagen: Diktat und Notizen gehen dann an den Anbieter
dieser KI.

## Schritt 5: Starten

```bash
./start.sh          # Server im Terminal, zeigt Adresse und QR-Code
app/bauen.sh start  # oder: Mac-App bauen, installieren und öffnen
```

Die Person scannt den QR-Code mit dem Handy (gleiches WLAN), öffnet die Seite in Safari und
legt sie auf den Home-Bildschirm. Am Mac: `http://localhost:8791/schreibtisch`.
Mikrofon testen: `./start.sh mikro`.

## Regeln für dich

- Leads, Anruf-Log, Diktate und Notizen bleiben auf diesem Rechner. Lade sie nirgends hoch,
  schick sie an keinen Dienst, leg sie nicht in Git ab (`daten/` und `leads.csv` sind ignoriert).
- Nummern in `daten/sperre.json` (JSON-Liste, z. B. `["030 23125001"]`) werden nie angerufen.
  Will jemand keine Anrufe mehr, kommt die Nummer dort hinein. Nimm nie eine Nummer heraus,
  ohne dass die Person das ausdrücklich sagt.
- `daten/anrufe.jsonl` wird nur angehängt, nie bearbeitet. Es ist die Wahrheit;
  `daten/leads.json` ist der abgeleitete Stand. Prüfen: `python3 eintragen.py pruefen`,
  reparieren: `python3 eintragen.py nachtragen`.
- Erinnere die Person an den Abschnitt „Rechtliches“ in der README, bevor sie anfängt.

## Wo was liegt

| Datei | Aufgabe |
|---|---|
| `server.py` | HTTP + Server-Sent Events. `/` Handy, `/schreibtisch` Mac, `/auswertung` Zahlen |
| `web/` | Oberfläche (`app.js` teilt die Logik für Handy und Mac, `stil.css`) |
| `tagesliste.py` | Liste des Tages: fällige Wiedervorlagen, nicht erreichte (max. 3 Versuche, nicht zweimal am Tag), dann neue in Dateireihenfolge |
| `eintragen.py` | Rückweg Log → `leads.json`, `pruefen`, `nachtragen`, `zeige` |
| `leads_import.py` | CSV → `daten/leads.json` |
| `glaetten.py` | KI-Glättung über `ki_befehl` |
| `infos.py` | Kurzbeschreibung von der Website eines Leads |
| `auswertung.py` | Zahlen über alle Anrufe |
| `hoeren.swift` | Mac-Mikrofon → Text (macOS 26, auf dem Gerät, Deutsch) |
| `app/` | SwiftUI-Fenster um den Server, `bauen.sh` baut es |

Lead-Status in `leads.json`: `neu`, `nicht_erreicht`, `wiedervorlage`, `angerufen_interesse`,
`angerufen_nein`, `excluded_optout`. Von Hand gesetzte `kunde` oder `termin` werden nie
überschrieben und nicht mehr angerufen.

Testen ohne echte Daten: `ANRUFE_DATEN=/tmp/anrufe-test python3 server.py --port 8792`.
