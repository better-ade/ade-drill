#!/usr/bin/env python3
"""The terminal drill's driver (story D10), run by drills/terminal.sh. It checks the release, sets up the stand-ins, then
drives the released app the way a person does: clicks and keys in its webview through W3C WebDriver (tauri-driver and
WebKitWebDriver), and xdotool for the GTK file chooser, which is not part of the webview. It reads the page only to see
what a person would see. One report line per feature (drill.Report), `ok` last only when all pass."""
import argparse, base64, json, os, platform, shutil, signal, socket, subprocess, sys, time, traceback, urllib.error, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import drill, filemanager  # noqa: E402

ELEM = "element-6066-11e4-a52e-4f735466cecf"
CTRL, SHIFT, ALT, ENTER = "", "", "", ""
THOUGHT = "ade-drill D10 thought: kept across pop out and dock"
PDF = os.path.join(HERE, "fixture", "drill-notes.pdf")


class Log:
    def __init__(self, path): self.f = open(path, "a")
    def __call__(self, msg, report=False):
        line = msg if report else "  " + msg
        print(line, flush=True); self.f.write(line + "\n"); self.f.flush()


class Stop(Exception):
    """a step cannot go on, and why"""


def wait(fn, what, timeout=30, every=0.25):
    """fn's first true value, tried until timeout; a W3C error answer is tried again, a drop (WDGone) goes up at once"""
    end = time.time() + timeout; last = None
    while time.time() < end:
        try:
            v = fn()
            if v: return v
        except WDGone: raise
        except WDError as e: last = e
        time.sleep(every)
    raise Stop(f"{what} (waited {timeout}s{', last error: ' + str(last) if last else ''})")


# -- the release -----------------------------------------------------------------------------------------------------

def download(url, dest=None):
    """the bytes at url (or written to dest), or None when the release has no such file"""
    try:
        with urllib.request.urlopen(url, timeout=300) as r:
            if dest is None: return r.read()
            with open(dest, "wb") as f: shutil.copyfileobj(r, f, 1 << 20)
            return dest
    except urllib.error.HTTPError as e:
        if e.code == 404: return None
        raise drill.Refused(f"could not download {url}: HTTP {e.code}")
    except urllib.error.URLError as e:
        if isinstance(e.reason, FileNotFoundError): return None
        raise drill.Refused(f"could not download {url}: {e.reason}")


def release(args, log):
    """the AppImage for this machine, once it passes the release's SHA256SUMS: (name, path, sha256)"""
    name = drill.asset_name(args.ref, platform.machine())
    base = f"{args.org}/ade-terminal/releases/download/{args.ref}"
    log(f"release: ade-terminal {args.ref}, {name}, from {base}")
    sums = download(base + "/SHA256SUMS")
    app = os.path.join(args.work, name)
    if os.environ.get("TERMINAL_APPIMAGE"):   # a copy already on disk; it must still match the release's SHA256SUMS
        shutil.copyfile(os.environ["TERMINAL_APPIMAGE"], app); log(f"release: the AppImage from TERMINAL_APPIMAGE, checked like a download")
    elif sums is not None and download(f"{base}/{name}", app) is None:
        raise drill.Refused(f"the release has no {name}")
    return name, app, drill.check_sum(app, name, None if sums is None else sums.decode("utf-8", "replace"))


def extract(app, work):
    """the AppImage's AppRun, unpacked (containers and CI runners have no FUSE to mount it)"""
    os.chmod(app, 0o755)
    try: ex = subprocess.run([app, "--appimage-extract"], cwd=work, capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.TimeoutExpired) as e: raise Stop(f"the AppImage did not run to extract itself: {e}")
    root = os.path.join(work, "squashfs-root")
    for f in ("AppRun", "usr/bin/better-terminal", "usr/bin/ade-hook"):
        if not os.path.exists(os.path.join(root, f)):
            raise Stop(f"the AppImage did not extract to {f} (exit {ex.returncode}: {ex.stderr.strip()[-300:]})")
    return os.path.join(root, "AppRun")


# -- the stand-ins and the tools -------------------------------------------------------------------------------------

