#!/bin/bash
# Drill (story D10): the released ade-terminal Linux app, used the way a person uses it. It downloads the AppImage of
# the release pinned in drills/pins.sh (ADE_TERMINAL_REF) for this machine, checks it against the release's SHA256SUMS,
# and drives it under Xvfb with tauri-driver and WebKitWebDriver: clicks and keys in the real webview, no test build and
# no hook in the app. The hub, claude and the file manager are stand-ins (drills/terminal/), named in the log.
# Prints `ok <feature>` or `FAIL <feature>: <why>` per feature, then `ok` only when all pass. The log and a screenshot
# per step go to TERMINAL_OUT (default drills/terminal/out). Needs Linux and drills/terminal/ci-tools.sh's tools.
set -u; here="$(cd "$(dirname "$0")" && pwd)"
pin="$(sed -n 's/^ADE_TERMINAL_REF="\${ADE_TERMINAL_REF:-\([^}]*\)}".*/\1/p' "$here/pins.sh" | head -1)"
ref="${ADE_TERMINAL_REF:-$pin}"
[ "${1:-}" != --pin ] || { echo "$ref"; exit 0; }
. "$here/lib.sh"
out="${TERMINAL_OUT:-$here/terminal/out}"; mkdir -p "$out"
# the drill's own session bus, so the stand-in file manager is the one the app finds
bus=(); command -v dbus-run-session >/dev/null 2>&1 && bus=(dbus-run-session --)
${bus[@]+"${bus[@]}"} python3 "$here/terminal/drive.py" --ref "$ref" --org "$ORG" --work "$WORK" --out "$out"
