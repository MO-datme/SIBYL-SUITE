#!/usr/bin/env bash
# Sibyl Suite launcher for Linux (tested target: Fedora KDE; also Ubuntu, Mint, Arch, openSUSE).
# First run: creates a private Python environment in ~/.local/share/SibylSuite/venv and installs what it needs.
set -euo pipefail
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}/SibylSuite"
VENV="$DATA/venv"
LOG="$DATA/launcher-log.txt"
mkdir -p "$DATA"

say() { if [ -t 1 ]; then echo "$*"; elif command -v kdialog >/dev/null; then kdialog --title "Sibyl Suite" --msgbox "$*"; elif command -v zenity >/dev/null; then zenity --info --title "Sibyl Suite" --text "$*"; else echo "$*"; fi; }

PY=""
for c in python3.13 python3.12 python3.11 python3.10 python3; do
  if command -v "$c" >/dev/null && "$c" -c 'import sys; raise SystemExit(sys.version_info < (3,10))' 2>/dev/null; then PY="$c"; break; fi
done
if [ -z "$PY" ]; then
  say "Sibyl Suite needs Python 3.10 or newer. On Fedora: sudo dnf install python3"
  exit 1
fi
if ! "$PY" -c 'import venv, ensurepip' 2>/dev/null; then
  say "Python's venv module is missing. On Ubuntu or Mint: sudo apt install python3-venv. On Fedora it is included with python3."
  exit 1
fi

REQ="$HERE/requirements.txt"
if [ ! -x "$VENV/bin/python" ]; then
  echo "Setting up Sibyl Suite for the first time (about 300 MB, a few minutes)…"
  "$PY" -m venv "$VENV" >>"$LOG" 2>&1
fi
if ! cmp -s "$REQ" "$VENV/installed-requirements.txt"; then
  echo "Installing components…"
  "$VENV/bin/python" -m pip install --disable-pip-version-check --upgrade pip >>"$LOG" 2>&1
  if ! "$VENV/bin/python" -m pip install --disable-pip-version-check -r "$REQ" >>"$LOG" 2>&1; then
    say "Setup did not finish. Details are in $LOG"
    exit 1
  fi
  cp "$REQ" "$VENV/installed-requirements.txt"
fi

# Qt on X11 needs xcb-cursor; Wayland sessions (Fedora KDE's default) do not.
if [ "${XDG_SESSION_TYPE:-}" != "wayland" ] && ! ldconfig -p 2>/dev/null | grep -q libxcb-cursor; then
  echo "Note: if the window does not open, install xcb-util-cursor (Fedora: sudo dnf install xcb-util-cursor)." >&2
fi

cd "$HERE"
exec "$VENV/bin/python" -m sibyl "$@"