def tools():
    need = {t: shutil.which(t) for t in ("Xvfb", "tauri-driver", "xdotool")}
    need["WebKitWebDriver"] = shutil.which("WebKitWebDriver") or ("/usr/bin/WebKitWebDriver" if os.path.exists("/usr/bin/WebKitWebDriver") else None)
    missing = [t for t, p in need.items() if not p]
    if not os.environ.get("DBUS_SESSION_BUS_ADDRESS"): missing.append("a session bus (dbus-run-session)")
    if missing: raise Stop("missing " + ", ".join(missing) + " (drills/terminal/ci-tools.sh installs them)")
    return need


def free_display():
    for n in range(99, 140):
        if not os.path.exists(f"/tmp/.X11-unix/X{n}") and not os.path.exists(f"/tmp/.X{n}-lock"): return n
    raise Stop("no free X display between :99 and :139")


def free_port():
    with socket.socket() as s: s.bind(("127.0.0.1", 0)); return s.getsockname()[1]


def listening(port):
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


class Procs:
    def __init__(self): self.ps = []
    def start(self, name, cmd, env, out, **kw):
        p = subprocess.Popen(cmd, env=env, stdout=out, stderr=subprocess.STDOUT, start_new_session=True, **kw)
        self.ps.append((name, p)); return p
    def stop(self):
        """SIGTERM to every process group it started, its leader running or not; after the wait, SIGKILL to every group,
        so whatever ignored SIGTERM ends too. A group already gone is skipped."""
        for _, p in reversed(self.ps):
            try: os.killpg(p.pid, signal.SIGTERM)
            except OSError: pass
        for _, p in reversed(self.ps):
            try: p.wait(5)
            except subprocess.TimeoutExpired: pass
        for _, p in reversed(self.ps):
            try: os.killpg(p.pid, signal.SIGKILL)
            except OSError: pass


# -- W3C WebDriver, by hand (no Selenium) ----------------------------------------------------------------------------

class WDError(Exception): pass


class WDGone(WDError):
    """tauri-driver gave no answer at all: the connection was refused, reset or closed, or no answer came in time"""


