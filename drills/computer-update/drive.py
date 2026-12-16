#!/usr/bin/env python3
"""The computer-update drill's driver (story D13), run by drills/computer-update.sh. It updates a computer the way a
person does: the previous release's launcher (bin/ade-computer at that tag) ups it from that release's image, ade makes
a marker file, a git setting and a local hub in it, `rm --keep-home` removes it keeping its home, and the newest
release's launcher ups the same name from the newest image. Then it checks the home, the hub and the image, and, pass or
fail, removes the computer, its home volume and its network: only those, and only when it made them. One report line
per feature (update.Report), `ok` last only when all pass."""
import argparse, json, os, signal, subprocess, sys, time, traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import update  # noqa: E402

MARKER = "ade-drill-d13-marker"                    # in the home: ~/ade-drill-d13-marker
GIT_NAME, GIT_EMAIL = "ADE Drill D13", "drill@example.invalid"
HUB_NEW = "ade hub new drill --no-github --persona tech-lead --client Drill --owner 'Drill Owner'"
CLAUDE = "/usr/local/bin/claude"   # the image downloads Claude Code at first start, as root; its own tests wait for it


class Log:
    def __init__(self, path): self.f = open(path, "a")
    def __call__(self, msg, report=False):
        line = msg if report else "  " + msg
        print(line, flush=True); self.f.write(line + "\n"); self.f.flush()


class Stop(Exception):
    """a step cannot go on, and why"""


class Stopped(BaseException):
    """the drill was told to stop (SIGTERM, SIGHUP): it cleans up and reports"""


def tail(text, n=300): return " ".join((text or "").split())[-n:]


