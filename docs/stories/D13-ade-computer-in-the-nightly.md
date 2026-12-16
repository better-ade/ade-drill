# D13: ADE Computer in the nightly

Status: **Done 2026-12-16** (approved 2026-12-16; owner: "more test for ade-computer"). Risk: **low** (the nightly matrix and a new drill
in CI; public images, no account, no secret, no sign-in).
Verification command: `bash tests/run.sh`.

## Why
ADE Computer is public since 0.1.9, but the nightly never runs it. Its image tests run only on its own pull requests,
so a change elsewhere (ade-cli, Ubuntu's packages, the base image) can break it unseen. And nothing checks that a
person's computer survives a new release: the home volume, the hub in it and its settings.

## The change
1. **The suite.** `ade-computer` at main on `ubuntu-24.04`, its verification command with the image tests on:
   `ADE_COMPUTER_IMAGE_TESTS=1 bash tests/run.sh`, as its own CI runs it (it builds the image; about 17 minutes).
2. **The update drill** `computer-update` (`drills/computer-update.sh`, logic in `drills/computer-update/`), on
   `ubuntu-24.04`, the way a person updates:
   - With the launcher of the release before the newest (`bin/ade-computer` from that tag), `up` a computer from
     `ghcr.io/better-ade/computer:<previous>`.
   - Inside it, as `ade`: a marker file in the home, a git setting (`git config --global user.name`), and a local hub
     (`ade hub new drill --no-github ...`).
   - `rm --keep-home`, then with the newest release's launcher `up` the same name from `:<newest>`.
   - The checks below. At the end, pass or fail, the drill removes its computer, home volume and network.

## Acceptance criteria (each named by its test in `tests/`)
1. **computer_suite_nightly**: `drills/matrix.json` lists the ade-computer suite with `ADE_COMPUTER_IMAGE_TESTS=1` on
   `ubuntu-24.04`; `tests/run.sh` checks it.
2. **computer_update_keeps_home**: the marker file and the git setting are there in the new computer.
3. **computer_update_keeps_hub**: the hub made in the old computer is the default in the new one and `ade doctor`
   passes there.
4. **computer_update_new_image**: the new container runs the newest image (its image id is the one
   `docker image inspect ghcr.io/better-ade/computer:<newest>` gives), Docker reports it healthy, and every process runs
   as uid 1000 (Docker's own `runc` start aside, as PC25 found).
5. **computer_update_cleans_up**: the computer, its volume and its network are gone after the drill, also after a
   FAIL (a unit test with a fake `docker`).
6. **computer_update_picks_releases**: the newest and previous tags from a fake release list, and a FAIL when they are
   the same, as unit tests run by `tests/run.sh`.
7. Evidence, not a test: this branch's CI runs the suite and the drill and both pass (link the run).

## Cost
GitHub Actions minutes are free for this public repo. The nightly gets about 17 minutes longer (the suite) plus the
drill's two image pulls, in parallel with the other jobs.

## Not in this story
The golden path on `GOLDEN_TARGET=computer` in the nightly (after D11, its own story); arm64.

## Evidence (AC 7)
Pull request #22 (https://github.com/better-ade/ade-drill/pull/22), commit e0bb0eb. Run 49749443342
(https://github.com/better-ade/ade-drill/actions/runs/49749443342), 2026-12-16:
- `suite ade-computer (ubuntu-24.04, image tests)`, job 153256921722
  (https://github.com/better-ade/ade-drill/actions/runs/49749443342/job/153256921722): **success**. It ran
  ade-computer at main a07354b with `ADE_COMPUTER_IMAGE_TESTS=1 bash tests/run.sh`, and its last line was `ok`
  (test_desktop_mcp 19, test_image 17, test_launcher 22, test_publish 5, test_schedules 9, test_static 18; 0 skipped;
  20 minutes).
- `computer update (ADE Computer, the previous release to the newest)`, job 153256921820
  (https://github.com/better-ade/ade-drill/actions/runs/49749443342/job/153256921820): **success** in 6 minutes:
  `ok picks_releases` (v0.1.9 then v0.1.10), `ok keeps_home`, `ok keeps_hub` (/home/ade/hubs/drill),
  `ok new_image` (0.1.10, sha256:a7a9d656dfce, healthy, 24 processes as uid 1000), `ok cleans_up`, `ok`.
- `ci / verify` (`bash tests/run.sh`), job 153256921952: success.
- The run's other failures are the golden path (3 jobs) and raw Ubuntu (4 jobs). Each stopped at `ade setup`'s new
  start screen ("Enter: start   Ctrl-C: stop (ade setup comes back here)"). Either the drill had no answer for it, or
  the install did not end within 180 s. These drills are not part of D13. Main's nightly fails them too (run
  49712418749), and story D11's branch is the one that changes them.

## Verification (reviewer, 2026-12-16)
Run by the reviewer on 22a57d6: `bash tests/run.sh` printed `ok` and exited 0 (the fakes, no Docker).
- Criteria 1 to 6 each have a named test (computer_suite_nightly in tests/run.sh; the others in
  tests/test_computer_update.py), and each fails when the code is broken: the cases break the hub, the image's health,
  the doctor, a start, a step inside and a `volume rm`, and a SIGTERM, and expect a FAIL line each time.
- Criterion 3 reads "ade doctor passes" as: exit 0, `hub memory link` OK, and no check worse than in the old
  computer. This is a fair reading.
- Criterion 5: the drill removes only the container, volume and network of its own name, and only when it made them. A
  computer of that name already there is never touched (tested).
- Criterion 7: run 49749443342, jobs `suite ade-computer (ubuntu-24.04, image tests)` (0 skipped in every file) and
  `computer update` both passed. The 7 golden and raw-Ubuntu failures belong to D11. ci.yml gives no secret to the new
  jobs.
