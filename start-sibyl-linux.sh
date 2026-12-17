#!/usr/bin/env bash
# Sibyl Suite launcher for Linux (target: Fedora KDE; also Ubuntu, Mint, Arch, openSUSE).
# First run: creates a private Python environment in ~/.local/share/SibylSuite/venv and installs what it needs.
#
# Double-clicking this file in Dolphin runs it without a terminal. So that the first-run setup (a few minutes)
# is never silent, the launcher reopens itself in Konsole (or another terminal) when setup is needed, shows
# desktop notifications otherwise, and shows any startup error in a dialog. Everything is logged to
# ~/.local/share/SibylSuite/launcher-log.txt.
set -uo pipefail
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
SELF="$HERE/start-sibyl-linux.sh"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}/SibylSuite"
VENV="$DATA/venv"
LOG="$DATA/launcher-log.txt"
REQ="$HERE/requirements.txt"
mkdir -p "$DATA"
echo "=== $(date '+%F %T') start from $HERE (tty: $([ -t 1 ] && echo yes || echo no), session: ${XDG_SESSION_TYPE:-?})" >>"$LOG"

in_terminal() { [ -t 1 ] || [ -n "${SIBYL_IN_TERMINAL:-}" ]; }

say() {      # an information or error message that the person will see, terminal or not
  echo "$*" >>"$LOG"
  if in_terminal; then echo "$*"
  elif command -v kdialog >/dev/null; then kdialog --title "Sibyl Suite" --error "$*" 2>/dev/null
  elif command -v zenity >/dev/null; then zenity --error --title "Sibyl Suite" --text "$*" 2>/dev/null
  elif command -v notify-send >/dev/null; then notify-send "Sibyl Suite" "$*"
  else echo "$*" >&2; fi
}

note() {     # a passing progress note
  echo "$*" >>"$LOG"
  if in_terminal; then echo "$*"
  elif command -v kdialog >/dev/null; then kdialog --title "Sibyl Suite" --passivepopup "$*" 8 2>/dev/null &
  elif command -v notify-send >/dev/null; then notify-send "Sibyl Suite" "$*"
  fi
}

fail() {     # an error: tell the person, keep a terminal window open long enough to read it
  say "$*"
  if [ -n "${SIBYL_IN_TERMINAL:-}" ]; then read -r -p "Press Enter to close this window. " _ || true; fi
  exit 1
}

needs_setup() { [ ! -x "$VENV/bin/python" ] || ! cmp -s "$REQ" "$VENV/installed-requirements.txt"; }

# Started from Dolphin or the menu with setup still to do: reopen in a terminal so the progress is visible.
if ! in_terminal && needs_setup; then
  for term in konsole gnome-terminal kgx xfce4-terminal xterm; do
    if command -v "$term" >/dev/null; then
      echo "reopening in $term for first-run setup" >>"$LOG"
      case "$term" in
        konsole)        exec konsole --title "Sibyl Suite setup" -e env SIBYL_IN_TERMINAL=1 "$SELF" "$@" ;;
        gnome-terminal) exec gnome-terminal --title "Sibyl Suite setup" -- env SIBYL_IN_TERMINAL=1 "$SELF" "$@" ;;
        kgx)            exec kgx -- env SIBYL_IN_TERMINAL=1 "$SELF" "$@" ;;
        *)              exec "$term" -e env SIBYL_IN_TERMINAL=1 "$SELF" "$@" ;;
      esac
    fi
  done
  note "Setting up Sibyl Suite for the first time. This takes a few minutes; the window opens when it is done."
fi

PY=""
for c in python3.13 python3.12 python3.11 python3.10 python3 python3.14; do
  if command -v "$c" >/dev/null && "$c" -c 'import sys; raise SystemExit(sys.version_info < (3,10))' 2>/dev/null; then PY="$c"; break; fi
done
[ -n "$PY" ] || fail "Sibyl Suite needs Python 3.10 or newer. On Fedora: sudo dnf install python3"
"$PY" -c 'import venv, ensurepip' 2>/dev/null \
  || fail "Python's venv module is missing. On Fedora: sudo dnf install python3. On Ubuntu or Mint: sudo apt install python3-venv"
echo "python: $(command -v "$PY") $("$PY" --version 2>&1)" >>"$LOG"

if [ ! -x "$VENV/bin/python" ]; then
  note "Setting up Sibyl Suite for the first time (about 250 MB download, a few minutes)…"
  "$PY" -m venv "$VENV" >>"$LOG" 2>&1 || { rm -rf "$VENV"; fail "Could not create the Python environment. Details are in $LOG"; }
fi
if ! cmp -s "$REQ" "$VENV/installed-requirements.txt"; then
  note "Installing components (Qt, audio tags, FFmpeg)…"
  "$VENV/bin/python" -m pip install --disable-pip-version-check --upgrade pip >>"$LOG" 2>&1 || true
  if in_terminal; then
    "$VENV/bin/python" -m pip install --disable-pip-version-check --progress-bar on -r "$REQ" 2>&1 | tee -a "$LOG"
    ok=${PIPESTATUS[0]}
  else
    "$VENV/bin/python" -m pip install --disable-pip-version-check -r "$REQ" >>"$LOG" 2>&1
    ok=$?
  fi
  [ "$ok" -eq 0 ] || fail "Setup did not finish (is the internet connection up?). Details are in $LOG"
  cp "$REQ" "$VENV/installed-requirements.txt"
  note "Setup finished. Starting Sibyl Suite…"
fi

# Qt on X11 needs xcb-cursor; Wayland sessions (Fedora KDE's default) do not.
if [ "${XDG_SESSION_TYPE:-}" != "wayland" ] && ! { ldconfig -p 2>/dev/null || /sbin/ldconfig -p 2>/dev/null; } | grep -q libxcb-cursor; then
  echo "Note: on X11, Qt needs xcb-util-cursor (Fedora: sudo dnf install xcb-util-cursor)." | tee -a "$LOG" >&2
fi

cd "$HERE"
if [ -n "${SIBYL_IN_TERMINAL:-}" ]; then
  # we were opened in a terminal only for setup: start the app detached so this window can close
  nohup "$VENV/bin/python" -m sibyl "$@" >>"$LOG" 2>&1 &
  pid=$!
  sleep 4
  if ! kill -0 "$pid" 2>/dev/null && ! wait "$pid"; then
    echo; tail -n 25 "$LOG"
    fail "Sibyl Suite stopped while starting. The lines above (also in $LOG) say why."
  fi
  exit 0
fi
if in_terminal; then
  exec "$VENV/bin/python" -m sibyl "$@"
fi
"$VENV/bin/python" -m sibyl "$@" >>"$LOG" 2>&1
code=$?
if [ "$code" -ne 0 ]; then
  say "Sibyl Suite stopped with an error (code $code).

$(tail -n 12 "$LOG")

The full log is $LOG"
fi
exit "$code"
