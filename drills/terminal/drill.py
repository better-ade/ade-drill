"""The terminal drill's own logic (story D10): the AppImage for the machine, its checksum, the step report and the
stand-in hub. No app and no network: tests/test_terminal.py runs it offline."""
import hashlib, os, re, subprocess

# The features the drill reports, in order: the release it checks, then one per story D10 acceptance criterion.
FEATURES = ["release", "attach_pdf", "agent_strip", "hub_projects", "thoughts_popout", "reveal"]
# The stand-in hub's projects, each with its own checkout.
PROJECTS = ["api", "web"]
ARCH = {"x86_64": "amd64", "amd64": "amd64", "aarch64": "aarch64", "arm64": "aarch64"}


class Refused(Exception):
    """the release cannot be used, and why"""


def asset_name(ref, machine):
    arch = ARCH.get(machine)
    if not arch: raise Refused(f"ade-terminal ships no Linux AppImage for {machine}")
    return f"Better.Terminal_{ref[1:] if ref.startswith('v') else ref}_{arch}.AppImage"


def parse_sums(text):
    """{file name: sha256} from SHA256SUMS as sha256sum writes it ("<hex>  name", or "<hex> *name" in binary mode)"""
    out = {}
    for line in text.splitlines():
        m = re.match(r"^([0-9a-fA-F]{64}) [ *](.+)$", line.strip())
        if m: out[m.group(2)] = m.group(1).lower()
    return out


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""): h.update(block)
    return h.hexdigest()


def check_sum(path, name, sums_text):
    """the AppImage's sha256 when it is the one the release's SHA256SUMS gives; Refused otherwise"""
    if sums_text is None: raise Refused("the release has no SHA256SUMS, so its AppImage cannot be checked")
    want = parse_sums(sums_text).get(name)
    if not want: raise Refused(f"{name} is not in the release's SHA256SUMS")
    got = sha256(path)
    if got != want: raise Refused(f"{name} has sha256 {got}, but the release's SHA256SUMS says {want}")
    return got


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
    def passed(self): return all(self.results.get(f, (False,))[0] for f in self.features)

    def finish(self, why="the drill stopped before it"):
        for f in self.features:
            if f not in self.results: self.fail(f, f"not run, {why}")
        return [self.results[f][1] for f in self.features] + (["ok"] if self.passed() else [])


def _git(cwd, *args):
    subprocess.run(["git", "-c", "user.name=ade-drill", "-c", "user.email=drill@example.invalid", "-c", "init.defaultBranch=main",
                    "-c", "commit.gpgsign=false", *args], cwd=cwd, check=True, capture_output=True)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f: f.write(text)


def make_hub(home):
    """The stand-in hub, not a real one: <home>/hub, a git repo whose ACCESS.md makes ade-terminal take it for a hub,
    with projects/<p>/ACCESS.md naming the checkout ~/repos/<p> (each its own git repo), and notes/plan.md for the
    Preview. Returns the hub's path."""
    hub = os.path.join(home, "hub")
    _write(os.path.join(hub, "ACCESS.md"), "# Stand-in hub\n\nMade by ade-drill's terminal drill (story D10). Not a real hub.\n")
    for p in PROJECTS:
        repo = os.path.join(home, "repos", p)
        _write(os.path.join(repo, "README.md"), f"# {p}\n\nA stand-in checkout for the terminal drill.\n")
        _git(repo, "init", "-q"); _git(repo, "add", "-A"); _git(repo, "commit", "-qm", "stand-in")
        _write(os.path.join(hub, "projects", p, "ACCESS.md"),
               f"# {p}\n\n## Code\n\n| Repo | Checkout |\n|---|---|\n| {p} | `~/repos/{p}` |\n")
    _write(os.path.join(hub, "notes", "plan.md"), "# Plan\n\nThe file the drill opens in the Preview and shows in the file manager.\n")
    _git(hub, "init", "-q"); _git(hub, "add", "-A"); _git(hub, "commit", "-qm", "stand-in hub")
    return hub


DEFAULT_APP = "ade-drill-open.desktop"
OPENABLE = ["text/plain", "text/markdown", "text/x-markdown", "text/html", "application/pdf", "application/octet-stream",
            "image/png", "inode/directory", "x-scheme-handler/file", "x-scheme-handler/http", "x-scheme-handler/https"]


def default_app(home, recorder):
    """The stand-in default app, registered the way a desktop registers one: a desktop entry running recorder, and
    <home>/.config/mimeapps.list making it the default for every type the app could open. xdg-open and gio open look
    them up, so an open reaches the recorder, which opens nothing. Returns the desktop entry's path."""
    desktop = os.path.join(home, ".local", "share", "applications", DEFAULT_APP)
    _write(desktop, "[Desktop Entry]\nType=Application\nName=ade-drill stand-in default app (records, opens nothing)\n"
                    f"Exec={recorder} %u\nMimeType={';'.join(OPENABLE)};\nNoDisplay=true\n")
    _write(os.path.join(home, ".config", "mimeapps.list"),
           "[Default Applications]\n" + "".join(f"{m}={DEFAULT_APP}\n" for m in OPENABLE))
    return desktop
