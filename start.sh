#!/bin/zsh
# Anrufsystem starten. Aus dem Terminal aufrufen (Mikrofon-Freigabe haengt am Terminal).
#   ./start.sh          startet den Server im Vordergrund, Strg+C beendet
#   ./start.sh stop     beendet einen laufenden Server
#   ./start.sh mikro    10-Sekunden-Mikrotest: sprechen, Transkript kommt zurueck
#   ./start.sh qr       zeigt den QR-Code zur Handy-Seite (braucht uv, sonst nur die Adresse)
set -e
HIER="$(cd "$(dirname "$0")" && pwd)"
cd "$HIER"
PORT=$(python3 -c 'import eintragen; print(eintragen.einstellungen().get("port") or 8791)')

if [[ "$1" == "stop" ]]; then
  pkill -f "$HIER/server.py" && echo "Server beendet." || echo "Kein Server lief."
  exit 0
fi

if [[ ! -x ./hoeren || hoeren.swift -nt hoeren ]]; then
  echo "Baue hoeren (Mikro -> Transkript) ..."
  swiftc -O hoeren.swift -o hoeren
fi

if [[ "$1" == "mikro" ]]; then
  echo "Sprich jetzt 10 Sekunden. Geraete:"; ./hoeren --liste
  ./hoeren --stille 0 --max 10 | grep -v '"pegel"'
  exit 0
fi

URL="http://$(scutil --get LocalHostName).local:$PORT/"
qr() {  # QR-Code im Terminal, hoechstens 15 s, sonst nur die Adresse
  perl -e 'alarm 15; exec @ARGV' uv run --with segno python3 -c "import segno,sys; segno.make(sys.argv[1]).terminal(compact=True)" "$URL" 2>/dev/null || echo "$URL"
}
if [[ "$1" == "qr" ]]; then qr; exit 0; fi

if pgrep -f "$HIER/server.py" >/dev/null; then
  echo "Server laeuft schon. ./start.sh stop zum Beenden."
  exit 0
fi

echo "Handy-Seite: $URL   (auch: http://$(ipconfig getifaddr en0):$PORT/)"
( sleep 2; qr ) &
exec python3 "$HIER/server.py" --port $PORT
