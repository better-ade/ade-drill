"""The update drill's own logic (story D12): the releases it picks, the checks it makes after `ade update`, the person's
terminal it runs ade in, and the step report. No ade and no network: tests/test_update.py runs it offline."""
import errno, fcntl, hashlib, os, plistlib, pty, re, select, signal, struct, termios, time

# The features the drill reports, in order: its steps (the release list, the previous releases installed, the person's
# state, the update itself), then one per story D12 acceptance criterion the drill checks.
FEATURES = ["releases", "previous", "state", "update", "update_ade_to_newest", "update_terminal",
            "update_keeps_hub_and_project", "update_no_wizard", "update_rollback"]
# what ade's agent_context reads (ade 0.2.24, line 3000): any of them set and ade acts as in an agent session
AGENT_VARS = ["CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SESSION_ID", "CLAUDE_PID", "CLAUDE_CODE_CHILD_SESSION",
              "CLAUDE_CODE_EXECPATH"]
# what a person's terminal passes on; everything else (agent variables, CI, tokens, colour switches) stays out
KEEP = ["LANG", "LC_ALL", "LC_CTYPE", "USER", "LOGNAME", "SHELL", "TMPDIR"]
# the set-up wizard (A60) and the guide: the wizard's bar, a step's heading, the guide's offer, the ADE Computer welcome
WIZARD_MARKS = ["ADE set-up", "Set up now?", "Welcome to your ADE Computer"]
WIZARD_STEP = re.compile(r"\bStep \d+ of \d+\b")
ANSI = re.compile(r"\x1b(\[[0-9;?]*[ -/]*[@-~]|\][^\x07\x1b]*(\x07|\x1b\\)|[@-Z\\-_])")
RANK = {"OK": 0, "WARN": 1, "MISSING": 2, "FAIL": 3}
TOOL_STATE = {"installed": "OK", "out of date": "WARN", "missing": "MISSING"}


class Refused(Exception):
    """the drill cannot go on, and why"""


# -- the releases ------------------------------------------------------------------------------------------------------

def version(tag):
    m = re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)", tag) if isinstance(tag, str) else None
    return tuple(int(x) for x in m.groups()) if m else None


def pick_releases(releases):
    """(newest, previous) as X.Y.Z from GitHub's release list: published releases only (no draft, no pre-release),
    tags vX.Y.Z, compared as numbers. Refused when there are not two, or when the two are the same version."""
    if not isinstance(releases, list):
        raise Refused(f"the release list is not a list: {str(releases)[:120]}")
    vs = sorted((version(r.get("tag_name")) for r in releases
                 if isinstance(r, dict) and not r.get("draft") and not r.get("prerelease") and version(r.get("tag_name"))),
                reverse=True)
    if len(vs) < 2: raise Refused(f"the release list has {len(vs)} published release(s); the drill needs two")
    newest, previous = (".".join(map(str, v)) for v in vs[:2])
    if newest == previous: raise Refused(f"the newest and the previous release are the same version ({newest}); the list was misread")
    return newest, previous


# -- ade -----------------------------------------------------------------------------------------------------------------

def stamp(text):
    """the version stamped into an ade script (ADE_VERSION="X.Y.Z"), or None"""
    m = re.search(r'(?m)^ADE_VERSION="([^"]*)"', text or "")
    return m.group(1) if m and m.group(1) else None


def check_ade(version_out, prev_text, want, kept):
    """None when `ade version` says want and the kept .ade.prev is stamped kept; else why not"""
    v = " ".join((version_out or "").split())
    if v != f"ade {want}": return f"ade version says {v or 'nothing'!r}, not ade {want}"
    if prev_text is None: return f"no .ade.prev is kept beside ade (it should be {kept})"
    s = stamp(prev_text)
    if s != kept: return f"the kept .ade.prev is {s or 'unstamped'}, not {kept}"
    return None


# -- Better Terminal -----------------------------------------------------------------------------------------------------

def app_version(app):
    """a macOS app's CFBundleShortVersionString, as ade's term_find reads it, or None"""
    try:
        with open(os.path.join(app, "Contents", "Info.plist"), "rb") as f: v = plistlib.load(f).get("CFBundleShortVersionString")
    except Exception: return None
    return v if isinstance(v, str) and v else None


def deb_version(status):
    """the version from dpkg-query -W -f '${Status} ${Version}' better-terminal, when it is installed; X.Y.Z as ade has it"""
    m = re.fullmatch(r"install ok installed (\S+)", (status or "").strip())
    return re.split(r"[-+~]", m.group(1))[0] if m else None


def check_terminal(have, kept, want, previous, keep_old):
    """None when Better Terminal is want and (macOS) the previous app is kept at previous; else why not"""
    if have != want: return f"Better Terminal is {have or 'not found'}, not {want}"
    if keep_old and kept != previous: return f"Better Terminal.old.app is {kept or 'not there'}, not the previous {previous}"
    return None


