# D10: ade-terminal in the nightly: its tests, and its released app used the way a person uses it

Status: **Approved 2026-12-10** (owner: "both", to A, ade-terminal's tests in the nightly, and B, a drill that drives
the released app). Risk: **medium** (CI only, stand-ins for every account, a public release; no secret, sign-in,
personal data or money).
Verification command: `bash tests/run.sh`. The drill itself needs Linux, Xvfb and the network. CI runs it on every pull
request and nightly, and that run's output is the drill's evidence.
Depends on ade-terminal v0.38.0, released 2026-12-10. That release brought AT1, FS1, HP1, TH1 and RF2.

## Why
ade-terminal is in none of the nightly's suites or drills. Its own CI checks one pull request at a time. On
2026-12-10, `ct10_send_terminal_no_enter` failed once on the 0.38.0 release PR, which changed only the version, and
passed on a rerun. Nothing checks main every night, and nothing checks the released app's features end to end.

## The change

### A. The suite: ade-terminal's typecheck and unit tests at main, every night

`drills/matrix.json:12-14`
```json
    { "repo": "ade-skills",         "os": "ubuntu-latest", "command": "bash tests/run.sh",
      "setup": "npm install -g @anthropic-ai/claude-code@2.1.330 && curl -sSL https://github.com/gitleaks/gitleaks/releases/download/v8.30.1/gitleaks_8.30.1_linux_x64.tar.gz | tar xz gitleaks && sudo mv gitleaks /usr/local/bin/" }
  ],
```
```diff
     { "repo": "ade-skills",         "os": "ubuntu-latest", "command": "bash tests/run.sh",
       "setup": "npm install -g @anthropic-ai/claude-code@2.1.330 && curl -sSL https://github.com/gitleaks/gitleaks/releases/download/v8.30.1/gitleaks_8.30.1_linux_x64.tar.gz | tar xz gitleaks && sudo mv gitleaks /usr/local/bin/" },
+    { "repo": "ade-terminal",       "os": "ubuntu-latest", "command": "npm ci && npx tsc --noEmit && npm test",
+      "setup": "sudo apt-get update && sudo apt-get install -y --no-install-recommends fish zsh && sudo n 20 && node --version" }
   ],
```
ade-terminal's CI uses Node 20, so the suite runs on Node 20. The runner's default differs (Node 24 on ubuntu-latest,
now Ubuntu 26.04, with no Node 20 in its tool cache), so the setup pins it with the runner's `n` and prints the version.

### B. The drill `terminal`: the released Linux app, driven with WebDriver

- `drills/terminal.sh`:
  - Downloads the AppImage for the machine (amd64 on CI, aarch64 on an arm64 Linux or Docker) of the ade-terminal
    release pinned in `drills/pins.sh`
    (`ADE_TERMINAL_REF`, default `v0.38.0`), and checks it against the release's `SHA256SUMS`.
  - Starts it under Xvfb with `tauri-driver` and `WebKitWebDriver` on a stand-in hub. The WebDriver package is
    `webkitgtk-webdriver` on Ubuntu 26.04 and `webkit2gtk-driver` before it; the setup installs whichever apt offers.
  - Uses each feature below the way a person would: clicks and keys in the real webview, with no test hook in the app.
  - Prints `ok <feature>` or `FAIL <feature>: <why>` for each feature, and `ok` as its last line only when all pass.
  - Saves a screenshot after each step.
- The drill runs on `ubuntu-24.04`, not `ubuntu-latest`. ubuntu-latest is now Ubuntu 26.04, and there the v0.38.0
  AppImage aborts as it starts under Xvfb ("Could not create default EGL display: EGL_BAD_PARAMETER"). The drill goes
  back to ubuntu-latest when the follow-up, an ade-terminal story: the AppImage runs on Ubuntu 26.04, is done.
- `drills/terminal/`: the stand-in hub and its files, the stand-in file manager, and the driver script.
- Why this works on a release: wry turns on WebKitGTK automation in any build when the process has
  `TAURI_WEBVIEW_AUTOMATION=true`, and `tauri-driver` sets it. This is ade-terminal's design
  `docs/superpowers/specs/2026-11-09-desktop-e2e-design.md`, section 2, "Already true". If a later ade-terminal
  release drops a launch variable (its story e15, not built at v0.38.0), the drill fails and says so; it never falls
  back to a test build.

`drills/matrix.json:25-26`
```json
    { "name": "raw-ubuntu", "os": "ubuntu-latest", "target": "desktop", "ade": "main" }
  ]
```
```diff
-    { "name": "raw-ubuntu", "os": "ubuntu-latest", "target": "desktop", "ade": "main" }
+    { "name": "raw-ubuntu", "os": "ubuntu-latest", "target": "desktop", "ade": "main" },
+    { "name": "terminal",   "os": "ubuntu-24.04", "setup": "bash drills/terminal/ci-tools.sh" }
   ]
```

## Acceptance criteria (each named by its test)
1. **d10_suite** (`tests/run.sh`): `drills/matrix.json` has the ade-terminal suite on `ubuntu-latest` with the
   command `npm ci && npx tsc --noEmit && npm test` and the setup
   `sudo apt-get update && sudo apt-get install -y --no-install-recommends fish zsh && sudo n 20 && node --version`.
2. **d10_pin** (`tests/test_terminal.py`):
   - `drills/pins.sh` names `ADE_TERMINAL_REF`, and the `pins` drill fails when that tag does not exist.
   - `bash drills/terminal.sh --pin` prints the pin.
3. **d10_checksum** (`tests/test_terminal.py`): the drill refuses an AppImage whose sha256 is not the one in the
   release's `SHA256SUMS`, and refuses a release with no `SHA256SUMS`.
4. **d10_attach_pdf** (AT1): in the Scratchpad, a fixture PDF is attached and its attachment shows.
5. **d10_agent_strip** (FS1):
   - A sub-terminal opens in the vertical strip on the right.
   - A pane running a stand-in `claude` shows the agent icon.
6. **d10_hub_projects** (HP1): the Code trail lists the stand-in hub's projects.
7. **d10_thoughts_popout** (TH1): the Thoughts pad pops out and docks back, and its text is kept.
8. **d10_reveal** (RF2):
   - A file opens in the Preview, and its "Open Containing Folder" button is clicked.
   - The stand-in file manager records that file's path, on the `org.freedesktop.FileManager1` D-Bus call or
     through `xdg-open`, whichever the app uses.
   - The file is never opened.
9. **d10_ci**:
   - `.github/workflows/ci.yml` runs the drill on every pull request, on `ubuntu-24.04` (section B says why).
   - The nightly runs it from the matrix, where its entry is on `ubuntu-24.04`.
   - Both upload the screenshots and the drill's log as the `terminal` artifact, even when it fails.
   - `tests/run.sh` checks all of these, the runner included.
10. **d10_logic** (`tests/test_terminal.py`, run by `tests/run.sh`, offline): the drill's own logic: the pin, the
    checksum, the step report (`ok`/`FAIL` lines and the last line), and the stand-in file manager's record.

## Honesty
- The app is the real release, but the hub, the agent (`claude`) and the file manager are stand-ins.
- The drill's log names each stand-in.
- No step is skipped silently: a feature the drill cannot drive is a `FAIL` with its reason, never an `ok`.

## Out of scope
- macOS: WKWebView has no WebDriver.
- Windows.
- A video (D7).
- Changes to ade-terminal itself. If a feature cannot be reached without a change to the app, the drill reports
  `FAIL` and the builder stops and says so.
- Fixing `ct10_send_terminal_no_enter`'s flake. That is an ade-terminal story; the suite will show it.
