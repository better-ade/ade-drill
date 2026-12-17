#!/bin/bash
# The verification command for this repo: scripts parse, the matrix is valid, every listed drill exists.
cd "$(dirname "$0")/.."; rc=0
for f in drills/*.sh tests/*.sh drills/golden/*.sh drills/golden/model/*.sh drills/golden/fakes/*; do
  case "$f" in *.py|*/claude) python3 -c 'import ast, sys; ast.parse(open(sys.argv[1]).read())' "$f" ;; *) bash -n "$f" ;; esac || { echo "FAIL syntax $f"; rc=1; }
  case "$f" in drills/golden/fakes/*) [ -x "$f" ] || { echo "FAIL not executable $f"; rc=1; } ;; esac
done
for f in drills/raw/*.sh drills/raw/model/*.sh drills/raw/fakes/* drills/raw/*.py; do
  case "$f" in *.py) python3 -c 'import ast, sys; ast.parse(open(sys.argv[1]).read())' "$f" ;; *) bash -n "$f" ;; esac || { echo "FAIL syntax $f"; rc=1; }
  case "$f" in drills/raw/fakes/*|drills/raw/model/*|drills/raw/stand-ins.sh) [ -x "$f" ] || { echo "FAIL not executable $f"; rc=1; } ;; esac
done
# the raw-Ubuntu drill's own parts (story D4); the drill itself needs Docker and the network and runs in CI's raw-ubuntu job
python3 tests/test_raw.py 2>&1 | tail -4 | grep -q '^OK' || { echo "FAIL tests/test_raw.py"; python3 tests/test_raw.py 2>&1 | tail -20; rc=1; }
grep -q 'drills/raw-ubuntu.sh' .github/workflows/ci.yml && grep -q 'raw-${{ matrix.target }}' .github/workflows/ci.yml &&
  grep -q "matrix.name == 'raw-ubuntu'" .github/workflows/nightly.yml && grep -q 'RAW_TARGET' .github/workflows/nightly.yml ||
  { echo "FAIL CI does not run the raw-ubuntu drill on pull requests and nightly, or does not upload its report"; rc=1; }
grep -q "github.event_name != 'pull_request' && github.repository == 'better-ade/ade-drill'" .github/workflows/ci.yml &&
  grep -q '::add-mask::' .github/workflows/ci.yml || { echo "FAIL ci.yml gives the real-bot secrets to more than push in better-ade/ade-drill, or does not mask them"; rc=1; }
# the raw-Ubuntu drill's recording mode (story D4): its logic, and CI records the desktop job only, where no real bot is
python3 tests/test_video.py 2>&1 | tail -4 | grep -q '^OK' || { echo "FAIL tests/test_video.py"; python3 tests/test_video.py 2>&1 | tail -20; rc=1; }
grep -q 'target: desktop, ade: main, record: "1"' .github/workflows/ci.yml && grep -q 'RAW_RECORD: ${{ matrix.record }}' .github/workflows/ci.yml &&
  grep -q 'name: ade-d4-video' .github/workflows/ci.yml && ! grep -q 'target: server.*record' .github/workflows/ci.yml ||
  { echo "FAIL CI does not record the desktop job (and only it) or does not upload the video"; rc=1; }
# the ade ui tour video (story D5): its parts parse, its logic passes, and CI runs it by hand only (a dispatch)
for f in drills/ui-tour/*.py drills/ui-tour/model/*.sh drills/ui-tour/fakes/* drills/ui-tour/fixture/api/tests/run.sh; do
  case "$f" in *.py) python3 -c 'import ast, sys; ast.parse(open(sys.argv[1]).read())' "$f" ;; *) bash -n "$f" ;; esac || { echo "FAIL syntax $f"; rc=1; }
  case "$f" in *.py) ;; *) [ -x "$f" ] || { echo "FAIL not executable $f"; rc=1; } ;; esac
done
! command -v node > /dev/null || node --check drills/ui-tour/shot.cjs || { echo "FAIL syntax drills/ui-tour/shot.cjs"; rc=1; }
python3 tests/test_ui_tour.py 2>&1 | tail -4 | grep -q '^OK' || { echo "FAIL tests/test_ui_tour.py"; python3 tests/test_ui_tour.py 2>&1 | tail -20; rc=1; }
grep -q 'bash drills/ui-tour.sh' .github/workflows/ci.yml && grep -q 'name: ade-ui-tour' .github/workflows/ci.yml &&
  grep -q "if: github.event_name == 'workflow_dispatch'" .github/workflows/ci.yml ||
  { echo "FAIL CI does not run the ui-tour drill by hand only, or does not upload its video"; rc=1; }
# the golden-path drill's own parts (story D3); the drill itself needs the network and runs in CI's golden job
python3 tests/test_golden.py 2>&1 | tail -4 | grep -q '^OK' || { echo "FAIL tests/test_golden.py"; python3 tests/test_golden.py 2>&1 | tail -20; rc=1; }
grep -q 'drills/golden.sh' .github/workflows/ci.yml && grep -q 'upload-artifact@' .github/workflows/ci.yml && grep -q 'ade-cli-release' .github/workflows/nightly.yml ||
  { echo "FAIL CI does not run the golden drill, upload its report, or take the release dispatch"; rc=1; }
# the terminal drill (story D10): its parts parse and its logic passes offline (d10_logic); the drill itself needs
# Linux, Xvfb and the network, and CI runs it on every pull request and nightly
for f in drills/terminal/*.py drills/terminal/*.sh drills/terminal/bin/*; do
  case "$f" in *.py|*/claude) python3 -c 'import ast, sys; ast.parse(open(sys.argv[1]).read())' "$f" ;; *) bash -n "$f" ;; esac || { echo "FAIL syntax $f"; rc=1; }
  case "$f" in drills/terminal/bin/*) [ -x "$f" ] || { echo "FAIL not executable $f"; rc=1; } ;; esac
done
python3 tests/test_terminal.py 2>&1 | tail -4 | grep -q '^OK' || { echo "FAIL tests/test_terminal.py"; python3 tests/test_terminal.py 2>&1 | tail -20; rc=1; }
# d10_ci: ci.yml runs the drill on every pull request, the nightly runs it from the matrix, and both upload its
# screenshots and log as the `terminal` artifact even when it fails
python3 - <<'PY' || rc=1
import re, sys
bad = []
def job(text, name):
    m = re.search(r"(?ms)^  %s:\n(.*?)(?=^  [\w-]+:\n|\Z)" % re.escape(name), text)
    return m.group(1) if m else ""
def uploads(block, cond):
    for step in re.split(r"(?m)^      - ", block):
        if "upload-artifact@" in step and re.search(r"(?m)^\s+name: terminal$", step) and re.search(r"(?m)^\s+if: %s$" % re.escape(cond), step):
            return re.search(r"(?m)^\s+path: \$\{\{ runner\.temp \}\}/terminal$", step) is not None
    return False
ci = open(".github/workflows/ci.yml").read(); t = job(ci, "terminal")
if not t: bad.append("ci.yml has no terminal job")
if not re.search(r"(?m)^    runs-on: ubuntu-24\.04\s*(#.*)?$", t): bad.append("ci.yml's terminal job does not run on ubuntu-24.04")
if not re.search(r"(?m)^  pull_request:", ci): bad.append("ci.yml does not run on pull requests")
if re.search(r"(?m)^    if: ", t): bad.append("ci.yml's terminal job is limited by an if:, so it does not run on every pull request")
if "bash drills/terminal/ci-tools.sh" not in t or "bash drills/terminal.sh" not in t: bad.append("ci.yml's terminal job does not set up and run drills/terminal.sh")
if "TERMINAL_OUT: ${{ runner.temp }}/terminal" not in t: bad.append("ci.yml's terminal job does not write to runner.temp/terminal")
if not uploads(t, "always()"): bad.append("ci.yml does not upload runner.temp/terminal as the terminal artifact even when it fails")
m = re.search(r"(?m)^\s+timeout-minutes: (\d+)$", t)
if not m or int(m.group(1)) > 30: bad.append("ci.yml's terminal job has no timeout of at most 30 minutes")
n = open(".github/workflows/nightly.yml").read(); d = job(n, "drill")
if "bash drills/run.sh ${{ matrix.name }}" not in d or "TERMINAL_OUT: ${{ runner.temp }}/terminal" not in d: bad.append("the nightly does not run the drill from the matrix with TERMINAL_OUT")
if not uploads(d, "always() && matrix.name == 'terminal'"): bad.append("the nightly does not upload runner.temp/terminal as the terminal artifact even when it fails")
print("\n".join("FAIL " + b for b in bad)) if bad else None
sys.exit(1 if bad else 0)
PY
# the update drill (story D12): its parts parse and its logic passes offline; the drill itself needs the network (and on
# Linux sudo for the .deb), and CI runs it on Ubuntu and macOS on every pull request and nightly
for f in drills/update/*.py drills/update.sh; do
  case "$f" in *.py) python3 -c 'import ast, sys; ast.parse(open(sys.argv[1]).read())' "$f" ;; *) bash -n "$f" ;; esac || { echo "FAIL syntax $f"; rc=1; }
done
python3 tests/test_update.py 2>&1 | tail -4 | grep -q '^OK' || { echo "FAIL tests/test_update.py"; python3 tests/test_update.py 2>&1 | tail -20; rc=1; }
# update_in_nightly: the matrix lists the drill on ubuntu-latest and macos-latest, ci.yml runs it on every pull request
# on both, and ci.yml and the nightly upload its screens and log as update-<os> even when it fails
python3 - <<'PY' || rc=1
import json, re, sys
bad = []
def job(text, name):
    m = re.search(r"(?ms)^  %s:\n(.*?)(?=^  [\w-]+:\n|\Z)" % re.escape(name), text)
    return m.group(1) if m else ""
def uploads(block, cond):
    for step in re.split(r"(?m)^      - ", block):
        if "upload-artifact@" in step and re.search(r"(?m)^\s+name: update-\$\{\{ matrix\.os \}\}$", step) and re.search(r"(?m)^\s+if: %s$" % re.escape(cond), step):
            return re.search(r"(?m)^\s+path: \$\{\{ runner\.temp \}\}/update$", step) is not None
    return False
m = json.load(open("drills/matrix.json"))
for os_ in ("ubuntu-latest", "macos-latest"):
    if {"name": "update", "os": os_} not in m["drills"]: bad.append(f"the matrix has no update drill on {os_}")
ci = open(".github/workflows/ci.yml").read(); t = job(ci, "update")
if not t: bad.append("ci.yml has no update job")
if re.search(r"(?m)^    if: ", t): bad.append("ci.yml's update job is limited by an if:, so it does not run on every pull request")
if not re.search(r"(?m)^\s+os: \[ubuntu-latest, macos-latest\]$", t) or not re.search(r"(?m)^    runs-on: \$\{\{ matrix\.os \}\}$", t):
    bad.append("ci.yml's update job does not run on both ubuntu-latest and macos-latest")
if not re.search(r"(?m)^\s+fail-fast: false$", t): bad.append("ci.yml's update job stops one runner when the other fails")
if "run: bash drills/update.sh" not in t or "UPDATE_OUT: ${{ runner.temp }}/update" not in t: bad.append("ci.yml's update job does not run drills/update.sh into runner.temp/update")
if not uploads(t, "always()"): bad.append("ci.yml does not upload runner.temp/update as update-<os> even when it fails")
mt = re.search(r"(?m)^    timeout-minutes: (\d+)$", t)
if not mt or int(mt.group(1)) > 30: bad.append("ci.yml's update job has no timeout of at most 30 minutes")
d = job(open(".github/workflows/nightly.yml").read(), "drill")
if "bash drills/run.sh ${{ matrix.name }}" not in d or "UPDATE_OUT: ${{ runner.temp }}/update" not in d: bad.append("the nightly does not run the drill from the matrix with UPDATE_OUT")
if not uploads(d, "always() && matrix.name == 'update'"): bad.append("the nightly does not upload runner.temp/update as update-<os> even when it fails")
print("\n".join("FAIL " + b for b in bad)) if bad else None
sys.exit(1 if bad else 0)
PY
# the computer-update drill (story D13): its parts and fakes parse, and its logic passes offline against a fake docker
# (computer_update_*); the drill itself needs Docker and the network, and CI runs it on every pull request and nightly
for f in drills/computer-update/*.py tests/fakes/computer-update/* tests/fakes/computer-update/inside/*; do
  [ -f "$f" ] || continue
  case "$f" in *.py|*/docker|*/inside/ade) python3 -c 'import ast, sys; ast.parse(open(sys.argv[1]).read())' "$f" ;; *) bash -n "$f" ;; esac || { echo "FAIL syntax $f"; rc=1; }
  case "$f" in tests/fakes/*) [ -x "$f" ] || { echo "FAIL not executable $f"; rc=1; } ;; esac
done
python3 tests/test_computer_update.py 2>&1 | tail -4 | grep -q '^OK' || { echo "FAIL tests/test_computer_update.py"; python3 tests/test_computer_update.py 2>&1 | tail -20; rc=1; }
# d13_ci: ci.yml runs the drill and the ade-computer suite on every pull request (the suite as the matrix gives it), the
# nightly runs the drill from the matrix, and both upload the drill's log as the `computer-update` artifact even when it fails
python3 - <<'PY' || rc=1
import json, re, sys
bad = []
def job(text, name):
    m = re.search(r"(?ms)^  %s:\n(.*?)(?=^  [\w-]+:\n|\Z)" % re.escape(name), text)
    return m.group(1) if m else ""
def uploads(block, cond):
    for step in re.split(r"(?m)^      - ", block):
        if "upload-artifact@" in step and re.search(r"(?m)^\s+name: computer-update$", step) and re.search(r"(?m)^\s+if: %s$" % re.escape(cond), step):
            return re.search(r"(?m)^\s+path: \$\{\{ runner\.temp \}\}/computer-update$", step) is not None
    return False
def every_pr(t, name):
    if not t: bad.append(f"ci.yml has no {name} job"); return
    if not re.search(r"(?m)^    runs-on: ubuntu-24\.04\s*(#.*)?$", t): bad.append(f"ci.yml's {name} job does not run on ubuntu-24.04")
    if re.search(r"(?m)^    if: ", t): bad.append(f"ci.yml's {name} job is limited by an if:, so it does not run on every pull request")
suite = next((s for s in json.load(open("drills/matrix.json"))["suites"] if s.get("repo") == "ade-computer"), {})
ci = open(".github/workflows/ci.yml").read(); t = job(ci, "computer-update"); s = job(ci, "computer-suite")
every_pr(t, "computer-update"); every_pr(s, "computer-suite")
if suite.get("setup", "-") not in t or "bash drills/computer-update.sh" not in t: bad.append("ci.yml's computer-update job does not free the disk as the suite does and run drills/computer-update.sh")
if "COMPUTER_UPDATE_OUT: ${{ runner.temp }}/computer-update" not in t: bad.append("ci.yml's computer-update job does not write to runner.temp/computer-update")
if not uploads(t, "always()"): bad.append("ci.yml does not upload runner.temp/computer-update as the computer-update artifact even when it fails")
m = re.search(r"(?m)^\s+timeout-minutes: (\d+)$", t)
if not m or int(m.group(1)) > 30: bad.append("ci.yml's computer-update job has no timeout of at most 30 minutes")
if not re.search(r'(?m)^\s+with: \{ repository: "?better-ade/ade-computer"?, fetch-depth: 0 \}$', s): bad.append("ci.yml's computer-suite job does not check out better-ade/ade-computer at main with its history")
if f"run: {suite.get('setup', '-')}\n" not in s or f"run: {suite.get('command', '-')}\n" not in s: bad.append("ci.yml's computer-suite job does not run the matrix's ade-computer setup and command")
n = open(".github/workflows/nightly.yml").read(); d = job(n, "drill")
if "COMPUTER_UPDATE_OUT: ${{ runner.temp }}/computer-update" not in d: bad.append("the nightly does not run the drill with COMPUTER_UPDATE_OUT")
if not uploads(d, "always() && matrix.name == 'computer-update'"): bad.append("the nightly does not upload runner.temp/computer-update as the computer-update artifact even when it fails")
print("\n".join("FAIL " + b for b in bad)) if bad else None
sys.exit(1 if bad else 0)
PY
python3 - <<'PY' || rc=1
import json, os, sys
m = json.load(open("drills/matrix.json")); bad = []
# computer_suite_nightly (story D13): ade-computer at main on ubuntu-24.04, its verification command with the image tests
# on, as its own CI runs it, after freeing the runner's disk as that CI does (the image outgrew a stock runner's disk)
disk = "sudo rm -rf /usr/share/dotnet /usr/local/lib/android /opt/ghc /opt/hostedtoolcache/CodeQL && df -h /"
want = {"repo": "ade-computer", "os": "ubuntu-24.04", "command": "ADE_COMPUTER_IMAGE_TESTS=1 bash tests/run.sh", "setup": disk}
if want not in m["suites"]: bad.append(f"computer_suite_nightly: no ade-computer suite as story D13 gives it: {want}")
if {"name": "computer-update", "os": "ubuntu-24.04", "setup": disk} not in m["drills"]: bad.append("no computer-update drill on ubuntu-24.04 that frees the disk first")
# d10_suite: ade-terminal's typecheck and unit tests at main, on Node 20 as its own CI, with the shells its tests run
want = {"repo": "ade-terminal", "os": "ubuntu-latest", "command": "npm ci && npx tsc --noEmit && npm test",
        "setup": "sudo apt-get update && sudo apt-get install -y --no-install-recommends fish zsh && sudo n 20 && node --version"}
if want not in m["suites"]: bad.append(f"no ade-terminal suite as story D10 gives it: {want}")
# the v0.38.0 AppImage aborts on Ubuntu 26.04 (ubuntu-latest), so the terminal drill runs on 24.04 until ade-terminal fixes it
if {"name": "terminal", "os": "ubuntu-24.04", "setup": "bash drills/terminal/ci-tools.sh"} not in m["drills"]: bad.append("no terminal drill on ubuntu-24.04 with its ci-tools setup")
for s in m["suites"]:
    for k in ("repo", "os", "command"):
        if not s.get(k): bad.append(f"suite missing {k}: {s}")
    if s.get("os") not in ("ubuntu-latest", "ubuntu-24.04", "macos-latest"): bad.append(f"unknown os: {s}")
for d in m["drills"]:
    if not os.path.isfile(f"drills/{d['name']}.sh"): bad.append(f"no drills/{d['name']}.sh")
    if d.get("os") not in ("ubuntu-latest", "ubuntu-24.04", "macos-latest"): bad.append(f"unknown os: {d}")
    if d["name"] == "raw-ubuntu" and (d.get("target") not in ("server", "desktop") or d.get("os") != "ubuntu-latest"): bad.append(f"raw-ubuntu needs a target (server or desktop) on ubuntu-latest: {d}")
raw = {(d.get("target"), d.get("ade", "")) for d in m["drills"] if d["name"] == "raw-ubuntu"}
if raw != {(t, a) for t in ("server", "desktop") for a in ("", "main")}: bad.append(f"raw-ubuntu must run server and desktop, on the release and on main: {sorted(raw)}")
print("\n".join("FAIL " + b for b in bad)) if bad else None
sys.exit(1 if bad else 0)
PY
# failing_drill_shows_its_end (story D15): drills/run.sh on a stand-in drill that prints 60 lines and fails shows FAIL
# and exactly the drill's last 40 lines, so the nightly's log says why
t="$(mktemp -d)"; cp drills/run.sh "$t/"
printf '#!/bin/bash\nfor i in $(seq 60); do echo "line $i"; done\nexit 1\n' > "$t/stand-in.sh"
got="$(bash "$t/run.sh" stand-in)"; code=$?
want="$(echo "FAIL  stand-in"; for i in $(seq 21 60); do echo "line $i"; done)"
[ "$code" != 0 ] && [ "$got" = "$want" ] || { echo "FAIL failing_drill_shows_its_end: drills/run.sh does not show FAIL and a failing drill's last 40 lines"; rc=1; }
rm -rf "$t"
# ci_cancels_superseded_pr_runs (story D15): one ci.yml run per ref; a pull request's newer push cancels its older run,
# and a run on main (or a dispatch) is never cancelled
want='concurrency: { group: "ci-${{ github.ref }}", cancel-in-progress: "${{ github.event_name == '"'pull_request'"' }}" }'
grep -qxF "$want" .github/workflows/ci.yml ||
  { echo "FAIL ci_cancels_superseded_pr_runs: ci.yml has no concurrency group per ref that cancels only a pull request's older run"; rc=1; }
[ $rc = 0 ] && echo ok; exit $rc
