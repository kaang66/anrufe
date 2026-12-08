#!/bin/zsh
# Baut Anrufe.app und legt sie nach /Applications (oder ~/Applications). Braucht nur die
# Xcode-Kommandozeilenwerkzeuge. Die App merkt sich den Pfad dieses Ordners: nach dem
# Verschieben des Ordners einfach neu bauen.
#   ./bauen.sh          bauen + installieren
#   ./bauen.sh start    bauen + installieren + oeffnen
set -e
cd "$(dirname "$0")"
ORDNER="$(cd .. && pwd)"
B="build/Anrufe.app/Contents"
rm -rf build
mkdir -p "$B/MacOS" "$B/Resources"

echo "1/4 hoeren (Mikro) pruefen"
if [[ ! -x ../hoeren || ../hoeren.swift -nt ../hoeren ]]; then (cd .. && swiftc -O hoeren.swift -o hoeren); fi

echo "2/4 App kompilieren"
swiftc -O -parse-as-library Anrufe.swift -o "$B/MacOS/Anrufe" \
  -framework SwiftUI -framework WebKit -framework AVFoundation -framework CoreImage 2>&1 | grep -v "^$" || true
[[ -x "$B/MacOS/Anrufe" ]] || { echo "Kompilieren fehlgeschlagen"; exit 1; }

echo "3/4 Symbol"
swiftc -O icon.swift -o build/icon 2>/dev/null && ./build/icon >/dev/null && iconutil -c icns build/Anrufe.iconset -o "$B/Resources/Anrufe.icns"

echo "4/4 Buendel + Signatur"
cp Info.plist "$B/Info.plist"
/usr/libexec/PlistBuddy -c "Add :AnrufeOrdner string $ORDNER" "$B/Info.plist"
printf 'APPL????' > "$B/PkgInfo"
xattr -cr build/Anrufe.app          # erweiterte Attribute (z. B. aus Cloud-Ordnern) stoeren die Signatur
codesign --force --deep --sign - build/Anrufe.app
codesign --verify --deep --strict build/Anrufe.app && echo "Signatur ok"
ZIEL="/Applications/Anrufe.app"
[[ -w /Applications ]] || ZIEL="$HOME/Applications/Anrufe.app"
rm -rf "$ZIEL"
cp -R build/Anrufe.app "$ZIEL"
xattr -cr "$ZIEL"                    # Kopie bringt Attribute mit, erst hier sauber signieren
codesign --force --deep --sign - "$ZIEL"
codesign --verify --deep --strict "$ZIEL" && echo "Signatur installiert ok"
echo "fertig: $ZIEL"
[[ "$1" == "start" ]] && open "$ZIEL" || true
