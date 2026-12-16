#!/usr/bin/env python3
"""The update drill's driver (story D12), run by drills/update.sh. It reads the release lists once, installs the
release before the newest of ade and of Better Terminal with their own installers, sets up a person's state (a local
hub, a project, ade doctor passing), runs `ade update` at a terminal of its own (a pty, a person's environment, no agent
variable), checks what changed and what must not have, then `ade update --rollback` and `ade update` once more. One
report line per feature (drill.Report), `ok` last only when all pass. Every command's screen goes to the out folder."""
import argparse, json, os, platform, shlex, signal, subprocess, sys, time, traceback, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import drill  # noqa: E402

REPOS = ["ade-cli", "ade-terminal"]
PERSONA = "tech-lead"        # one of ade-brain's personas/
UPDATE_TIMEOUT = 900         # seconds for one ade update: ade, the hub, and Better Terminal's download and install
COMMAND_TIMEOUT = 600        # seconds for any other command
APP, OLD_APP = "Better Terminal.app", "Better Terminal.old.app"


class Log:
    def __init__(self, path): self.f = open(path, "a")
    def __call__(self, msg, report=False):
        line = msg if report else "  " + msg
        print(line, flush=True); self.f.write(line + "\n"); self.f.flush()


class Stop(Exception):
    """a step cannot go on, and why"""


def read_releases(get):
    """each repository's release list, read once: {repo: list}"""
    return {repo: get(repo) for repo in REPOS}


def api_get(api, owner, token):
    def get(repo):
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "ade-drill"}
        req = urllib.request.Request(f"{api}/repos/{owner}/{repo}/releases?per_page=100", headers=headers)
        if token: req.add_unredirected_header("Authorization", f"Bearer {token}")   # not sent on to a redirect
        with urllib.request.urlopen(req, timeout=60) as r: return json.load(r)
    return get


def fetch(url, dest):
    with urllib.request.urlopen(url, timeout=120) as r, open(dest, "wb") as f: f.write(r.read())
    return dest


def last_lines(text, n=3):
    return " | ".join(drill.screen_lines(text)[-n:]) or "no output"


