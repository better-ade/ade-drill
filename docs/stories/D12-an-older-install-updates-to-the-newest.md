# D12: an older install updates to the newest

Status: **Done 2026-12-16** (the reviewer's gate green on f79c31b and, after the fix round, on a064e04; see
Verification). Approved 2026-12-16 (owner:
"stability and update drills please"). Risk: **high** (raised from low by the coordinator, 2026-12-16: the CI job's
read-only `GITHUB_TOKEN` reaches `ade update`'s environment; otherwise a new drill in CI, public releases, a local hub
with `--no-github`, no account, no sign-in).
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

## Verification
Run by the reviewer (alvin-reyes's session, reviewer role), 2026-12-16, on f79c31b with a clean tree:
```
$ bash tests/run.sh
ok
exit=0
$ python3 tests/test_update.py
Ran 47 tests in 1.125s
OK
```
CI on f79c31b, run 49766887788 (https://github.com/better-ade/ade-drill/actions/runs/49766887788): `ci / verify`
success; `update (ubuntu-latest)` job 153315481744 success; `update (macos-latest)` job 153315482393 success. The
golden and raw-ubuntu failures in that run are D11's (PR #21), not this story's. The Ubuntu job's report:
```
ok releases: ade-cli 0.2.23 -> 0.2.24, Better Terminal 0.42.0 -> 0.43.0
ok previous: ade 0.2.23 in /tmp/ade-drill.hJJDRi/prefix/bin, Better Terminal 0.42.0 (the better-terminal deb)
ok state: hub /tmp/ade-drill.hJJDRi/home/hubs/drill (the default), a project with 10 .ade/ files, ade doctor passes (41 rows)
ok update: exit 0 at a terminal, → needs you nothing
ok update_ade_to_newest: ade 0.2.24, 0.2.23 kept as .ade.prev
ok update_terminal: 0.42.0 -> 0.43.0
ok update_keeps_hub_and_project: ade doctor passes as before, /tmp/ade-drill.hJJDRi/home/hubs/drill is the default, 10 .ade/ files unchanged
ok update_no_wizard: no wizard on the screen in ade update, ade update --rollback, ade update (again)
ok update_rollback: --rollback gave ade 0.2.23 (0.2.24 kept), ade update again gave ade 0.2.24
ok
```
macOS: the same lines; `update_terminal` adds `Better Terminal.old.app is 0.42.0`.

Tests, each criterion: 1 `AdeToNewest`, 2 `Rollback`, 3 `Terminal`, 4 `KeepsHubAndProject`, 5 `NoWizard` (the three
wizard marks are ade's own strings), 6 `PicksReleases`, 7 `InNightly` and `tests/run.sh`'s `update_in_nightly`; each
asserts what its criterion says. 8 is the CI run above. drive.py's wiring has no unit test; the CI run covers it.

Review for high risk: the build's thorough review, then one adversarial pass on the token. The token goes from the
step's env to drive.py, signs the two release-list reads to api.github.com, and, as `ADE_INSTALL_GITHUB_TOKEN`, reaches
Better Terminal's tagged installer (which sends it on stdin to api.github.com only) and the three `ade update` runs and
their children. It is never in argv, a log, a screen or the report: both jobs mask only checkout's and the env's
`***`, and neither artifact holds a token marker. The token is the job's own (Contents: read, Metadata: read), a fork's
pull request gets a read-only one and no secrets, and the job uses no `secrets.*`: the nightly's existing pattern,
privilege not widened. No blocking finding. Follow-ups, not blocking:
- medium: a local run forwards a shell's `GITHUB_TOKEN` (maybe a broad personal token) to `ade update` as
  `ADE_INSTALL_GITHUB_TOKEN`; docs/notes/D12.md says "no token reach ade" and "a local run ... unsigned reads". The same
  code would see the token in a person's own `ade update`, so exposure does not grow, but the note is wrong. Forward it
  only under `GITHUB_ACTIONS=true` and correct the note.
  - fixed in 87bdb71, test `TokenStaysInCI.test_a_local_run_hands_on_no_token` (and
    `test_in_github_actions_the_jobs_token_is_handed_on_as_before`)
- low: `api_get` sets Authorization as a plain header, which urllib keeps on a redirect; use `add_unredirected_header`.
  - fixed in 87bdb71, test `TokenStaysInCI.test_a_redirect_does_not_get_the_signature`
- low: `dpkg-query` runs with the drill's whole environment.
  - fixed in 87bdb71, test `TokenStaysInCI.test_dpkg_query_gets_no_token`
- low: `run_pty`'s drain has no deadline and its `waitpid` blocks; two hung 900 s runs pass the job's 30 minutes, so
  the job is cancelled before it prints its report (still red).

### Re-gate after the fix round
Run by the reviewer (alvin-reyes's session, reviewer role), 2026-12-16, on a064e04 with a clean tree:
```
$ bash tests/run.sh
ok
exit=0
$ python3 tests/test_update.py
Ran 51 tests in 1.125s
OK
```
The fix, 87bdb71, changes only `drills/update/drive.py` (three hunks, one per finding), its tests, the note and
`update.sh`'s comment. Each fix holds:
- the token in GitHub Actions only: `token` is `GITHUB_TOKEN` only when `GITHUB_ACTIONS == "true"`, and the header
  and `ADE_INSTALL_GITHUB_TOKEN` both come from it. Every other child gets `person_env`, which holds no token.
  `test_a_local_run_hands_on_no_token` checks all four child environments (both installers, the version check,
  `ade update`) and the request's headers, unset and with `GITHUB_ACTIONS=false`.
  `test_in_github_actions_the_jobs_token_is_handed_on_as_before` checks that CI still signs the read and hands the
  token to Better Terminal's installer and `ade update`, and to nothing else.
- the redirect: Authorization is an unredirected header. `test_a_redirect_does_not_get_the_signature` runs urllib's
  own `redirect_request` and finds no Authorization.
- `dpkg-query` runs with `PATH` alone; `test_dpkg_query_gets_no_token` checks it.
- Proof the tests bite (a scratch copy): with the pre-fix drive.py, the three fix tests fail. With the token dropped in
  CI, the CI test fails.

CI on a064e04, run 49777392182: `ci / verify` success; `update (ubuntu-latest)` job 153351461541 and
`update (macos-latest)` job 153351461635 success. The nine `ok` lines and `ok` are the same as above, and the token's
permissions are still Contents: read, Metadata: read. Each log masks only checkout's and the env's `***`. Neither
artifact (18 files each) holds a token marker. The golden and raw-ubuntu failures are D11's. Still open, not
blocking: the `run_pty` finding above, and line 3 of docs/notes/D12.md still reads "Risk low ... no secret" (the
builder's note; the story's risk, high, stands).

## Not in this story
The hub's own update from its template (gap G8 stays `pending`); auto-update (A12); ADE Computer (D13).