class WD:
    def __init__(self, port): self.url = f"http://127.0.0.1:{port}"; self.sid = None

    def req(self, method, path, body=None, timeout=60):
        data = json.dumps(body if body is not None else {}).encode() if method == "POST" else None
        r = urllib.request.Request(self.url + path, data=data, method=method, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(r, timeout=timeout) as resp: return json.load(resp).get("value")
        except urllib.error.HTTPError as e:
            try: v = json.load(e).get("value") or {}
            except ValueError: v = {}
            raise WDError(f"{v.get('error', e.code)}: {str(v.get('message', ''))[:300]}")
        except (urllib.error.URLError, OSError) as e:
            raise WDGone(f"no answer from tauri-driver: {e}")

    def s(self, method, path, body=None, timeout=60): return self.req(method, f"/session/{self.sid}{path}", body, timeout)

    def start(self, app, timeout=120):
        v = self.req("POST", "/session", {"capabilities": {"alwaysMatch": {"tauri:options": {"application": app}}}}, timeout)
        self.sid = v["sessionId"]

    def quit(self):
        if self.sid:
            try: self.req("DELETE", f"/session/{self.sid}", timeout=20)
            except WDError: pass

    def js(self, script, *args): return self.s("POST", "/execute/sync", {"script": script, "args": list(args)})
    def click(self, el): self.s("POST", f"/element/{el[ELEM]}/click")
    def send(self, el, text): self.s("POST", f"/element/{el[ELEM]}/value", {"text": text})

    def keys(self, *chord):
        """press the keys together (a shortcut), then let go"""
        acts = [{"type": "keyDown", "value": k} for k in chord] + [{"type": "keyUp", "value": k} for k in reversed(chord)]
        self.s("POST", "/actions", {"actions": [{"type": "key", "id": "keyboard", "actions": acts}]})
        self.s("DELETE", "/actions")

    def type(self, text):
        """type into whatever has the focus, a key at a time"""
        acts = [a for ch in text for a in ({"type": "keyDown", "value": ch}, {"type": "keyUp", "value": ch})]
        self.s("POST", "/actions", {"actions": [{"type": "key", "id": "keyboard", "actions": acts}]})

    def shot(self, path):
        try: open(path, "wb").write(base64.b64decode(self.s("GET", "/screenshot", timeout=30)))
        except (WDError, ValueError, TypeError): pass


# The page, read the way a person reads the screen: what is shown, by its accessible name.
SHOWN = "const shown = (e) => !!e && e.getClientRects().length > 0 && getComputedStyle(e).visibility !== 'hidden';"
NAME = "const name = (e) => (e.getAttribute('aria-label') || e.textContent || '').trim();"


def button(wd, label, within=None):
    """the shown button named label (its aria-label, or its text), inside the element within"""
    return wd.js(SHOWN + NAME + "const root = arguments[1] || document;"
                 "return [...root.querySelectorAll('button,[role=button]')].find(b => shown(b) && name(b) === arguments[0]) || null;",
                 label, within)


def one(wd, css, within=None):
    return wd.js(SHOWN + "const root = arguments[1] || document;"
                 "return [...root.querySelectorAll(arguments[0])].find(shown) || null;", css, within)


def terminal(wd):
    """the terminal a person would click: the shown one in the active tab"""
    return one(wd, ".xterm-screen")


# -- the steps -------------------------------------------------------------------------------------------------------

class Drive:
    def __init__(self, wd, log, out, home, hub, fm_log, env, app_root):
        self.wd, self.log, self.out, self.home, self.hub, self.fm_log, self.env = wd, log, out, home, hub, fm_log, env
        self.app_root = app_root; self.n = 0

    def shot(self, what):
        self.n += 1; path = os.path.join(self.out, f"{self.n:02d}-{what}.png"); self.wd.shot(path)
        self.log(f"screenshot {os.path.basename(path)}")

    def start(self):
        wait(lambda: terminal(self.wd), "the first terminal to show", 90)
        self.shot("started")
        welcome = one(self.wd, "[role=dialog][aria-label=Welcome]")
        if welcome:
            self.wd.click(button(self.wd, "Not now", welcome) or wait(lambda: button(self.wd, "Not now"), "Welcome's Not now", 5))
            wait(lambda: not one(self.wd, "[role=dialog][aria-label=Welcome]"), "the Welcome dialog to close", 10)
            self.log("closed the first-run Welcome with Not now")
        self.in_terminal(f"cd ~/hub && clear")
        time.sleep(4)   # the pane's folder is read every 3 s
        self.shot("in-the-hub")

    def in_terminal(self, line):
        self.wd.click(wait(lambda: terminal(self.wd), "a terminal to type in", 20))
        # the click moves the focus to the terminal's input; keys sent before it lands go to what had the focus
        wait(lambda: self.wd.js("const a = document.activeElement; return !!a && a.classList.contains('xterm-helper-textarea');"),
             "the terminal to take the focus", 5)
        self.wd.type(line + ENTER)
        self.log(f"typed in the terminal: {line}")

    def pad(self):
        """the docked Thoughts pad's text box, opened with its shortcut if it is closed"""
        box = lambda: one(self.wd, "[data-scratchpad] textarea")
        if not box() or self.popped():
            if not self.popped(): self.wd.keys(CTRL, SHIFT, "j")
        return wait(lambda: not self.popped() and box(), "the docked Thoughts pad", 10)

    def popped(self):
        return self.wd.js("return [...document.querySelectorAll('[role=dialog][aria-labelledby]')].find(d => {"
                          " const t = document.getElementById(d.getAttribute('aria-labelledby'));"
                          " return t && t.textContent.trim() === 'Thoughts'; }) || null;")

    def thoughts_popout(self):
        box = self.pad()
        self.wd.click(box); self.wd.send(box, THOUGHT)
        self.shot("thoughts-typed")
        pad = one(self.wd, "[data-scratchpad]")
        self.wd.click(wait(lambda: button(self.wd, "Pop out", pad), "the pad's Pop out button", 10))
        dialog = wait(self.popped, "the Thoughts pad to pop out", 10)
        text = wait(lambda: self.wd.js("const t = arguments[0].querySelector('textarea'); return t ? t.value : null;", dialog),
                    "a text box in the popped-out Thoughts", 10)
        if THOUGHT not in text: raise Stop(f"the popped-out pad lost the text: {text!r}")
        self.shot("thoughts-popped-out")
        dock = wait(lambda: button(self.wd, "Dock", dialog), "the Dock button", 10)
        self.wd.click(dock)
        wait(lambda: not self.popped(), "the Thoughts pad to dock", 10)
        docked = wait(lambda: one(self.wd, "[data-scratchpad] textarea"), "the docked pad's text box", 10)
        text = self.wd.js("return arguments[0].value;", docked)
        if THOUGHT not in text: raise Stop(f"the docked pad lost the text: {text!r}")
        self.shot("thoughts-docked")
        return "popped out over the window and docked back; the text was kept both ways"

    def attach_pdf(self):
        self.pad()
        pad = one(self.wd, "[data-scratchpad]")
        self.wd.click(wait(lambda: button(self.wd, "Attach a PDF or image", pad), "the pad's Attach a PDF or image button", 10))
        self.log("clicked Attach a PDF or image; the GTK file chooser opens outside the webview, so xdotool types its path")
        found = subprocess.run(["xdotool", "search", "--sync", "--onlyvisible", "--name", "Attach a PDF or image"],
                               capture_output=True, text=True, timeout=30, env=self.env)
        win = (found.stdout.split() or [None])[0]
        if not win: raise Stop(f"no file chooser window titled 'Attach a PDF or image' ({found.stderr.strip()})")
        for cmd in (["windowfocus", "--sync", win], ["key", "--clearmodifiers", "ctrl+l"], ["type", "--delay", "30", PDF],
                    ["key", "Return"]):
            subprocess.run(["xdotool", *cmd], capture_output=True, timeout=30, env=self.env); time.sleep(0.5)
        self.log(f"chose {PDF} in the file chooser")
        chip = wait(lambda: one(self.wd, '[data-attachment="pdf"]'), "the PDF's attachment to show in the pad", 20)
        label = " ".join((self.wd.js("return arguments[0].textContent;", chip) or "").split())
        self.shot("pdf-attached")
        copies = [f for f in os.listdir(os.path.join(self.home, ".ade", "attachments")) if f.endswith(os.path.basename(PDF))] \
            if os.path.isdir(os.path.join(self.home, ".ade", "attachments")) else []
        return f"{os.path.basename(PDF)} attached in the Scratchpad, shown as {label!r}" + (f", copied to ~/.ade/attachments/{copies[0]}" if copies else "")

    def fm(self):
        return open(self.fm_log).read() if os.path.exists(self.fm_log) else ""

    def opens_are_seen(self):
        """that an open would reach the stand-in default app: the release's own xdg-open, on the PATH its AppRun gives
        the app, opens a probe file; the recorder must see it, or "nothing was opened" would prove nothing"""
        probe = os.path.join(self.home, "open-probe.txt")
        with open(probe, "w") as f: f.write("the drill's check that opens are seen\n")
        own = os.path.join(self.app_root, "usr", "bin", "xdg-open")
        env = dict(self.env, PATH=os.path.join(self.app_root, "usr", "bin") + os.pathsep + self.env["PATH"])
        r = subprocess.run([own, probe], env=env, capture_output=True, text=True, timeout=30)
        wait(lambda: any(probe in o for o in filemanager.opened(self.fm())),
             f"the release's xdg-open to reach the stand-in default app (exit {r.returncode}: {r.stderr.strip()[-200:]})", 10)
        self.log(f"the release's own xdg-open reached the stand-in default app with {probe}, so an open would be seen")
        return len(filemanager.opened(self.fm()))

    def reveal(self):
        target = os.path.join(self.hub, "notes", "plan.md")
        seen = self.opens_are_seen()
        self.wd.keys(CTRL, ALT, SHIFT, "b")
        field = wait(lambda: one(self.wd, 'input[placeholder^="/path/to/any/file"]'), "the Preview's path field", 10)
        self.wd.click(field); self.wd.send(field, target + ENTER)
        self.log(f"opened {target} in the Preview")
        reveal = wait(lambda: button(self.wd, "Open Containing Folder", one(self.wd, "[aria-label=Preview]")),
                      "the Preview's Open Containing Folder button", 15)
        self.shot("preview")
        self.wd.click(reveal)
        wait(lambda: target in filemanager.shown(self.fm()), "the stand-in file manager to be asked to show the file", 15)
        time.sleep(2)   # an open would come after the reveal
        self.shot("revealed")
        opened = filemanager.opened(self.fm())[seen:]
        if opened: raise Stop("the app opened something instead of showing it: " + "; ".join(opened))
        return (f"the stand-in file manager was asked to show {target} (org.freedesktop.FileManager1 ShowItems); "
                "nothing was opened (the stand-in default app, which the release's xdg-open reaches, saw no open)")

    def agent_strip(self):
        toggle = 'aside[aria-label="Code trail"] input[type=checkbox][aria-label="Agent status"]'
        if not one(self.wd, toggle):   # the shortcut shows the folder's trail; pressed on a shown trail it would close it
            self.wd.keys(CTRL, ALT, SHIFT, "e")
        box = wait(lambda: one(self.wd, toggle), "the Code trail of the hub folder, with its Agent status toggle", 20)
        self.shot("trail-before-agent-status")
        wait(lambda: self.wd.js("return !arguments[0].disabled;", box), "the Agent status toggle to be ready", 15)
        if not self.wd.js("return arguments[0].checked;", box): self.wd.click(box)
        settings = os.path.join(self.hub, ".claude", "settings.local.json")
        wait(lambda: os.path.exists(settings), "Agent status to write the hub's .claude/settings.local.json", 10)
        self.log("turned on Agent status from the Code trail")
        self.in_terminal('"$ADE_HOOK_BIN" open --focus --name agent -- claude')
        # the strip is a row of tabs on top of the terminal (ade-terminal's story FS4; FS1 had put it at the right)
        strip = wait(lambda: one(self.wd, '.subterm-strip[role=tablist][aria-orientation=horizontal]'), "the sub-terminal strip", 20)
        wait(lambda: self.wd.js("return arguments[0].querySelectorAll('[role=tab]').length;", strip) >= 2, "two terminals in the strip", 10)
        where = self.wd.js("const s = arguments[0].getBoundingClientRect();"
                           "const t = [...document.querySelectorAll('.xterm-screen')].filter(e => e.getClientRects().length)"
                           "  .map(e => { const r = e.getBoundingClientRect(); return {top: r.top, left: r.left, right: r.right}; });"
                           "return {top: s.top, bottom: s.bottom, left: s.left, right: s.right, width: s.width, height: s.height,"
                           " terms: t};", strip)
        terms = where["terms"]
        if not (terms and where["width"] > where["height"] and where["bottom"] <= min(t["top"] for t in terms) + 1
                and where["left"] < max(t["right"] for t in terms) and where["right"] > min(t["left"] for t in terms)):
            raise Stop(f"the strip is not a row of tabs on top of the terminal: {where}")
        agent = wait(lambda: self.wd.js(
            "return [...arguments[0].querySelectorAll('[role=tab]')].map(t => {"
            " const a = t.querySelector('.subterm-agent'); return {name: t.getAttribute('aria-label'),"
            " state: a ? a.getAttribute('data-agent-state') : null}; }).find(t => t.state && t.state !== 'none') || null;", strip),
            "a pane running the stand-in claude to show the agent icon", 30)
        self.shot("sub-terminal-strip")
        return (f"a sub-terminal opened in the strip of tabs on top of the terminal (y {where['top']:.0f} to {where['bottom']:.0f}, "
                f"the terminal from y {min(t['top'] for t in terms):.0f}); {agent['name']!r} shows the agent icon "
                f"(data-agent-state={agent['state']})")

    def hub_projects(self):
        trail = one(self.wd, 'aside[aria-label="Code trail"]')
        if not trail:
            self.wd.keys(CTRL, ALT, SHIFT, "e")
            trail = wait(lambda: one(self.wd, 'aside[aria-label="Code trail"]'), "the Code trail to open", 10)
        read = ("const g = [...arguments[0].querySelectorAll('[role=treeitem]')].find(i => i.getAttribute('aria-label') === 'Projects');"
                "if (!g) return null;"
                "return [...g.querySelectorAll('[role=treeitem]')].map(i => ({name: i.getAttribute('aria-label'),"
                " touched: !!i.querySelector('.ct-proj__touched'), sub: (i.querySelector('.ct-repo__sub') || {}).textContent || ''}));")
        rows = wait(lambda: (lambda r: r if r and {x["name"] for x in r} >= set(drill.PROJECTS) else None)(self.wd.js(read, trail)),
                    "the Code trail's Projects group to list the hub's projects " + ", ".join(drill.PROJECTS), 30)
        self.shot("hub-projects")
        return "the Code trail's Projects group lists " + ", ".join(
            f"{r['name']} ({r['sub'].strip()}{', touched' if r['touched'] else ''})" for r in rows if r["name"] in drill.PROJECTS)


# -- the run ---------------------------------------------------------------------------------------------------------

class Session:
    """one go at the app: open() starts tauri-driver on new ports and a WebDriver session on the app under it;
    close() quits the session and stops tauri-driver and what it started"""

    def __init__(self, paths, env, logs, app, log, disp):
        self.paths, self.env, self.logs, self.app, self.log, self.disp = paths, env, logs, app, log, disp
        self.procs = Procs(); self.wd = None

    def open(self):
        port, native = free_port(), free_port()
        td = self.procs.start("tauri-driver", [self.paths["tauri-driver"], "--port", str(port), "--native-port", str(native),
                                               "--native-driver", self.paths["WebKitWebDriver"]], self.env, self.logs)
        wait(lambda: listening(port) or td.poll() is not None, "tauri-driver to listen", 20)
        if td.poll() is not None: raise Stop(f"tauri-driver exited ({td.returncode}); see processes.log")
        self.wd = WD(port)
        try: self.wd.start(self.app)
        except WDGone: raise   # a drop while the session opens: run() restarts once
        except WDError as e: raise Stop(f"WebDriver could not start the app: {e}")
        self.log(f"WebDriver session {self.wd.sid}: the app is up under Xvfb :{self.disp}")
        return self.wd

    def state(self, last=20):
        """for the log when the connection is lost: processes.log's last lines, and which of the app (a process run
        from the extracted AppImage) and WebKitWebDriver are still running"""
        try:
            with open(self.logs.name, errors="replace") as f: tail = f.read().splitlines()[-last:]
        except OSError as e: tail = [f"(could not read it: {e})"]
        lines = [f"the last {len(tail)} lines of processes.log:"] + ["  " + line for line in tail]
        try: ps = subprocess.run(["ps", "-ww", "-eo", "pid=,args="], capture_output=True, text=True, timeout=10).stdout
        except (OSError, subprocess.TimeoutExpired) as e: return lines + [f"the app and WebKitWebDriver: unknown, ps did not run: {e}"]
        root = os.path.dirname(self.app) + os.sep; seen = {"the app": [], "WebKitWebDriver": []}
        for row in ps.splitlines():
            pid, _, args = row.strip().partition(" "); args = args.strip()
            if args.startswith(root) or " " + root in args: seen["the app"].append(pid)
            elif os.path.basename(args.split(" ", 1)[0]) == "WebKitWebDriver": seen["WebKitWebDriver"].append(pid)
        return lines + [f"{k}: " + (f"running (pid {', '.join(v)})" if v else "not running") for k, v in seen.items()]

    def close(self):
        if self.wd: self.wd.quit()
        self.procs.stop()


def main():
    a = argparse.ArgumentParser()
    for k in ("ref", "org", "work", "out"): a.add_argument("--" + k, required=True)
    args = a.parse_args()
    os.makedirs(args.out, exist_ok=True)
    log = Log(os.path.join(args.out, "terminal.log")); report = drill.Report(drill.FEATURES)
    log(f"terminal drill (story D10): the released ade-terminal {args.ref}, driven through WebDriver")
    procs = Procs(); fm_log = os.path.join(args.work, "filemanager.log")

    def prepare():
        """the release, the tools, the app, its home and the stand-ins, Xvfb and the file manager: what opens a new
        Session on the app, and the Drive"""
        try:
            name, appimage, sha = release(args, log)
            report.ok("release", f"ade-terminal {args.ref}, {name}, sha256 {sha} as in the release's SHA256SUMS")
        except drill.Refused as e:
            report.fail("release", str(e)); raise Stop("the release did not check out")
        paths = tools()
        app = extract(appimage, args.work)
        home = os.path.join(args.work, "home"); os.makedirs(home)
        hub = drill.make_hub(home)
        drill.default_app(home, os.path.join(HERE, "bin", "xdg-open"))
        open(fm_log, "w").close()
        run_dir = os.path.join(args.work, "run"); os.makedirs(run_dir, mode=0o700)
        disp = free_display()
        env = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_CONFIG_DIR", "WAYLAND_DISPLAY", "TERMINAL_APPIMAGE")}
        env.update(HOME=home, PATH=os.path.join(HERE, "bin") + os.pathsep + env.get("PATH", ""), DISPLAY=f":{disp}",
                   TERMINAL_FM_LOG=fm_log, XDG_RUNTIME_DIR=run_dir, SHELL="/bin/bash", NO_AT_BRIDGE="1", GDK_BACKEND="x11",
                   LANG=env.get("LANG") or "C.UTF-8", WEBKIT_DISABLE_DMABUF_RENDERER="1", LIBGL_ALWAYS_SOFTWARE="1")
        log(f"stand-in hub: {hub} (ACCESS.md, projects/{{{','.join(drill.PROJECTS)}}}/ACCESS.md naming ~/repos/<project>), not a real hub")
        log(f"stand-in claude: {os.path.join(HERE, 'bin', 'claude')}, first on the app's PATH; not Claude Code (no model, no account)")
        log(f"stand-in file manager: {os.path.join(HERE, 'filemanager.py')}, owns {filemanager.NAME} on the drill's own session bus; records, opens nothing")
        log(f"stand-in xdg-open and default app: {os.path.join(HERE, 'bin', 'xdg-open')}, on the app's PATH and the default "
            f"in ~/.config/mimeapps.list ({drill.DEFAULT_APP}) for every type; records, opens nothing")
        log(f"home for the app: {home} (a fresh one, so the app starts as on a first run)")
        logs = open(os.path.join(args.out, "processes.log"), "w")
        x = procs.start("Xvfb", [paths["Xvfb"], f":{disp}", "-screen", "0", "1440x900x24", "-nolisten", "tcp"], env, logs)
        wait(lambda: os.path.exists(f"/tmp/.X11-unix/X{disp}") or x.poll() is not None, "Xvfb to start", 15)
        if x.poll() is not None: raise Stop(f"Xvfb :{disp} exited ({x.returncode})")
        fm = procs.start("file manager", [sys.executable, os.path.join(HERE, "filemanager.py"), fm_log], env, subprocess.PIPE)
        line = fm.stdout.readline().decode().strip() if fm.stdout else ""
        if line != "ready": raise Stop(f"the stand-in file manager did not start: {line or fm.poll()}")
        return (lambda: Session(paths, env, logs, app, log, disp),
                Drive(None, log, args.out, home, hub, fm_log, env, os.path.dirname(app)))

    try: why, said = run(prepare, report, log)
    finally:
        procs.stop()
        if os.path.exists(fm_log): shutil.copyfile(fm_log, os.path.join(args.out, "filemanager.log"))
    return finish(log, report, why, said)


def run(prepare, report, log):
    """The drill after its setup, into report: prepare() gives what opens a new Session and the Drive; the session's
    start, then each feature once. When tauri-driver gives no answer (WDGone) while the session opens or during the
    start (a wait in it included), and only then, the drill restarts once: the log says what it saw, the session closes
    (tauri-driver and what it started stop), and a new one, on new ports and the same home, runs the start again. A
    second drop there ends it. Returns why the features it did not reach were not run, and the lines the output gets
    before the report."""
    why, said, s = "the drill stopped before it", [], None
    try:
        new_session, d = prepare()
        for attempt in (1, 2):
            s = new_session()
            try:
                d.wd = wd = s.open(); d.start(); break
            except WDGone as e:
                log(f"tauri-driver lost the connection at the start: {e}")
                for line in s.state(): log(line)
                s.close(); s = None
                if attempt == 2: raise Stop(f"tauri-driver lost the connection at the start twice ({e})")
                said.append(f"restarted once: tauri-driver lost the connection at the start ({e})")
                log("restarting once: a new tauri-driver on new ports, a new session on the same home")
        for feature in ("thoughts_popout", "attach_pdf", "reveal", "agent_strip", "hub_projects"):
            log(f"-- {feature}")
            try: report.ok(feature, getattr(d, feature)())
            except (Stop, WDError, subprocess.TimeoutExpired, OSError) as e:
                report.fail(feature, str(e)); d.shot(f"FAIL-{feature}")
                try: wd.keys("")   # Escape, so a dialog left open does not block the next step
                except WDError: pass
    except Stop as e:
        why = str(e)
    except Exception as e:   # a bug in the drill: it says so, and no feature passes for it
        why = f"the drill hit {type(e).__name__}: {e}"; log(traceback.format_exc())
    finally:
        if s: s.close()
    return why, said


def finish(log, report, why, said=()):
    for line in said: log(line, report=True)
    log("report:")
    for line in report.finish(why): log(line, report=True)
    return 0 if report.passed() else 1


if __name__ == "__main__":
    sys.exit(main())
