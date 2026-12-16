#!/bin/bash
# Drill (story D12): an older install updates to the newest, the path most people take after the first day. It reads
# the release lists of ade-cli and ade-terminal once, installs the release before the newest of each with its own
# installer (no terminal, so no wizard), sets up a person's state (a local hub, a project, ade doctor passing), runs
# `ade update` at a terminal of its own (a pty, none of the agent variables), checks ade, Better Terminal, the hub and the
# project, then `ade update --rollback` and `ade update` once more. Everything stays in the drill's own folder (HOME,
# the ade prefix and, on macOS, the Applications folder ADE_PREFIX names); on Linux Better Terminal is a .deb (sudo).
# Prints `ok <feature>` or `FAIL <feature>: <why>` per feature, then `ok` only when all pass. Each command's screen and
# the log go to UPDATE_OUT (default drills/update/out). Needs the network; GITHUB_TOKEN signs the API calls in GitHub Actions only.
set -u; here="$(cd "$(dirname "$0")" && pwd)"
. "$here/lib.sh"
out="${UPDATE_OUT:-$here/update/out}"; mkdir -p "$out"
python3 "$here/update/drive.py" --org "$ORG" --work "$WORK" --out "$out"
