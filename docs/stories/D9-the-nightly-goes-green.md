# D9: the nightly goes green: stable screens, ade main's GitHub question, gitleaks on macOS

Status: **Approved 2026-12-09** (owner: "yes to all"). Risk: **low** (drill scripts, an answer file, the matrix, golden
files and their tests; CI only, stand-ins for every account; no secret, sign-in, personal data or money).
Verification command: `bash tests/run.sh`.
Evidence: nightly run 48284543894 (2026-12-09, the D8 check). D8's AC 10 is met: every golden and raw job got past the
Claude Code step, and all four raw-ubuntu jobs passed (the desktop apt-get failure did not come back). Four jobs still
fail, for three reasons, all on the drill's side.

## Why
1. **golden, Ubuntu and macOS, release**: `screens: 10 screen(s) changed`. ade 0.2.22's wording differs from the golden
   files (node from nodejs.org, `[y/N] yes`, `✓ checked:`, the arrow-key pickers). Taking the new screens as they are
   would also take what changes from run to run: spinner frames (`⠋ gh repo  0s`) and a picker drawn again after every
   key (`How do you use Claude? [account]: a`, `: ac`, `: acc`, ...). A golden file with those fails the next night.
2. **golden, Ubuntu, ade main**: `waited 90 s for [Press Enter to open github.com]`. ade main now asks
   `Sign in to GitHub now? [Y/n]` before it runs `gh auth login --web`; the answer file has no line for it.
   0.2.22 does not ask, so the answer is optional (`?`).
3. **suite ade-brain, macOS**: `FAIL: gitleaks is not installed in CI` (test_learn.sh, test_precommit.sh). The job used
   to be cancelled; D8 gave it `age`, so it now runs to the end and finds gitleaks missing too.

## The change

### 1. clean() drops spinner frames and keeps a picker's last frame

`drills/golden/screens.py:21-32`
```python
def clean(text, subs):
    """a screen as a golden file holds it: the drill's own folders, and what differs from run to run, as fixed words"""
    for a, b in subs: text = text.replace(a, b)
    text = re.sub(r"\((\d+)s\)", "(Ns)", text)
    ...
    text = re.sub(r"(/telegram:access pair )[0-9a-f]{6}\b", r"\1<code>", text)
    return "\n".join(l.rstrip() for l in text.split("\n")).strip("\n") + "\n"
```
```diff
+SPIN = re.compile(r"^[⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏] .* \d+s$")
+MENU = re.compile(r"^(› |  )\d+\) ")
+HINT = re.compile(r"^  ↑/↓ ")
+
+
+def last_frames(lines):
+    """a picker draws itself again on each key: keep its last frame (menu, hint, prompt line) only"""
+    out, start = [], None
+    for l in lines:
+        if MENU.match(l) and not (out and MENU.match(out[-1])):
+            if start is not None and len(out) >= 2 and HINT.match(out[-2]): del out[start:]
+            start = len(out)
+        out.append(l)
+    return out
+
+
 def clean(text, subs):
     ...
     text = re.sub(r"(/telegram:access pair )[0-9a-f]{6}\b", r"\1<code>", text)
-    return "\n".join(l.rstrip() for l in text.split("\n")).strip("\n") + "\n"
+    lines = [l.rstrip() for l in text.split("\n") if not SPIN.match(l.rstrip())]
+    return "\n".join(last_frames(lines)).strip("\n") + "\n"
```
Then `GOLDEN_UPDATE=1` takes the new wording for `linux` and `macos` from a run of this branch's golden job (its
artifact), not by running ade on the Mac. `computer` is left as it is (not in the nightly).

### 2. The golden setup answers ade main's GitHub question

`drills/golden/answers/guide.txt:13-14`
```
How do you use Claude?	account
Press Enter to open github.com	@enter
```
```diff
 How do you use Claude?	account
+?Sign in to GitHub now?	y
 Press Enter to open github.com	@enter
```

### 3. The ade-brain macOS suite gets gitleaks

`drills/matrix.json:10-11`
```json
    { "repo": "ade-brain",          "os": "macos-latest",  "command": "bash tests/run.sh",
      "setup": "command -v age >/dev/null || brew install age" },
```
```diff
     { "repo": "ade-brain",          "os": "macos-latest",  "command": "bash tests/run.sh",
-      "setup": "command -v age >/dev/null || brew install age" },
+      "setup": "command -v age >/dev/null || brew install age; command -v gitleaks >/dev/null || brew install gitleaks" },
```

## Acceptance criteria (tests/test_golden.py; the matrix check beside test_golden.py:252)
1. **spinner_dropped**: a screen with `⠋ gh repo  0s` lines cleans to the same text as one without them.
2. **picker_last_frame**: a picker drawn 8 times (one per key of `account`) cleans to its last frame only; two
   different pickers on one screen both stay.
3. **plain_lists_kept**: a numbered list with no hint line (`  1) ...` in plain output) is not cut.
4. **github_question**: with a stand-in ade that asks `Sign in to GitHub now? [Y/n]`, the guide answers `y` and goes
   on; with one that does not ask, it goes on too.
5. **brain_mac_gitleaks**: the matrix's ade-brain macOS setup installs gitleaks when it is missing.
6. **verification_command**: `bash tests/run.sh` passes.
7. **nightly_after**: one dispatched nightly (the reviewer's, with the owner's yes) shows the golden release jobs with
   `screens` ok and the ade main job past step 3. Evidence, not an automated test.

## Out of scope
- G6, G7 and G8 stay pending (their own tickets in ade-brain and ade-cli).
- The `computer` golden files, and ade-cli's own wording.
