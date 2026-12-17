# D15: every drop at the start restarts, and a failing drill shows why

Status: **Done 2026-12-17** (approved 2026-12-17; owner: "yes please", to D15 on the e2e review page). Risk: **medium** (drill code
in CI; no secret, account or sign-in. It changes what counts as a failure, so the build's quick review applies).
Verification command: `bash tests/run.sh`.

## Why
The e2e review of 2026-12-17 (main 28b57eb) found that D14's restart covers less than it says:
- `wait()` (`drills/terminal/drive.py:28-35`) catches `WDGone` as a `WDError`. It then polls a dead tauri-driver until
  its timeout and raises `Stop`, so the restart never runs.
- `Session.open()` (`drive.py:386-387`) turns a `WDGone` from `WD.start` into `Stop`. `run()` calls `s.open()` outside
  its `try`, so a drop while the session opens is not restarted either.
- `Procs.stop` (`drive.py:115-125`) sends SIGTERM only when the group's leader is still running, so the app and
  WebKitWebDriver survive into the restart on the same home. Only a leader that times out gets SIGKILL.

The review also found these:
- `drills/run.sh:6` prints only the last 5 lines of a failing drill.
- The terminal drill pins ade-terminal v0.38.0. The current release is v0.43.0.
- `ci.yml` has no `concurrency`, so a new push leaves the old run going.

## The change
1. `wait()` re-raises `WDGone` at once. Other `WDError`s are retried as now.
2. `Session.open()` lets `WDGone` from `WD.start` through. A W3C error answer stays `Stop`, as now.
   `run()` opens the session inside the restart's `try`, so a drop while opening restarts once, as D14 does for the
   start.
3. `Procs.stop()` sends SIGTERM to every process group it started, whether or not the leader is still running. After
   the wait, it sends SIGKILL to every group, so whatever ignored SIGTERM ends. A group that is already gone
   (`OSError`) is skipped.
4. `drills/run.sh` prints the last 40 lines of a failing drill.
5. `drills/pins.sh` pins `ADE_TERMINAL_REF` to `v0.43.0`. If a step fails on 0.43.0 because the app moved since
   0.38.0 (a label, a place), update that step. A real fault in the release is reported in the PR, not worked around.
6. `ci.yml` gets `concurrency: { group: "ci-${{ github.ref }}", cancel-in-progress: "${{ github.event_name ==
   'pull_request' }}" }`: a pull request's newer push cancels its older run, and runs on main always finish.

The proposal page shows the current lines and the diffs for each:
https://claude.ai/artifact/SDtk7yoUvpTh5YKR1tmunA

## Acceptance criteria (each named by its test)
1. **wait_lets_a_drop_through** (`tests/test_terminal.py`): a `fn` that raises `WDGone` makes `wait()` raise `WDGone`
   on the first call, with no polling. A `fn` that raises a plain `WDError` and then returns a value is still retried.
2. **drop_in_a_wait_restarts**: a `WDGone` raised inside a `wait()` during the start restarts once, as D14's
   `start_restarts_once` does. The report ends in `ok`.
3. **drop_while_opening_restarts**: a `WDGone` from `WD.start` in `Session.open()` restarts once. A W3C error answer
   there gives one session and the report as today.
4. **stop_ends_the_group**: a group whose leader has exited but whose child still runs is ended by `Procs.stop()`. So
   is a member that ignores SIGTERM. No process the test started survives it.
5. **failing_drill_shows_its_end** (`tests/`, bash or Python): `drills/run.sh` on a stand-in drill that prints 60
   lines and fails shows `FAIL` and exactly its last 40 lines.
6. **ci_cancels_superseded_pr_runs** (`tests/run.sh`'s workflow checks): `ci.yml` has the concurrency group, with
   cancel only for pull requests.
7. Evidence, not a test: this branch's CI `terminal app` job passes on v0.43.0. Its `ok` lines are recorded here.
8. D14's five tests still pass unchanged.

## Cost
None beyond CI minutes (free for this public repo).

## Not in this story (from the same review; each is its own story if wanted)
- Signal handlers and a total deadline in the terminal drill.
- Retries and timeouts in pins, lib and raw-ubuntu.
- computer-update's timeouts.
- The file manager's `readline()` timeout.
- Pinning `ubuntu-latest`.
- The golden `ade_has` "pending" gap.

## Evidence (AC 1 to 8)
Pull request #26 (https://github.com/better-ade/ade-drill/pull/26), commit 939bdbe. Run 49941252875
(https://github.com/better-ade/ade-drill/actions/runs/49941252875), 2026-12-17:
- The gate: ade-reviewer ran `bash tests/run.sh` on 939bdbe with a clean tree: last line `ok`, exit 0. It covers AC 1 to 4
  and AC 8 (`tests/test_terminal.py`: `test_wait_lets_a_drop_through`, `test_drop_in_a_wait_restarts`,
  `test_drop_while_opening_restarts`, `test_stop_ends_the_group`; D14's five tests unchanged in body) and AC 5 and 6
  (`tests/run.sh`: `failing_drill_shows_its_end`, `ci_cancels_superseded_pr_runs`).
- AC 7: `terminal app (the ade-terminal release)`, job 153929583252: **pass** in 1m44s, on v0.43.0:
  - `ok release: ade-terminal v0.43.0, Better.Terminal_0.43.0_amd64.AppImage, sha256 d8b5e082...c0ace as in the release's SHA256SUMS`
  - `ok attach_pdf: drill-notes.pdf attached in the Scratchpad, shown as 'PDF×drill-notes.pdf', ...`
  - `ok agent_strip: a sub-terminal opened in the strip of tabs on top of the terminal (y 44 to 78, the terminal from y 99); 'agent, working' shows the agent icon (data-agent-state=working)`
  - `ok hub_projects: the Code trail's Projects group lists api (...), web (...)`
  - `ok thoughts_popout: popped out over the window and docked back; the text was kept both ways`
  - `ok reveal: the stand-in file manager was asked to show .../home/hub/notes/plan.md ...; nothing was opened`
  - `ci / verify`: pass in 1m22s. The other jobs were still running when this was written.
- Review (medium, quick): no high or medium findings; lows are in the PR.
