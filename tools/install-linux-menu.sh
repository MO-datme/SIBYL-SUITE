#!/usr/bin/env bash
# Adds Sibyl Suite to your applications menu (KDE, GNOME and others). Use --remove to take it out.
set -euo pipefail
HERE="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
ICONS="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/256x256/apps"
if [ "${1:-}" = "--remove" ]; then
  rm -f "$APPS/sibyl-suite.desktop" "$ICONS/sibyl-suite.png"
  echo "Removed Sibyl Suite from the applications menu."
  exit 0
fi
mkdir -p "$APPS" "$ICONS"
VENV="${XDG_DATA_HOME:-$HOME/.local/share}/SibylSuite/venv"
if [ -x "$VENV/bin/python" ]; then
  (cd "$HERE" && QT_QPA_PLATFORM=offscreen "$VENV/bin/python" -m sibyl --export-icon "$ICONS/sibyl-suite.png") || true
fi
cat > "$APPS/sibyl-suite.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=Sibyl Suite
GenericName=Media, markets and forecasting suite
Comment=Music, video, markets, forecasts, passphrases and typing practice
Exec="$HERE/start-sibyl-linux.sh" %F
Icon=sibyl-suite
Terminal=false
Categories=AudioVideo;Office;Utility;
StartupWMClass=sibyl-suite
DESK
chmod +x "$APPS/sibyl-suite.desktop"
command -v update-desktop-database >/dev/null && update-desktop-database "$APPS" >/dev/null 2>&1 || true
echo "Sibyl Suite is now in your applications menu."