def terminal_install(osname, ver, apps):
    """(arguments, environment) for Better Terminal's own docs/install.sh to install ver: Ubuntu --deb (so dpkg knows
    the version), macOS into ADE_PREFIX (the drill's own Applications folder, never /Applications)"""
    if osname == "linux": return ["--version", f"v{ver}", "--deb"], {}
    if osname == "macos": return ["--version", f"v{ver}"], {"ADE_PREFIX": apps}
    raise Refused(f"Better Terminal installs on Linux and macOS, not {osname}")


# -- the person's state --------------------------------------------------------------------------------------------------

def doctor_rows(text):
    """{name: OK|WARN|MISSING|FAIL} from ade doctor: the hub's bin/doctor rows (printf '%-8s %-22s %s'), and ade's own
    tools report as `tool <name>`; a name seen twice keeps its worst"""
    rows = {}

    def put(name, st):
        if name not in rows or RANK[st] > RANK[rows[name]]: rows[name] = st

    for line in (text or "").splitlines():
        line = ANSI.sub("", line).rstrip("\r")
        m = re.match(r"^  (\S+)\s+(installed|missing|out of date)\b", line)
        if m: put("tool " + m.group(1), TOOL_STATE[m.group(2)]); continue
        st = line[:8].strip()
        if st in RANK and line[8:9] == " ":
            rest = line[9:]
            name = rest[:22].strip() if rest[22:23] in (" ", "") else rest.split(" ")[0]
            if name: put(name, st)
    return rows


def doctor_problem(rc, text):
    """None when ade doctor passes: it exits 0, gives ade's tools report and the hub's bin/doctor report, and no row of
    it is FAIL. A tool missing on a fresh machine (no claude, no GitHub login) is the machine, not a failure."""
    if rc != 0: return f"ade doctor exited {rc}"
    if "ade tools:" not in (text or ""): return "ade doctor gave no tools report (ade tools:)"
    rows = {k: v for k, v in doctor_rows(text).items() if not k.startswith("tool ")}
    if not rows: return "ade doctor gave no hub report (the hub's bin/doctor did not run)"
    failed = [" ".join(strip_ansi(l)[9:].split()) for l in text.splitlines() if strip_ansi(l).startswith("FAIL ")]
    return f"ade doctor: FAIL {'; '.join(failed)}" if failed else None


def doctor_regressions(before, after):
    """what is worse in ade doctor after the update: a hub row worse, gone, or new and not OK; a tool both reports list,
    worse. A tool only the newer ade lists is not compared."""
    b, a = doctor_rows(before), doctor_rows(after); out = []
    for name, st in b.items():
        if name not in a:
            if not name.startswith("tool "): out.append(f"{name}: {st} before, gone after")
        elif RANK[a[name]] > RANK[st]: out.append(f"{name}: {st} before, {a[name]} after")
    for name, st in a.items():
        if name not in b and not name.startswith("tool ") and st != "OK": out.append(f"{name}: new after, {st}")
    return out


def default_hub(text):
    """the default hub's path from ade hub list (the line starting `* `), or None (none, or it is missing)"""
    for line in (text or "").splitlines():
        line = ANSI.sub("", line).rstrip("\r")
        if line.startswith("* "):
            p = line[2:].strip()
            return None if p.endswith(" (missing)") else p
    return None


def tree(root):
    """{path relative to root: sha256 of its content (a link: its target)} for every file under root"""
    out = {}
    for d, dirs, files in os.walk(root):
        dirs.sort()
        for n in sorted(files) + sorted(x for x in dirs if os.path.islink(os.path.join(d, x))):
            p = os.path.join(d, n); r = os.path.relpath(p, root)
            if os.path.islink(p): out[r] = "link:" + os.readlink(p)
            else:
                with open(p, "rb") as f: out[r] = hashlib.sha256(f.read()).hexdigest()
    return out


def tree_changes(before, after):
    return sorted([f"{p} removed" for p in before if p not in after] + [f"{p} added" for p in after if p not in before] +
                  [f"{p} changed" for p in before if p in after and before[p] != after[p]])


# -- the person's terminal -------------------------------------------------------------------------------------------------

def strip_ansi(text):
    return ANSI.sub("", text or "")


def screen_lines(text):
    """what each line of a screen ended as: a \\r redraw (a spinner) keeps only its last frame; no colour, no blank line"""
    out = []
    for line in strip_ansi(text).split("\n"):
        last = " ".join(line.rstrip("\r").rsplit("\r", 1)[-1].split())
        if last: out.append(last)
    return out


