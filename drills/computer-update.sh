#!/bin/bash
# Drill (story D13): a person's ADE Computer survives an update. With the launcher of the release before the newest
# (bin/ade-computer at that tag) it ups a computer from ghcr.io/better-ade/computer:<previous>; inside it, as ade, a
# marker file in the home, a git setting and a local hub (ade hub new drill --no-github); then rm --keep-home, and the
# newest release's launcher ups the same name from :<newest>. Checks: the home and the hub are kept, ade doctor passes,
# and the new container runs the newest image, healthy, every process as uid 1000. Pass or fail, it removes the
# computer, its home volume and its network (only when it made them: a name already there is never touched).
# Prints `ok <feature>` or `FAIL <feature>: <why>` per feature, then `ok` only when all pass. The log and both
# computers' `ade doctor` go to COMPUTER_UPDATE_OUT (default drills/computer-update/out). Needs Docker and the network.
# COMPUTER_UPDATE_NAME names the computer (default update-drill-<pid>).
set -u; here="$(cd "$(dirname "$0")" && pwd)"
. "$here/lib.sh"
out="${COMPUTER_UPDATE_OUT:-$here/computer-update/out}"; mkdir -p "$out"
python3 "$here/computer-update/drive.py" --org "$ORG" --work "$WORK" --out "$out"