class Computer:
    """the drill's one computer: its names, Docker and the two launchers"""

    def __init__(self, name, log, work):
        self.name, self.log = name, log
        self.ctr, self.vol, self.net = f"ade-computer-{name}", f"ade-computer-{name}-home", f"ade-computer-{name}-net"
        home = os.path.join(work, "home"); os.makedirs(home, exist_ok=True)
        # the launchers keep their passwords in a home of the drill's own, never the person's; Docker stays the one the
        # driver talks to (with HOME moved, the docker command would look for its settings there)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("ADE_COMPUTER_")}
        self.env.update(HOME=home, DOCKER_CONFIG=os.environ.get("DOCKER_CONFIG") or os.path.join(os.path.expanduser("~"), ".docker"))

    def docker(self, *args, timeout=900, quiet=False):
        try: r = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired: raise Stop(f"docker {' '.join(args[:2])} took over {timeout}s")
        if not quiet: self.log(f"docker {' '.join(args)}: exit {r.returncode}{' ' + tail(r.stdout + r.stderr, 200) if r.returncode else ''}")
        return r

    def exists(self, kind, obj): return self.docker(kind, "inspect", obj, quiet=True).returncode == 0

    def there(self):
        return [o for k, o in (("container", self.ctr), ("volume", self.vol), ("network", self.net)) if self.exists(k, o)]

    def inspect(self):
        r = self.docker("container", "inspect", self.ctr, quiet=True)
        if r.returncode: raise Stop(f"{self.ctr} is not there: {tail(r.stderr)}")
        return json.loads(r.stdout)[0]

    def image_id(self, ref):
        r = self.docker("image", "inspect", ref, quiet=True)
        if r.returncode: raise Stop(f"docker has no image {ref}: {tail(r.stderr)}")
        return json.loads(r.stdout)[0]["Id"]

    def launcher(self, launcher, tag, *args, timeout=600):
        self.log(f"ade-computer {tag}: {' '.join(args)}")
        try: r = subprocess.run([launcher, *args], capture_output=True, text=True, env=self.env, timeout=timeout, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired: raise Stop(f"the {tag} launcher's {args[0]} took over {timeout}s")
        for line in (r.stdout + r.stderr).splitlines(): self.log("  " + line)
        if r.returncode: raise Stop(f"the {tag} launcher's {' '.join(args)} exited {r.returncode}: {tail(r.stderr or r.stdout)}")

    def inside(self, launcher, tag, command, timeout=900):
        """(exit, output) of a command run in the computer as ade, through the launcher's shell, as a person types it"""
        script = f"echo @@begin; {{ {command}; }} < /dev/null 2>&1; echo \"@@rc $?\"\n"
        try: r = subprocess.run([launcher, "shell", self.name], input=script, capture_output=True, text=True, env=self.env, timeout=timeout)
        except subprocess.TimeoutExpired: raise Stop(f"`{command}` in the {tag} computer took over {timeout}s")
        out = r.stdout.split("@@begin\n", 1)[-1]
        body, sep, rc = out.rpartition("@@rc ")
        if not sep or r.returncode: raise Stop(f"the {tag} launcher's shell did not run `{command}` (exit {r.returncode}): {tail(r.stderr or r.stdout)}")
        self.log(f"$ {command}   (exit {rc.strip()})")
        for line in body.splitlines(): self.log("    " + line)
        return int(rc.strip()), body

    def clean(self):
        """remove the computer, its home volume and its network; what is still there after"""
        for args in (("rm", "-f", self.ctr), ("network", "rm", self.net), ("volume", "rm", self.vol)):
            if self.exists(args[0] if args[0] != "rm" else "container", args[-1]): self.docker(*args, timeout=120)
        return self.there()


def clone(org, tag, work, log):
    d = os.path.join(work, f"ade-computer-{tag}")
    r = subprocess.run(["git", "clone", "-q", "--depth", "1", "--branch", tag, f"{org}/ade-computer", d], capture_output=True, text=True)
    if r.returncode: raise Stop(f"could not clone ade-computer {tag}: {tail(r.stderr)}")
    launcher = os.path.join(d, "bin", "ade-computer")
    if not os.access(launcher, os.X_OK): raise Stop(f"ade-computer {tag} has no bin/ade-computer")
    log(f"launcher {tag}: {launcher}")
    return launcher


def wait_claude(c, seconds, log):
    """None once Claude Code is in place (the image's root download is over), else why not"""
    end = time.time() + seconds
    while True:
        if c.docker("exec", c.ctr, "test", "-x", CLAUDE, quiet=True).returncode == 0:
            log(f"Claude Code is in place ({CLAUDE})"); return None
        if time.time() >= end: return f"Claude Code was not in place ({CLAUDE}) after {seconds}s, so the image's root download may still run"
        time.sleep(min(5, max(0.2, end - time.time())))


def main():
    a = argparse.ArgumentParser()
    for k in ("org", "work", "out"): a.add_argument("--" + k, required=True)
    args = a.parse_args()
    os.makedirs(args.out, exist_ok=True)
    log = Log(os.path.join(args.out, "computer-update.log")); report = update.Report(update.FEATURES)
    name = os.environ.get("COMPUTER_UPDATE_NAME") or f"update-drill-{os.getpid()}"
    claude_wait = float(os.environ.get("COMPUTER_UPDATE_CLAUDE_WAIT") or 600)
    settle = float(os.environ.get("COMPUTER_UPDATE_SETTLE") or 3)
    log(f"computer-update drill (story D13): a computer named {name}, updated from the previous ADE Computer release to the newest")
    why = "the drill stopped before it"; c = None; made = False
    def stop(sig, _): raise Stopped(signal.Signals(sig).name)
    for s in (signal.SIGTERM, signal.SIGHUP): signal.signal(s, stop)
    try:
        r = subprocess.run(["git", "ls-remote", "--tags", f"{args.org}/ade-computer"], capture_output=True, text=True)
        if r.returncode:
            report.fail("picks_releases", f"could not list ade-computer's tags: {tail(r.stderr)}")
            return finish(log, report, "there are no releases to update between")
        try: prev, new = update.pick(r.stdout)
        except update.Refused as e:
            report.fail("picks_releases", str(e)); return finish(log, report, "there are no releases to update between")
        old_ref, new_ref = update.image(prev), update.image(new)
        report.ok("picks_releases", f"{prev} then {new}: {old_ref}, then {new_ref}")
        if not update.NAME.match(name): raise Stop(f"COMPUTER_UPDATE_NAME {name!r} is not a computer name (a-z, 0-9 and -, at most 31)")
        c = Computer(name, log, args.work)
        old_l, new_l = clone(args.org, prev, args.work, log), clone(args.org, new, args.work, log)
        if c.docker("info", quiet=True).returncode: raise Stop("Docker is not running")
        mine = c.there()
        if mine: raise Stop(f"{', '.join(mine)} is already there: not made by this drill, so it is not touched; pick another COMPUTER_UPDATE_NAME")
        for ref in (old_ref, new_ref):
            if c.docker("pull", "-q", ref, timeout=1800).returncode: raise Stop(f"could not pull {ref}")
        old_id, new_id = c.image_id(old_ref), c.image_id(new_ref)
        log(f"images: {old_ref} is {old_id}, {new_ref} is {new_id}")

        # the old computer, as a person had it
        made = True
        c.launcher(old_l, prev, "up", name)
        got = c.inspect()["Image"]
        if got != old_id: raise Stop(f"the {prev} launcher's up started {got}, not {old_ref} ({old_id}): there is no update to drill")
        rc, out = c.inside(old_l, prev, f"printf '%s\\n' {name} > ~/{MARKER} && git config --global user.name '{GIT_NAME}' "
                                         f"&& git config --global user.email {GIT_EMAIL}")
        if rc: raise Stop(f"the {prev} computer did not take the marker file and the git setting: {tail(out)}")
        rc, out = c.inside(old_l, prev, HUB_NEW)
        if rc: raise Stop(f"`{HUB_NEW}` in the {prev} computer exited {rc}: {tail(out)}")
        hub = update.default_hub(c.inside(old_l, prev, "ade hub list")[1])
        if not hub: raise Stop(f"`{HUB_NEW}` in the {prev} computer left no default hub")
        rc, before = c.inside(old_l, prev, "ade doctor")
        with open(os.path.join(args.out, f"doctor-{prev}.txt"), "w") as f: f.write(before)

        # the update
        c.launcher(old_l, prev, "rm", name, "--keep-home", "--yes")
        if c.exists("container", c.ctr): raise Stop(f"the {prev} launcher's rm --keep-home left {c.ctr}")
        if not c.exists("volume", c.vol): raise Stop(f"the {prev} launcher's rm --keep-home did not keep {c.vol}")
        c.launcher(new_l, new, "up", name)
        not_ready = wait_claude(c, claude_wait, log)
        if not not_ready: time.sleep(settle)

        log("-- keeps_home")
        rc, out = c.inside(new_l, new, f"echo \"marker=$(cat ~/{MARKER})\"; echo \"name=$(git config --global user.name)\"; "
                                       f"echo \"email=$(git config --global user.email)\"")
        kept = dict(l.split("=", 1) for l in out.splitlines() if "=" in l)
        what = {"marker": f"~/{MARKER}", "name": "git user.name", "email": "git user.email"}
        lost = [f"{what[k]} is {kept.get(k)!r}, was {v!r}" for k, v in (("marker", name), ("name", GIT_NAME), ("email", GIT_EMAIL))
                if kept.get(k) != v]
        if lost: report.fail("keeps_home", "; ".join(lost))
        else: report.ok("keeps_home", f"~/{MARKER} and git user.name, user.email as made in the {prev} computer")

        log("-- keeps_hub")
        listing = c.inside(new_l, new, "ade hub list")[1]
        rc, after = c.inside(new_l, new, "ade doctor")
        with open(os.path.join(args.out, f"doctor-{new}.txt"), "w") as f: f.write(after)
        old_checks, new_checks = update.doctor(before), update.doctor(after)
        bad = []
        if update.default_hub(listing) != hub: bad.append(f"the default hub is {update.default_hub(listing) or 'none'}, not {hub} (ade hub list: {tail(listing, 200)})")
        if rc: bad.append(f"ade doctor exited {rc}")
        if new_checks.get("hub memory link") != "OK": bad.append(f"ade doctor's hub memory link is {new_checks.get('hub memory link', 'not there')}")
        bad += [f"ade doctor: {x}" for x in update.regressions(old_checks, new_checks)]
        if bad: report.fail("keeps_hub", "; ".join(bad))
        else: report.ok("keeps_hub", f"{hub} is the default hub, and ade doctor exits 0 with its hub memory link OK and no check worse than in the {prev} computer")

        log("-- new_image")
        info = c.inspect(); bad = []
        if info["Image"] != new_id: bad.append(f"the new computer runs {info['Image']}, not {new_ref} ({new_id})")
        health = (info.get("State", {}).get("Health") or {}).get("Status", "no health check")
        if health != "healthy": bad.append(f"Docker says {health}, not healthy")
        if not_ready: bad.append(not_ready)
        top = c.docker("top", c.ctr, "-eo", "pid,uid,comm", quiet=True)
        procs = update.processes(top.stdout) if top.returncode == 0 else []
        if not procs: bad.append(f"docker top listed no process: {tail(top.stderr)}")
        log("processes: " + ", ".join(f"{p[2]} ({p[1]})" for p in procs))
        if update.not_ade(procs): bad.append("not as uid 1000: " + ", ".join(update.not_ade(procs)))
        if bad: report.fail("new_image", "; ".join(bad))
        else: report.ok("new_image", f"{new_ref} ({new_id[:19]}), healthy, {len(procs)} processes as uid 1000 (Docker's runc start aside)")
    except Stop as e:
        why = str(e); log(f"stopped: {why}")
    except Stopped as e:
        why = f"the drill was stopped ({e})"; log(why)
    except Exception as e:   # a bug in the drill: it says so, and no feature passes for it
        why = f"the drill hit {type(e).__name__}: {e}"; log(traceback.format_exc())
    finally:
        for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT): signal.signal(s, signal.SIG_IGN)   # the clean-up runs to its end
        if made:
            log("-- cleans_up")
            try:
                still = c.clean()
                if still: report.fail("cleans_up", "still there after the drill: " + ", ".join(still))
                else: report.ok("cleans_up", f"{c.ctr}, {c.vol} and {c.net} are gone")
            except Exception as e:
                report.fail("cleans_up", f"the clean-up hit {type(e).__name__}: {e}")
    return finish(log, report, why)


def finish(log, report, why):
    log("report:")
    for line in report.finish(why): log(line, report=True)
    return 0 if report.passed() else 1


if __name__ == "__main__":
    sys.exit(main())
