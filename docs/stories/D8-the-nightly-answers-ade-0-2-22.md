# D8: the nightly drill answers ade 0.2.22's prompts, so it can go green

Status: **Approved 2026-12-09** (owner: "drill fix: yes"). Risk: **low** (drill scripts, answer files, the matrix and their tests;
CI only, stand-ins for every account; no secret, sign-in, personal data or money). Verification command: `bash tests/run.sh`.
Evidence: nightly run 48153869286 (2026-12-08), issue #3 (15 daily comments since 2026-11-23).

## Why
Four nightly jobs fail on the drill's side, and each is the drill talking to ade as it was, not as it is now.

1. **golden, Ubuntu, release** (`install: curl ... | bash`, 180 s timeout). The installer now stops at
   `Install node now? [y/N]` (ade-cli 0.2.22, A53: node 24 from nodejs.org). `Drill.install` waits for the
   program to end and answers nothing. The "pending" G6, G7 and G8 lines are the drill's known gaps, they are not
   the failure: the exit is 1 because step 1 failed and 17 steps did not run.
2. **golden, Ubuntu, ade main** (`guide: ade setup`, 90 s wait for `How do you use Claude?`). The same node prompt,
   now at the guide, which has no `?Install node now?` line in `answers/guide.txt`.
3. **raw-ubuntu, all 4 jobs** (`guide: ade setup` exits 1). `Claude Code is not installed. Install it now? ... [y/N]`
   arrives already answered `no`. ade takes a yes/no as one key at a colour terminal (U11, ade-cli 0.2.18+, `ask_yn_key`),
   and the drill sends `text + "\n"` (`Term.send`). The key is taken and the Enter stays in the terminal, so the next prompt reads it as
   "default". After the 0.2.22 Chromium prompt (no rule: the catch-all sends Enter) and the viewer-extras `n`, the leftover
   Enter lands on the Claude Code prompt, whose rule says `y`. The same `no` shows in golden on 2026-12-04.
4. **ade-brain, macOS suite** (seen 2026-12-07, cancelled on 12-08): `test_keys_share.sh` and `test_keys_link.sh` fail
   with "age is needed for this test". The runner has no `age`, and the matrix row has no setup.

