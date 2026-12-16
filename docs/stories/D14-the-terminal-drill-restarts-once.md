# D14: the terminal drill restarts once when tauri-driver loses the app

Status: **Done 2026-12-16** (approved 2026-12-16; owner: "yes pleas", to "a story so the terminal drill retries once when tauri-driver
drops its connection"). Risk: **medium** (drill code in CI, no secret, account or sign-in; but a retry decides what
counts as a failure, so the build's quick review applies).
Verification command: `bash tests/run.sh`.

## Why
Twice on 2026-12-16 the terminal drill failed all five features over one lost connection, with nothing wrong in the
release:
- Nightly run 49784708289, job `drill terminal (ubuntu-24.04)`: the app started (its screenshot `01-started.png`
  shows the first-run Welcome), then the drill's first click, on Welcome's "Not now", got
  `Remote end closed connection without response` from tauri-driver. tauri-driver's own log (`processes.log`) says
  `Error serving connection: ... Connection reset by peer (os error 104)`: its link to WebKitWebDriver was cut.
- PR #23's first CI attempt (job 153375412609) failed with the same error; its rerun passed every feature.

Every feature then read `not run, the drill hit WDError: ...`, and the nightly was red.

## The change
1. `WD.req` (`drills/terminal/drive.py`) raises `WDGone`, a kind of `WDError`, when tauri-driver gives no answer at
   all (connection refused, reset or closed, or no answer in time). A W3C error answer stays a plain `WDError`.
2. When `WDGone` comes during the start (the session's first steps: Welcome, the first terminal, `cd ~/hub`), and only
   then, the drill restarts once: it quits the session, stops tauri-driver and what it started, starts tauri-driver
   again on new ports, opens a new session on the same home, and runs the start again. The features then run as now.
3. The drop is never hidden. Before the restart the log has a line naming the error, the last lines of
   `processes.log`, and which of the app and WebKitWebDriver were still running. The drill's output (what CI shows)
   gets one line before the report: `restarted once: tauri-driver lost the connection at the start (<error>)`. The
   drill still ends in `ok` when every feature passes after it.
4. A second drop at the start ends it as today: every feature is `FAIL <feature>: not run, tauri-driver lost the
   connection at the start twice (<error>)`. There is no third start.
5. Nothing else restarts: a `WDError` that is an answer, a `Stop` (a wait that ran out), and a drop during a feature
   fail exactly as they do now.

## Acceptance criteria (each named by its test in `tests/test_terminal.py`, offline: a fake tauri-driver, no app)
1. **lost_connection_is_its_own_error**: against a local HTTP server that closes the connection without an answer,
   and against no server at all, `WD.req` raises `WDGone`; against one that answers a W3C error, it raises a
   `WDError` that is not a `WDGone`.
2. **start_restarts_once**: a first session that loses the connection during the start, then a good one: the drill
   starts tauri-driver twice, runs the start twice and every feature once, and its report ends in `ok`.
3. **restart_is_said**: in that run, the output has the `restarted once: ...` line before the report, and the log has
   the error, the tail of `processes.log` and which processes were running.
4. **second_drop_fails**: two sessions that both lose the connection during the start: no third start, every feature
   `FAIL ... not run, tauri-driver lost the connection at the start twice (...)`, and no `ok`.
5. **only_a_drop_at_the_start_restarts**: a W3C error answer at the start, a `Stop` at the start, and a `WDGone` during
   a feature: one session each, no restart, and the report as today.
6. Evidence, not a test: this branch's CI `terminal app` job passes (it runs the real drill on every pull request).
   A real drop cannot be forced there; AC 2 to 5 cover it.

## Cost
None beyond CI minutes (free for this public repo). A restart adds about a minute to a run that hits it.

## Not in this story
A drop during a feature (not seen so far; its own story if it is). Why WebKitWebDriver cuts the link (the log lines in
AC 3 are there to find out). The golden path on `GOLDEN_TARGET=computer`.

## Evidence (AC 6)
Pull request #24 (https://github.com/better-ade/ade-drill/pull/24), commit 9a2ad46. Run 49800275842
(https://github.com/better-ade/ade-drill/actions/runs/49800275842), 2026-12-16:
- `terminal app (the ade-terminal release)`, job 153430321461: **success** in 1m23s, one session (no drop this run):
  `ok release` (v0.38.0), `ok attach_pdf`, `ok agent_strip`, `ok hub_projects`, `ok thoughts_popout`, `ok reveal`, `ok`.
- `ci / verify` (`bash tests/run.sh`), job 153430321318: success. Every other check passed; `ade ui tour video` skipped.
- The gate: ade-reviewer ran `bash tests/run.sh` on 9a2ad46 with a clean tree: `ok`, exit 0. No high or medium
  findings; the lows are in the PR.
