# D13: ADE Computer in the nightly

Status: **Approved 2026-12-16** (owner: "more test for ade-computer"). Risk: **low** (the nightly matrix and a new drill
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