Not drill bugs: the macOS jobs cancelled on 12-08 ("The job was not acquired by Runner of type hosted even after
multiple attempts"; macOS arm64 capacity, 15 min in the queue). That is CI infrastructure, out of scope here.

## The change

### 1. One key at a yes/no prompt (the drill's `Term.send`, golden and raw)
`drills/golden/run.py:91-92`
```python
    def send(self, text):
        os.write(self.fd, text.encode() + b"\n")
```
```diff
     def send(self, text):
         os.write(self.fd, text.encode() + b"\n")
+
+    def answer(self, text):
+        """a yes/no: the key alone, then Enter only if no new line shows within 1.5 s. ade's key prompt (U11,
+        ask_yn_key) prints "yes" or "no" and a new line at once; a line prompt echoes the key and waits for Enter.
+        Never key and Enter together: the Enter would answer the next prompt."""
+        if text not in ("y", "n"): return self.send(text)
+        os.write(self.fd, text.encode()); mark = len(self.raw); end = time.time() + 1.5
+        while time.time() < end and b"\n" not in self.raw[mark:]:
+            if not self.read(0.3): return                       # the program ended
+        if b"\n" not in self.raw[mark:]: os.write(self.fd, b"\n")   # still on the prompt's line: a line prompt
```
`drills/raw/run.py:128-130`
```python
            for a in acts:
                if a in ("@second-terminal", "@message-the-bot", "@lock"): self.act(a)
                else: t.send({"@token": g.TOKEN, "@hub": g.HUB, "@enter": "", "@stop": "stop"}.get(a, a))
```
```diff
-                else: t.send({"@token": g.TOKEN, "@hub": g.HUB, "@enter": "", "@stop": "stop"}.get(a, a))
+                else: t.answer({"@token": g.TOKEN, "@hub": g.HUB, "@enter": "", "@stop": "stop"}.get(a, a))
```
`drills/golden/run.py:273` and `:276` (the guide's two answers)
```python
                for do in maybe.pop(got): t.send({"@enter": ""}.get(do, do))
                else: t.send({"@token": TOKEN, "@hub": HUB, "@enter": ""}.get(do, do))
```
```diff
-                for do in maybe.pop(got): t.send({"@enter": ""}.get(do, do))
+                for do in maybe.pop(got): t.answer({"@enter": ""}.get(do, do))
-                else: t.send({"@token": TOKEN, "@hub": HUB, "@enter": ""}.get(do, do))
+                else: t.answer({"@token": TOKEN, "@hub": HUB, "@enter": ""}.get(do, do))
```

### 2. The golden install answers the node prompt
`drills/golden/run.py:254-255`
```python
            t = self.term(["bash", "-c", "curl -fsSL %s | bash" % url], self.home, "install")
            rc = t.wait(180); need(rc == 0, "the installer ended with exit %d: %s" % (rc, t.tail()))
```
```diff
             t = self.term(["bash", "-c", "curl -fsSL %s | bash" % url], self.home, "install")
+            t.expect("Install node now?", 120); t.answer("y")   # node from nodejs.org, as a person says yes (A53)
             rc = t.wait(180); need(rc == 0, "the installer ended with exit %d: %s" % (rc, t.tail()))
```
`drills/golden/answers/guide.txt:3-4`
```
?This runs: sudo apt-get	n
?This runs: brew install	n
```
```diff
 ?This runs: sudo apt-get	n
 ?This runs: brew install	n
+?Install node now?	y
+?Install Chromium for the agents' browser	n
```
(Lines checked against `drills/golden/run.py` on origin/main and ade-cli origin/main: `Term` has `read`, `expect`, `send`, `wait` and `tail` only, so `answer` uses `read`; the prompts are `tty_confirm "Install node now?"` (`ade:5154`) and `"Install Chromium for the agents' browser (about 150 MB)? ..."` (`ade:5069`); `ask_yn_key` ends with `ask_out "$CHOICE"$'\n'` (`ade:1276`). If the installer asks anything after node, the 180 s wait fails with that prompt on screen, and AC 10's run shows it.)
(`ci-tools.sh` already puts Playwright's Chromium on the runner. The `ade main` job gets its node from the guide's
prompt, since `install.sh` from a checkout runs with no terminal.)

### 3. The raw answers name the Chromium prompt
`drills/raw/answers.txt:7-9`
```
^Install (\S+ )*(bat|poppler-utils|chafa)( \S+)* now\?	n
Claude Code is not installed\. Install it now\?	y
^Install .* now\? .*\[[yY]/[nN]\]$	y
```
```diff
 ^Install (\S+ )*(bat|poppler-utils|chafa)( \S+)* now\?	n
+^Install Chromium for the agents' browser	n
 Claude Code is not installed\. Install it now\?	y
```

### 4. The ade-brain macOS suite gets `age`
`drills/matrix.json:10`
```json
    { "repo": "ade-brain",          "os": "macos-latest",  "command": "bash tests/run.sh" },
```
```diff
-    { "repo": "ade-brain",          "os": "macos-latest",  "command": "bash tests/run.sh" },
+    { "repo": "ade-brain",          "os": "macos-latest",  "command": "bash tests/run.sh",
+      "setup": "command -v age >/dev/null || brew install age" },
```

## Acceptance criteria (tests/test_golden.py, tests/test_raw.py)
1. **answer_sends_one_key**: against a fake program that reads one key, `Term.answer("y")` sends `y` and no Enter.
2. **answer_falls_back_to_enter**: against a fake line prompt that ignores a lone `y`, `answer` adds the Enter after the wait.
3. **no_leftover_enter**: against a fake with two key prompts then a third, the third receives only its own answer (the 2026-12-08 "no").
4. **raw_converse_uses_answer**: `converse` in drills/raw/run.py sends through `answer`.
5. **golden_install_answers_node**: a fake installer that stops at `Install node now? [y/N]` ends 0 under `Drill.install`.
6. **guide_txt_node_and_chromium**: `answers/guide.txt` has `?Install node now?` -> `y` and the Chromium line -> `n`, and `guide()` takes both.
7. **raw_answers_chromium**: `flow.answer_for` on the Chromium prompt gives `n`, and on the Claude Code prompt gives `y`.
8. **matrix_brain_macos_age**: the ade-brain macOS row in `matrix.json` carries a setup that installs `age`, and the matrix test still passes.
9. **verification_command**: `bash tests/run.sh` passes.
10. **nightly_after**: one dispatched nightly (the reviewer's, with the owner's yes) shows the golden and raw jobs past the Claude Code step; any later failure goes to its own ticket. Evidence, not an automated test.

## Out of scope
- The macOS jobs cancelled for runner capacity: retry or `continue-on-error` for them is a separate decision for the owner.
- **Follow-up in ade-cli** (product, separate story): `ask_yn_key` leaves the typed Enter in the terminal, and a line-mode
  fallback after a key prompt makes scripted and remote use fragile. Also the Chromium prompt is `tty_confirm` on `/dev/tty` only.
- G6, G7, G8 stay "pending": they are known product gaps (ade-brain, ade-skills, ade-cli), not this fix. Golden macOS on 2026-12-07
  ended early at the guide (`the program ended before [Press Enter when done]`): not reproduced on 12-08 (cancelled), so unexplained.
- The ui-tour pin `v0.2.16` (`drills/pins.sh:5`, a PLACEHOLDER; it is an existing tag; the tour runs only on dispatch, so it is not
  in the nightly's failures). Moving it to `v0.2.22` touches `drills/pins.sh:5` and `:21-22` (the placeholder branch becomes the
  tag check), `tests/test_ui_tour.py:152-155` (asserts the word PLACEHOLDER), and the tour's selectors against 0.2.22, which only a dispatched run can show. A separate story.
