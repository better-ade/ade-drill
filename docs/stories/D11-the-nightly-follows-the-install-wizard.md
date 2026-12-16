# D11: the nightly follows ade's install wizard

Status: **Done 2026-12-16** (reviewer; the nightly after the merge is still to check; approved 2026-12-16, owner: "stability and update drills please"). Risk: **low** (drill scripts, answer
files, golden files and their tests; CI only, stand-ins for every account; no secret, sign-in, personal data or money).
Verification command: `bash tests/run.sh`.
Evidence: nightly run 49712418749 (2026-12-16, issue #20). Seven drill jobs fail, all at the same place: ade 0.2.24's
set-up wizard (ade-cli A60, PR #122), which the drills never answer.

## Why
ade-cli 0.2.24 (A60) opens a set-up wizard at a terminal: `install.sh` runs `ade setup --install`, which on a new
machine shows a welcome screen and then one screen per step. Every screen ends with
`Enter: <what>   Ctrl-C: stop (ade setup comes back here)` and waits for Enter (or Space). The steps, their questions
and what they change are unchanged.

| Job | Where it stops |
|---|---|
| golden, Ubuntu and macOS, release | `install: curl ... \| bash`: "the program did not end within 180 s; the screen ends with: ... Enter: start" |
| golden, Ubuntu, ade main | `guide`: "waited 90 s for [How do you use Claude?]; the screen ends with: ... Enter: start" |
| raw-ubuntu, server and desktop, release and main | `install`: "a question the drill has no answer for, at install: [Enter: start ...]" |

## The change
1. **The person's path, not a way round it.** The drills do not set `ADE_WIZARD=off`: a person who runs the README's
   install line now lands in the wizard, so the drills follow it.
2. **golden (`drills/golden/run.py`)**: when the install's terminal shows the wizard, the guide goes on in that same
   terminal (the person never types `ade setup`); with `GOLDEN_ADE_REF` (install.sh with no terminal, so no wizard),
   `ade setup` on a terminal opens it. Either way, each wizard screen's `Enter: ...` line is answered with Enter, as
   often as it comes, and the guide's existing answers stay as they are.
3. **raw-ubuntu (`drills/raw/`)**: the same rule in its answers: a wizard screen gets Enter whenever it comes.
4. **Golden files**: `GOLDEN_UPDATE=1` takes the wizard's screens for `linux` and `macos` from a run of this branch's
   golden job (its artifact), as D9 did; `computer` is left as it is. A wizard screen starts with `ESC[H ESC[J`
   (never `ESC[2J`): the recorded screens must be the page as the person sees it, stable from run to run.
5. **The first-run report** counts a wizard screen as a screen, not as a question, and lists its time.

## Acceptance criteria (each named by its test in `tests/`)
1. **wizard_enter_answered**: a fake wizard screen (`Enter: start   Ctrl-C: stop (ade setup comes back here)`) gets
   Enter, every time it comes, and nothing else.
2. **install_goes_on_into_guide**: when the install's terminal shows the wizard, the guide step drives that terminal and
   does not start a second `ade setup`.
3. **raw_wizard_answer**: the raw drill's answers answer a wizard screen with Enter, at install and in the guide.
4. **wizard_screens_stable**: two cleaned recordings of the same wizard page are equal (the page clear and the redraw
   leave no run-to-run difference in the golden text).
5. **golden_files_current**: the golden transcripts for `linux` and `macos` hold the wizard's screens (taken from this
   branch's CI run).
6. Evidence, not a test: this branch's CI golden and raw-ubuntu jobs get past `install` and `guide` (link the run).
   The nightly after the merge has no job failing at the wizard.

## Evidence (this branch, PR #21)
- CI run 49747175257 (https://github.com/better-ade/ade-drill/actions/runs/49747175257), the code before the golden
  files: all four raw-ubuntu jobs and the golden ade main job passed; the golden release jobs (Ubuntu, macOS) passed
  `install` and `guide` and every later step, failing only `screens` (23 screens changed: the wizard's pages). The
  golden files for `linux` and `macos` were taken from its artifacts (golden-ubuntu-latest-release,
  golden-macos-latest-release).
- CI run 49748479000 (https://github.com/better-ade/ade-drill/actions/runs/49748479000), with those golden files: every
  job passed. Golden release: `screens: 13 screens equal transcripts/linux/` (18 ok, 6 pending) and
  `transcripts/macos/` (17 ok, 7 pending); golden ade main 17 ok, 6 pending; raw-ubuntu server and desktop, release
  and main: `install` and `guide` ok (41 to 44 prompts answered). The pending rows are the G-gaps, as before.
- The nightly after the merge is still to come (criterion 6's second half).

## Verification (reviewer, 2026-12-16, head 1ba0366)
- `bash tests/run.sh` on 1ba0366, run by the reviewer: output `ok`, exit code 0.
- Criteria 1-5 map to tests: wizard_enter_answered, install_goes_on_into_guide, wizard_screens_stable, golden_files_current (tests/test_golden.py); raw_wizard_answer (tests/test_raw.py). Each asserts what its criterion says.
- CI run 49749297862 on the PR head: every check reads pass (ci / verify, golden x3, raw Ubuntu x4, terminal app); ui tour skipped. Golden: install and guide ok, `13 screens equal` for linux and macos. Raw: install and guide ok, 41 to 44 prompts answered.
- Scope: only golden, raw, their tests, the linux and macos golden files; computer golden untouched; no ADE_WIZARD=off in code.
- Open: criterion 6's second half (the first nightly after the merge) is checked by the coordinator after the merge.

## Not in this story
The pending gaps G2 to G8 (they stay `pending`); an update drill (D12); ADE Computer in the nightly (D13).
