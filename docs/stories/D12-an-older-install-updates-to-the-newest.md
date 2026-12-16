# D12: an older install updates to the newest

Status: **Approved 2026-12-16** (owner: "stability and update drills please"). Risk: **low** (a new drill in CI; public
releases, a local hub with `--no-github`, no account, no secret, no sign-in).
Verification command: `bash tests/run.sh`.

## Why
Every drill installs the newest release on a clean machine. None checks the path most people take after the first
day: `ade update` from the release they already have. ade-cli 0.2.23 made `ade update` update Better Terminal (A46)
and 0.2.24 changed what installing does (A60). A break in that path reaches everyone who already has ADE, and the
nightly would stay green.

## The change
A new drill `update` (`drills/update.sh`, with its logic in `drills/update/`), on `ubuntu-latest` and `macos-latest`:
1. **The release before the newest.** ade: the ade-cli release before the newest (from the release list), installed
   with `ADE_CLI_REF=v<previous> bash install.sh <prefix>`, with no terminal (so no wizard). Better Terminal: its
   release before the newest, with its own `docs/install.sh --version v<previous>` from that tag (Ubuntu: `--deb`, so
   dpkg knows the version; macOS: the app into `ADE_PREFIX=$WORK/Applications`).
2. **A person's state.** A local hub: `ade hub new drill --no-github --persona <one> --client Drill --owner "Drill
   Owner"`; a project with `ade init`. `ade doctor` passes before the update.
3. **The update.** `ade update` at a terminal (a pty; none of the agent variables `agent_context` reads).
4. **The checks** below, then `ade update --rollback`, then `ade update` once more.

The release list is read once per run; a run where the newest and the previous are the same version is a FAIL (the
list was misread), never a pass.

## Acceptance criteria (each named by its test in `tests/`)
1. **update_ade_to_newest**: after `ade update`, `ade version` is the newest release and the kept `.ade.prev` is the
   previous one.
2. **update_rollback**: `ade update --rollback` puts the previous version back; `ade update` again gives the newest.
3. **update_terminal**: Better Terminal goes from the previous release to the newest; on macOS the previous app is kept
   as `Better Terminal.old.app`.
4. **update_keeps_hub_and_project**: after the update `ade doctor` still passes, the hub is still the default
   (`ade hub list`), and the project's `.ade/` files are unchanged.
5. **update_no_wizard**: `ade update` never opens the set-up wizard (there is a hub).
6. **update_picks_releases**: the drill's choice of newest and previous (from a fake release list) and its FAIL when
   they are the same, as unit tests with fakes, run by `tests/run.sh`.
7. **update_in_nightly**: `drills/matrix.json` lists the drill for both runners and CI runs it on pull requests;
   `tests/run.sh` checks both.
8. Evidence, not a test: this branch's CI `update` jobs, Ubuntu and macOS, pass (link the run).

## Evidence
- CI run 49766461395 on PR #23, commit b960658: https://github.com/better-ade/ade-drill/actions/runs/49766461395
  - `update (ubuntu-latest, ...)`: success, every feature `ok` and `ok` last (ade-cli 0.2.23 -> 0.2.24, Better
    Terminal 0.42.0 -> 0.43.0 as the .deb):
    https://github.com/better-ade/ade-drill/actions/runs/49766461395/job/153314032826 (artifact `update-ubuntu-latest`)
  - `update (macos-latest, ...)`: success, every feature `ok` and `ok` last (`Better Terminal.old.app` is 0.42.0):
    https://github.com/better-ade/ade-drill/actions/runs/49766461395/job/153314032918 (artifact `update-macos-latest`)
- The builder's local run on macOS (an empty environment, HOME, TMPDIR and ADE_PREFIX in a scratch folder, no claude on
  PATH), 2026-12-16: the same nine `ok` lines and `ok`.
- The verification command is the reviewer's to run and record.

## Not in this story
The hub's own update from its template (gap G8 stays `pending`); auto-update (A12); ADE Computer (D13).