class Drill:
    def __init__(self, args, log, report):
        self.log, self.report, self.out = log, report, args.out
        self.os = {"Darwin": "macos", "Linux": "linux"}.get(platform.system())
        w = self.work = args.work
        self.prefix, self.home, self.apps = os.path.join(w, "prefix"), os.path.join(w, "home"), os.path.join(w, "Applications")
        self.hub, self.project = os.path.join(self.home, "hubs", "drill"), os.path.join(self.home, "code", "app")
        self.ade_bin = os.path.join(self.prefix, "bin", "ade")
        owner = args.org.rstrip("/").rsplit("/", 1)[-1]
        self.raw = args.raw or f"https://raw.githubusercontent.com/{owner}"
        # Better Terminal's installer asks GitHub's API for the release; CI signs it with its read-only token, as the
        # installer documents, so a shared runner's address is not refused for rate. The value is never logged. In GitHub
        # Actions only: a person's shell may export a broad personal token, and a local run hands on none.
        token = os.environ.get("GITHUB_TOKEN") if os.environ.get("GITHUB_ACTIONS") == "true" else None
        self.get = api_get(args.api, owner, token)
        self.token_env = {"ADE_INSTALL_GITHUB_TOKEN": token} if token else {}
        path, hidden = drill.shadow_path(os.path.join(self.prefix, "bin") + os.pathsep + os.environ.get("PATH", ""), ["claude"],
                                         os.path.join(w, "shadow"))
        for h in hidden: log(f"hidden from ade: {h} (so ade update never updates this machine's claude)")
        extra = {"ADE_PREFIX": self.apps} if self.os == "macos" else {}
        self.env = drill.person_env(os.environ, self.home, path, extra)
        self.n = 0; self.screens = []

    # -- running things ------------------------------------------------------------------------------------------------

    def save(self, name, text):
        self.n += 1; p = os.path.join(self.out, f"{self.n:02d}-{name}.log")
        with open(p, "w") as f: f.write(text)
        return p

    def run(self, name, argv, cwd, extra=None, timeout=COMMAND_TIMEOUT):
        """argv with no terminal (stdin /dev/null, its own session, so no /dev/tty): (exit code, or None at the timeout,
        and its output); at the timeout its process group is stopped"""
        env = dict(self.env, **(extra or {}))
        p = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             start_new_session=True)
        try: out, rc = p.communicate(timeout=timeout)[0], p.returncode
        except subprocess.TimeoutExpired:
            try: os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError: pass
            try: out = p.communicate(timeout=30)[0]
            except subprocess.TimeoutExpired: p.kill(); out = b""   # something outside its group still holds the pipe
            rc = None
        out = out.decode("utf-8", "replace")
        self.log(f"$ {shlex.join(argv)}  (no terminal, in {cwd}): exit {rc}, {self.save(name, out)}")
        return rc, out

    def must(self, name, argv, cwd, extra=None, timeout=COMMAND_TIMEOUT):
        rc, out = self.run(name, argv, cwd, extra, timeout)
        if rc != 0: raise Stop(f"{' '.join(argv[:3])} {'timed out' if rc is None else f'exited {rc}'}: {last_lines(out)}")
        return out

    def ade(self, name, *args, cwd=None):
        return self.run(name, [self.ade_bin, *args], cwd or self.home)

    def at_terminal(self, name, *args):
        """ade at a person's terminal (a pty): (exit code or None at the timeout, the screen)"""
        start = time.monotonic()
        rc, screen = drill.run_pty([self.ade_bin, *args], dict(self.env, **self.token_env), self.project, UPDATE_TIMEOUT)
        self.log(f"$ ade {shlex.join(args)}  (at a terminal, in {self.project}): exit {rc} after {time.monotonic() - start:.0f} s, "
                 f"{self.save(name, screen)}")
        for line in drill.screen_lines(screen)[-40:]: self.log("  | " + line)
        return rc, screen

    def ade_state(self):
        """(ade version's output, the kept .ade.prev's text or None)"""
        _, v = self.ade("version", "version")
        prev, text = os.path.join(self.prefix, "bin", ".ade.prev"), None
        if os.path.isfile(prev):
            with open(prev, errors="replace") as f: text = f.read()
        return v.strip(), text

    def terminal(self):
        """(Better Terminal's version as ade finds it, the kept old app's version or None)"""
        if self.os == "macos":
            return drill.app_version(os.path.join(self.apps, APP)), drill.app_version(os.path.join(self.apps, OLD_APP))
        r = subprocess.run(["dpkg-query", "-W", "-f", "${Status} ${Version}", "better-terminal"], capture_output=True, text=True,
                           env={"PATH": os.environ.get("PATH", os.defpath)})   # no token, nothing else of the drill's
        return drill.deb_version(r.stdout if r.returncode == 0 else ""), None

    def doctor(self, name):
        rc, out = self.ade(name, "doctor", cwd=self.hub)
        return rc, out, drill.doctor_problem(rc, out)

    # -- the steps -------------------------------------------------------------------------------------------------------

    def releases(self):
        lists = read_releases(self.get)
        with open(os.path.join(self.out, "releases.json"), "w") as f: json.dump(lists, f, indent=1)
        try:
            self.ade_new, self.ade_prev = drill.pick_releases(lists["ade-cli"])
            self.term_new, self.term_prev = drill.pick_releases(lists["ade-terminal"])
        except drill.Refused as e: raise Stop(str(e))
        self.report.ok("releases", f"ade-cli {self.ade_prev} -> {self.ade_new}, Better Terminal {self.term_prev} -> {self.term_new}")

    def previous(self):
        if not self.os: raise Stop(f"the drill runs on Linux and macOS, not {platform.system()}")
        os.makedirs(self.home, exist_ok=True)
        ref = f"v{self.ade_prev}"
        inst = fetch(f"{self.raw}/ade-cli/{ref}/install.sh", os.path.join(self.work, f"ade-cli-{ref}-install.sh"))
        self.must("install-ade", ["bash", inst, self.prefix], self.home, {"ADE_CLI_REF": ref})
        v, _ = self.ade_state()
        if v != f"ade {self.ade_prev}": raise Stop(f"ade {ref}'s install.sh left {v!r}, not ade {self.ade_prev}")
        tref = f"v{self.term_prev}"
        tinst = fetch(f"{self.raw}/ade-terminal/{tref}/docs/install.sh", os.path.join(self.work, f"ade-terminal-{tref}-install.sh"))
        args, extra = drill.terminal_install(self.os, self.term_prev, self.apps)
        self.must("install-terminal", ["bash", tinst, *args], self.home, dict(extra, **self.token_env))
        have, _ = self.terminal()
        if have != self.term_prev: raise Stop(f"Better Terminal's {tref} install.sh left {have or 'nothing ade finds'}, not {self.term_prev}")
        where = os.path.join(self.apps, APP) if self.os == "macos" else "the better-terminal deb"
        self.report.ok("previous", f"ade {self.ade_prev} in {self.prefix}/bin, Better Terminal {self.term_prev} ({where})")

    def state(self):
        with open(os.path.join(self.home, ".gitconfig"), "w") as f:
            f.write("[user]\n\tname = Drill Owner\n\temail = drill@example.invalid\n[init]\n\tdefaultBranch = main\n"
                    "[commit]\n\tgpgsign = false\n")
        self.must("hub-new", [self.ade_bin, "hub", "new", "drill", "--no-github", "--persona", PERSONA, "--client", "Drill",
                              "--owner", "Drill Owner"], self.home)
        os.makedirs(self.project)
        with open(os.path.join(self.project, "README.md"), "w") as f: f.write("# app\n")
        self.must("project-git", ["sh", "-c", "git init -q . && git add README.md && git commit -qm first"], self.project)
        self.must("ade-init", [self.ade_bin, "init"], self.project)
        if not os.path.isdir(os.path.join(self.project, ".ade")): raise Stop("ade init wrote no .ade/ in the project")
        self.real_hub = os.path.realpath(self.hub)
        _, lst = self.ade("hub-list", "hub", "list")
        if drill.default_hub(lst) != self.real_hub: raise Stop(f"the default hub is {drill.default_hub(lst)}, not {self.real_hub}")
        rc, self.doctor_before, why = self.doctor("doctor-before")
        if why: raise Stop(f"before the update: {why}")
        self.ade_files = drill.tree(os.path.join(self.project, ".ade"))
        self.report.ok("state", f"hub {self.real_hub} (the default), a project with {len(self.ade_files)} .ade/ files, "
                                f"ade doctor passes ({len(drill.doctor_rows(self.doctor_before))} rows)")

    def no_wizard(self, what, screen):
        self.screens.append(what); mark = drill.wizard_seen(screen)
        if mark: self.report.fail("update_no_wizard", f"{what} opened the set-up wizard: {mark!r} on the screen")

    def update(self):
        rc, screen = self.at_terminal("update", "update")
        self.no_wizard("ade update", screen)
        if rc is None: self.report.fail("update", f"ade update was still running after {UPDATE_TIMEOUT} s: {last_lines(screen)}")
        elif rc != 0: self.report.fail("update", f"ade update exited {rc}: {last_lines(screen)}")
        else: self.report.ok("update", f"exit 0 at a terminal, {last_lines(screen, 1)}")

    def check_ade(self):
        v, prev = self.ade_state()
        why = drill.check_ade(v, prev, self.ade_new, self.ade_prev)
        if why: self.report.fail("update_ade_to_newest", why)
        else: self.report.ok("update_ade_to_newest", f"{v}, {self.ade_prev} kept as .ade.prev")

    def check_terminal(self):
        have, kept = self.terminal()
        why = drill.check_terminal(have, kept, self.term_new, self.term_prev, keep_old=self.os == "macos")
        if why: self.report.fail("update_terminal", why)
        else: self.report.ok("update_terminal", f"{self.term_prev} -> {have}" + (f", {OLD_APP} is {kept}" if kept else ""))

    def check_state(self):
        bad = []
        rc, after, why = self.doctor("doctor-after")
        if why: bad.append(why)
        bad += drill.doctor_regressions(self.doctor_before, after)
        _, lst = self.ade("hub-list-after", "hub", "list")
        if drill.default_hub(lst) != self.real_hub: bad.append(f"the default hub is {drill.default_hub(lst)}, not {self.real_hub}")
        bad += [f"project .ade/{c}" for c in drill.tree_changes(self.ade_files, drill.tree(os.path.join(self.project, ".ade")))]
        if bad: self.report.fail("update_keeps_hub_and_project", "; ".join(bad))
        else: self.report.ok("update_keeps_hub_and_project", f"ade doctor passes as before, {self.real_hub} is the default, "
                                                             f"{len(self.ade_files)} .ade/ files unchanged")

    def rollback(self):
        rc, screen = self.at_terminal("rollback", "update", "--rollback")
        self.no_wizard("ade update --rollback", screen)
        if rc != 0: raise Stop(f"ade update --rollback {'timed out' if rc is None else f'exited {rc}'}: {last_lines(screen)}")
        v, prev = self.ade_state()
        why = drill.check_ade(v, prev, self.ade_prev, self.ade_new)
        if why: raise Stop(f"after ade update --rollback: {why}")
        rc, screen = self.at_terminal("update-again", "update")
        self.no_wizard("ade update (again)", screen)
        if rc != 0: raise Stop(f"ade update (again) {'timed out' if rc is None else f'exited {rc}'}: {last_lines(screen)}")
        v2, prev2 = self.ade_state()
        why = drill.check_ade(v2, prev2, self.ade_new, self.ade_prev)
        if why: raise Stop(f"after ade update again: {why}")
        self.report.ok("update_rollback", f"--rollback gave {v} ({self.ade_new} kept), ade update again gave {v2}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--org", required=True); p.add_argument("--work", required=True); p.add_argument("--out", required=True)
    p.add_argument("--api", default="https://api.github.com"); p.add_argument("--raw", default="")
    args = p.parse_args()
    os.makedirs(args.out, exist_ok=True)
    log = Log(os.path.join(args.out, "update.log")); report = drill.Report(drill.FEATURES)
    d = Drill(args, log, report); why = "the drill stopped before it"
    steps = [("releases", d.releases), ("previous", d.previous), ("state", d.state), ("update", d.update),
             ("update_ade_to_newest", d.check_ade), ("update_terminal", d.check_terminal),
             ("update_keeps_hub_and_project", d.check_state), ("update_rollback", d.rollback)]
    for feature, step in steps:
        log(f"-- {feature}")
        try: step()
        except Stop as e: report.fail(feature, str(e))
        except Exception as e:
            log(traceback.format_exc()); report.fail(feature, f"the drill broke: {type(e).__name__}: {e}")
        if feature in ("releases", "previous", "state") and report.failed(feature):
            why = f"{feature} failed"; break
    else:
        if not report.done("update_no_wizard"):
            report.ok("update_no_wizard", f"no wizard on the screen in {', '.join(d.screens)}")
    for line in report.finish(why): log(line, report=True)
    return 0 if report.passed() else 1


if __name__ == "__main__":
    sys.exit(main())
