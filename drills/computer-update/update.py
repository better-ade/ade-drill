"""The computer-update drill's logic (story D13), apart from Docker so tests/test_computer_update.py checks it offline:
which two releases the drill updates between, the image of a release, what counts as an ade process, what `ade hub
list` and `ade doctor` say, and the step report."""
import re

IMAGE = "ghcr.io/better-ade/computer"
FEATURES = ("picks_releases", "keeps_home", "keeps_hub", "new_image", "cleans_up")
NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,30}$")   # the launcher's own rule for a computer's name
_TAG = re.compile(r"^refs/tags/(v(\d+)\.(\d+)\.(\d+))$")
_STATUS = ("OK", "WARN", "MISSING", "FAIL")       # best to worst


class Refused(Exception):
    """the drill cannot go on, and why"""


def releases(ls_remote):
    """the release tags (vX.Y.Z; no pre-release, no other tag), oldest first by version, from `git ls-remote --tags`
    output. Two tags of one version (v0.1.9, v0.1.09) are one release: the first seen."""
    found = {}
    for line in ls_remote.splitlines():
        f = line.split()
        m = _TAG.match(f[1]) if len(f) == 2 else None
        if m: found.setdefault(tuple(int(x) for x in m.group(2, 3, 4)), m.group(1))
    return [found[v] for v in sorted(found)]


def pick(ls_remote):
    """(previous, newest): the newest release and the one before it"""
    r = releases(ls_remote)
    if not r: raise Refused("ade-computer has no release tag (vX.Y.Z)")
    if len(r) < 2: raise Refused(f"the newest and the previous release are the same ({r[0]}): there is no update to drill")
    return r[-2], r[-1]


def image(tag):
    """a release's image: its version without the v (the release publishes ghcr.io/better-ade/computer:0.1.10)"""
    return f"{IMAGE}:{tag[1:]}"


def processes(top):
    """(pid, uid, command) per process in `docker top <container> -eo pid,uid,comm` output, the header aside"""
    out = []
    for line in top.splitlines()[1:]:
        f = line.split(None, 2)
        if len(f) == 3: out.append(tuple(f))
    return out


def not_ade(procs):
    """the processes not running as ade (uid 1000), Docker's own runc start aside (it runs as root for a moment while
    Docker starts a process in the container: PC25), each as `<command> (pid <pid>, uid <uid>)`"""
    return [f"{c} (pid {p}, uid {u})" for p, u, c in procs if u != "1000" and not c.startswith("runc:[")]


def default_hub(listing):
    """the default hub in `ade hub list` output (its `* <path>` line); None when there is none or it is missing"""
    for line in listing.splitlines():
        if line.startswith("* "):
            p = line[2:].rstrip()
            return None if p.endswith(" (missing)") else p
    return None


def doctor(text):
    """`ade doctor`'s checks, {name: status}: the hub's `%-8s %-22s %s` lines (OK, WARN, MISSING, FAIL), and ade's
    own tool list as `tool <name>` (installed: OK, missing: MISSING). A check named twice keeps its worse status."""
    checks = {}
    def put(name, status):
        if name not in checks or _STATUS.index(status) > _STATUS.index(checks[name]): checks[name] = status
    for line in text.splitlines():
        m = re.match(r"^  (\S+) +(installed|missing)\b", line)
        if m: put("tool " + m.group(1), "OK" if m.group(2) == "installed" else "MISSING"); continue
        m = re.match(r"^([A-Z]+) +\S", line)
        if m and m.group(1) in _STATUS and len(line) > 9: put(line[9:31].strip(), m.group(1))
    return checks


def regressions(old, new):
    """what `ade doctor` says is worse on the new computer than on the old: a check not OK now that was OK (or not
    there) before, and a check that is gone"""
    out = [f"{n}: {old.get(n, 'not there')} before, {s} now" for n, s in new.items()
           if s != "OK" and old.get(n, "OK") == "OK"]
    return out + [f"{n}: {s} before, gone now" for n, s in old.items() if n not in new]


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
    def passed(self): return all(self.results.get(f, (False,))[0] for f in self.features)

    def finish(self, why="the drill stopped before it"):
        for f in self.features:
            if f not in self.results: self.fail(f, f"not run, {why}")
        return [self.results[f][1] for f in self.features] + (["ok"] if self.passed() else [])