def wizard_seen(text):
    """the first sign of the set-up wizard or guide in what ade put on the screen, or None"""
    t = strip_ansi(text); found = []
    for mark in WIZARD_MARKS:
        i = t.find(mark)
        if i >= 0: found.append((i, mark))
    m = WIZARD_STEP.search(t)
    if m: found.append((m.start(), m.group(0)))
    return min(found)[1] if found else None


def person_env(base, home, path, extra=None):
    """the environment of a person at a colour terminal: HOME and PATH given, TERM xterm-256color, the locale, user and
    temp folder from base, and nothing else from it: no agent variable (agent_context), no CI, no NO_COLOR, ADE_STYLE
    or ADE_WIZARD, no token. No background update check or auto-update: the drill decides when ade updates. DO_NOT_TRACK: ade
    (0.2.25, A57) neither asks to share usage after `ade update` nor sends any."""
    env = {k: base[k] for k in KEEP if k in base}
    env.update(HOME=home, PATH=path, TERM="xterm-256color", ADE_NO_UPDATE_CHECK="1", ADE_NO_AUTO_UPDATE="1",
               ADE_NO_CLAUDE_UPDATE="1", DO_NOT_TRACK="1")
    env.update(extra or {})
    return env


def shadow_path(path, hide, root):
    """(PATH, hidden): path with every folder that holds one of hide replaced by a folder of links to the rest of it,
    so ade finds none of them (on a person's own machine, `ade update` would update its real claude)"""
    dirs, hidden = [], []
    for i, d in enumerate(path.split(os.pathsep)):
        names = [h for h in hide if d and os.path.lexists(os.path.join(d, h))]
        if not names: dirs.append(d); continue
        s = os.path.join(root, str(i)); os.makedirs(s, exist_ok=True)
        for n in os.listdir(d):
            if n not in hide and not os.path.lexists(os.path.join(s, n)): os.symlink(os.path.join(d, n), os.path.join(s, n))
        dirs.append(s); hidden += [os.path.join(d, h) for h in names]
    return os.pathsep.join(dirs), hidden


def run_pty(argv, env, cwd, timeout, rows=24, cols=80):
    """(exit code, what it put on the screen) of argv at a terminal of its own (a pty, rows x cols, its controlling
    terminal). The run is over when argv exits, whatever it left behind holding the terminal; at the timeout its
    process group is stopped and the exit code is None."""
    pid, fd = pty.fork()
    if pid == 0:
        try:
            fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
            os.chdir(cwd); os.execvpe(argv[0], argv, env)
        finally: os._exit(127)
    out = bytearray(); end = time.monotonic() + timeout; status = None

    def drain(wait):
        while True:
            r, _, _ = select.select([fd], [], [], wait)
            if not r: return True
            try: data = os.read(fd, 65536)
            except OSError as e:
                if e.errno in (errno.EIO, errno.EBADF): return False
                raise
            if not data: return False
            out.extend(data)

    while status is None and time.monotonic() < end:
        if not drain(0.2): break   # the terminal closed: argv and all it left are gone
        done, st = os.waitpid(pid, os.WNOHANG)
        if done: status = st; drain(0.3)
    if status is None and time.monotonic() >= end:
        try: os.killpg(pid, signal.SIGKILL)
        except ProcessLookupError: pass
        os.waitpid(pid, 0); rc = None
    else:
        if status is None: _, status = os.waitpid(pid, 0)
        rc = os.waitstatus_to_exitcode(status)
    try: os.killpg(pid, signal.SIGHUP)   # as a closed terminal does: what argv left in its group, unless it ignores it
    except (ProcessLookupError, PermissionError): pass
    os.close(fd)
    return rc, out.decode("utf-8", "replace")


# -- the report ----------------------------------------------------------------------------------------------------------

class Report:
    """one line per feature, `ok <feature>` or `FAIL <feature>: <why>`, and `ok` last only when every feature passed.
    A failure stands: a later ok does not replace it. A feature never reported is a failure, never a skip."""

    def __init__(self, features):
        self.features = list(features); self.results = {}

    def _set(self, feature, passed, line):
        if feature not in self.features: raise KeyError(feature)
        if feature in self.results and (passed or not self.results[feature][0]): return
        self.results[feature] = (passed, " ".join(line.split()))

    def ok(self, feature, detail=""): self._set(feature, True, f"ok {feature}" + (f": {detail}" if detail else ""))
    def fail(self, feature, why): self._set(feature, False, f"FAIL {feature}: {why}")
    def done(self, feature): return feature in self.results
    def failed(self, feature): return feature in self.results and not self.results[feature][0]
    def passed(self): return all(self.results.get(f, (False,))[0] for f in self.features)

    def finish(self, why="the drill stopped before it"):
        for f in self.features:
            if f not in self.results: self.fail(f, f"not run, {why}")
        return [self.results[f][1] for f in self.features] + (["ok"] if self.passed() else [])
