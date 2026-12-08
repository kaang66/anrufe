**English** · [Deutsch](README.de.md)

# Anrufe

A small tool for cold calling. Your phone shows today's list and dials with one tap, while
the Mac shows your call script and answers to objections. After you hang up, you say into the
Mac's microphone what happened; the dictation is transcribed on the Mac and saved to the lead.

https://github.com/user-attachments/assets/0f91ad23-8b93-427d-84d0-9512f7055d9a

*Explainer video, 38 seconds. The narrator voice is AI-generated.*

<img src="docs/schreibtisch.png" alt="Desk view on the Mac: next call, objection cards, list" width="68%"> <img src="docs/handy.png" alt="Call list on the phone" width="24%">

*With the made-up example leads from `beispiel/leads.csv`.*

## Works in any language

Everything ships in English. If you call in another language, tell your AI agent during setup:
it translates the call script, the objection cards and the interface, and sets your language and
country calling code (see [`AGENTS.md`](AGENTS.md)).

## What you need

- A Mac with **macOS 26** (for on-device speech recognition; without it, everything except dictation works)
- A phone on the same Wi-Fi, any kind
- Python 3 from the system or Homebrew
- The Xcode command line tools (`xcode-select --install`) to build the mic helper and the app
- Optional: an AI command-line tool such as `claude` or `codex`, which cleans up dictations and drafts WhatsApp messages
- Optional: [`uv`](https://docs.astral.sh/uv/), so the terminal and the page can show a QR code (the app does this without it)

Windows and Linux are not supported.

## Quick start

1. Clone the repo or download it as a ZIP and unpack it.
2. Start it from the folder:
   ```bash
   ./start.sh            # server in the terminal
   ```
   or build and open the Mac app:
   ```bash
   app/bauen.sh start
   ```
3. Scan the QR code with your phone (in the app: "Phone" at the top right), open the page in
   Safari and choose "Add to Home Screen".

On first start, eight made-up example leads from `beispiel/leads.csv` are loaded so you can try
everything. Their numbers are in the 555-0100 to 555-0199 range, which is never assigned.

Test the mic: `./start.sh mikro`. Stop the server: `./start.sh stop`.

## Set it up with your AI

Open the folder in Claude Code, Codex or another agent and say: "Set up this tool for me."
The agent reads [`AGENTS.md`](AGENTS.md), asks what you sell, to whom and in which language you
call, writes the call script and objection cards in your voice, turns your lead list into
`leads.csv` and imports it.

You can also do it by hand:

- `texte.json`: call script (five lines), goal of the call, recording notice
- `karten.json`: objections with short answers
- `einstellungen.json`: your name, your company, port, language (`sprache`, e.g. `en-US`),
  country calling code for numbers without `+` (`laendervorwahl`, e.g. `1`), AI command, WhatsApp template
- Leads: `leads.csv` with the columns `name,telefon,ort,branche,website,notiz`
  (name, phone, city, industry, website, note; only `name` and `telefon` are required),
  then `python3 leads_import.py leads.csv`

File names and settings keys are German; all content is English.

## Each call

1. Phone: tap **Call**. The Mac jumps to the lead.
2. Pick a mode: **Dictate after** (default, only your voice after the call is recorded) or
   **Record with notice** (read the notice, recording starts only after a clear yes).
3. During the call, tap the objections you hear; the card shows the answer.
4. After hanging up: **Interested / No / Not reached / Later**.
5. Say into the Mac's mic what happened. It stops after four seconds of silence.
6. Check it on the phone and tap **Save**.

Someone you don't want to call today: **Skip today**. Numbers across all calls: `/auswertung`.

## Data and privacy

Everything is stored in `daten/` inside the repo folder and is ignored by Git:

| File | Contents |
|---|---|
| `anrufe.jsonl` | one line per call, append only |
| `leads.json` | your leads with status and last call |
| `sperre.json` | numbers that are never called (JSON list) |
| `anrufe-zustand.json`, `anrufe-uebersprungen.json`, `anrufe-vorrang.json` | interface state |
| `lead-infos.json` | short descriptions from the leads' websites |
| `*.log` | server and app logs |

The server only talks to devices on your Wi-Fi. Only two things go to the internet, and you can
turn off both:

- `website_infos`: a plain request for a lead's home page, to show its description.
- `ki_befehl`: dictations and notes go to the provider of the AI you set. Leave it empty if you
  don't want that.

Check that log and leads match: `python3 eintragen.py pruefen`.
Use another data folder: `ANRUFE_DATEN=/path ./start.sh`.

## Legal

Not legal advice. Rules for cold calls differ by country, and you are responsible. Check the
rules where you and the people you call are. Some points that come up almost everywhere:

- **Businesses, not consumers.** Many countries have do-not-call lists and strict consent rules
  for calls to private people. This tool is meant for calls to businesses at their business numbers.
- **Recording** needs consent. In some countries and states (for example Germany and several US states)
  everyone on the call has to agree. The "Record with notice" mode only starts recording after
  you tap "Got a yes", and it saves the time and the notice text.
- **WhatsApp** only with clear permission given on the call; the interface saves who gave it and when.
- **Opt-outs:** if someone doesn't want to be called again, choose "Wants no messages" or add
  the number to `daten/sperre.json`.

For Germany, see the legal section of the [German README](README.de.md#rechtliches).

## Limits

- The mic only works on the Mac. Safari only allows the phone's mic over HTTPS, and the local
  server speaks http.
- `tel:` links can't pick a line; the phone calls from its default line.
- Speech recognition uses the language in `"sprache"` in `einstellungen.json` (default `en-US`).
  macOS needs the speech pack for that language.
- If you move the folder, run `app/bauen.sh` again.

## License

MIT, see [LICENSE](LICENSE).
