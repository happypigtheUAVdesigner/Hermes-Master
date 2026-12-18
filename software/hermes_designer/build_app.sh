#!/bin/bash
# Builds "Hermes Designer.app" and installs it into /Applications (falls back to ~/Applications).
set -euo pipefail
cd "$(dirname "$0")"
# Build outside the (iCloud/xattr-tagged) source folder so codesign accepts the bundle.
BUILD="${TMPDIR:-/tmp}/hermes-designer-build"
mkdir -p "$BUILD"
APP="$BUILD/Hermes Designer.app"
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"

swiftc -O -o "$APP/Contents/MacOS/HermesDesigner" macos/main.swift -framework Cocoa -framework WebKit
cp macos/Info.plist "$APP/Contents/Info.plist"
cp -R web "$APP/Contents/Resources/web"
# Stamp the script/style URLs so a rebuilt app never runs cached files.
STAMP=$(date +%s)
sed -i '' -E "s#\?v=[0-9]+\"#?v=$STAMP\"#g" "$APP/Contents/Resources/web/index.html"

# Icon
ICONSET="$BUILD/AppIcon.iconset"
rm -rf "$ICONSET"; mkdir -p "$ICONSET"
swift macos/make_icon.swift "$BUILD/icon1024.png"
for s in 16 32 128 256 512; do
  sips -z $s $s "$BUILD/icon1024.png" --out "$ICONSET/icon_${s}x${s}.png" >/dev/null
  d=$((s * 2)); sips -z $d $d "$BUILD/icon1024.png" --out "$ICONSET/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o "$APP/Contents/Resources/AppIcon.icns"

xattr -cr "$APP"
codesign --force --deep --sign - "$APP"

DEST=/Applications
if [ ! -w "$DEST" ]; then DEST="$HOME/Applications"; mkdir -p "$DEST"; fi
rm -rf "$DEST/Hermes Designer.app"
ditto --norsrc "$APP" "$DEST/Hermes Designer.app"
echo "Installed: $DEST/Hermes Designer.app"
