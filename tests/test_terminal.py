"""Tests of the terminal drill (story D10): the pin, the checksum, the step report, the stand-in file manager's record,
the stand-in claude and the stand-in hub. Offline: no app, no Xvfb, no WebDriver and no network. The drill itself
(drills/terminal.sh) runs in CI on every pull request and nightly."""
import http.server, json, os, platform, re, shutil, signal, subprocess, sys, tempfile, threading, time, types, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "drills", "terminal"))
import drill  # noqa: E402
import drive  # noqa: E402
import filemanager  # noqa: E402

SH = os.path.join(ROOT, "drills", "terminal.sh")
PINS = os.path.join(ROOT, "drills", "pins.sh")
BIN = os.path.join(ROOT, "drills", "terminal", "bin")


def read(path):
    with open(path) as f: return f.read()


def write(path, data):
    with open(path, "wb" if isinstance(data, bytes) else "w") as f: f.write(data)


def run(cmd, env=None, cwd=None):
    return subprocess.run(cmd, capture_output=True, text=True, env=dict(os.environ, **(env or {})), cwd=cwd)


def git(cwd, *args):
    subprocess.run(["git", "-c", "user.name=drill", "-c", "user.email=drill@example.invalid", "-c", "init.defaultBranch=main",
                    *args], cwd=cwd, check=True, capture_output=True)


def pin():
    m = re.search(r'^ADE_TERMINAL_REF="\$\{ADE_TERMINAL_REF:-(v[0-9.]+)\}"', read(PINS), re.M)
    return m and m.group(1)


CI_TOOLS = os.path.join(ROOT, "drills", "terminal", "ci-tools.sh")
NOBLE = "2.52.6-0ubuntu0.24.04.2"  # webkit2gtk-driver on Ubuntu 24.04
RESOLUTE = "2.52.6-0ubuntu0.26.04.2"  # webkitgtk-webdriver on Ubuntu 26.04


def apt_offers(t, **candidates):
    """a stand-in apt-cache whose `policy <package>` answers as apt does: the candidate version, `(none)` for a package
    apt knows with nothing to install, and nothing at all for one it does not know"""
    stub = os.path.join(t, "bin"); os.makedirs(stub, exist_ok=True)
    table = "".join(f'  {k}) echo "{k}:"; echo "  Installed: (none)"; echo "  Candidate: {v}";;\n'
                    for k, v in candidates.items())
    write(os.path.join(stub, "apt-cache"), f'#!/bin/bash\n[ "$1" = policy ] || exit 1\ncase "$2" in\n{table}esac\nexit 0\n')
    os.chmod(os.path.join(stub, "apt-cache"), 0o755)
    return {"PATH": stub + os.pathsep + os.environ["PATH"]}


def webdriver_package(**candidates):
    with tempfile.TemporaryDirectory() as t:
        return run(["bash", CI_TOOLS, "--webdriver-package"], env=apt_offers(t, **candidates))


class CiTools(unittest.TestCase):
    """the WebDriver package by what apt offers: webkitgtk-webdriver (Ubuntu 26.04 on), else webkit2gtk-driver (24.04)"""

    def test_it_picks_webkitgtk_webdriver_when_apt_offers_it(self):
        r = webdriver_package(**{"webkitgtk-webdriver": RESOLUTE, "webkit2gtk-driver": "(none)"})
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "webkitgtk-webdriver"), r.stderr)

    def test_it_picks_webkit2gtk_driver_when_that_is_all_apt_offers(self):
        for offers in ({"webkitgtk-webdriver": "(none)", "webkit2gtk-driver": NOBLE}, {"webkit2gtk-driver": NOBLE}):
            r = webdriver_package(**offers)
            self.assertEqual((r.returncode, r.stdout.strip()), (0, "webkit2gtk-driver"), (offers, r.stderr))

    def test_it_stops_when_apt_offers_neither(self):
        r = webdriver_package(**{"webkitgtk-webdriver": "(none)", "webkit2gtk-driver": "(none)"})
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(r.stdout.strip(), "")
        self.assertIn("neither webkitgtk-webdriver nor webkit2gtk-driver", r.stderr)

    def test_it_installs_the_package_it_picked_and_never_skips_it(self):
        s = read(CI_TOOLS)
        self.assertRegex(s, r'(?m)^wd="\$\(webdriver_package\)" \|\| \{ .*exit 1; \}$')
        self.assertRegex(s, r'(?m)apt-get install .*"\$wd"')
        self.assertNotIn("webkit2gtk-driver xvfb", s, "the package is not named in the install line")


class Pin(unittest.TestCase):
    """d10_pin"""

    def test_pins_names_the_terminal_release_and_checks_it_is_a_tag(self):
        self.assertTrue(pin(), "drills/pins.sh names the ade-terminal release the drill drives, overridable")
        self.assertRegex(read(PINS), r'tag_exists ade-terminal "\$ADE_TERMINAL_REF" \|\| fail ')

    def test_the_drill_prints_its_pin(self):
        self.assertEqual(run(["bash", SH, "--pin"], {"ADE_TERMINAL_REF": ""}).stdout.strip(), pin())
        self.assertEqual(run(["bash", SH, "--pin"], {"ADE_TERMINAL_REF": "v9.9.9"}).stdout.strip(), "v9.9.9")

    def test_no_terminal_version_is_written_anywhere_but_pins(self):
        for f in ("terminal.sh", "terminal/drill.py", "terminal/drive.py", "terminal/filemanager.py"):
            self.assertNotRegex(read(os.path.join(ROOT, "drills", f)), r"(?<![\d.])v?0\.\d+\.\d+", f + " names no ade-terminal version")

    def test_the_pins_drill_fails_when_the_terminal_tag_does_not_exist(self):
        """pins.sh against a local stand-in org: the same clones and tag checks, no network"""
        with tempfile.TemporaryDirectory() as t:
            ui = re.search(r'^ADE_UI_TOUR_REF="\$\{ADE_UI_TOUR_REF:-(v[0-9.]+)\}"', read(PINS), re.M).group(1)
            files = {
                "ade-cli": {"ade": 'ADE_METHOD_REF="${ADE_METHOD_REF:-v1.0.0}"\nADE_REGISTRY_REF="${ADE_REGISTRY_REF:-v1.0.0}"\n'},
                "ade-brain": {"bin/lib.sh": "method_pin() { echo v1.0.0; }\n"},
                "ade-method": {"ade.json": json.dumps({"specialists": {"ref": "v1.0.0"}, "bmad": {"ref": "abc123"}})},
                "ade-agent-registry": {}, "ade-terminal": {}}
            tags = {"ade-cli": [ui], "ade-method": ["v1.0.0"], "ade-agent-registry": ["v1.0.0"], "ade-terminal": [pin()]}
            for repo, fs in files.items():
                d = os.path.join(t, repo); os.makedirs(d)
                for p, text in dict(fs, README="stand-in\n").items():
                    os.makedirs(os.path.dirname(os.path.join(d, p)), exist_ok=True)
                    write(os.path.join(d, p), text)
                git(d, "init", "-q"); git(d, "add", "-A"); git(d, "commit", "-qm", "stand-in")
                for tag in tags.get(repo, []): git(d, "tag", tag)
            fake = os.path.join(t, "bin"); os.makedirs(fake)
            write(os.path.join(fake, "curl"), "#!/bin/sh\necho 200\n"); os.chmod(os.path.join(fake, "curl"), 0o755)
            env = {"DRILL_ORG": "file://" + t, "PATH": fake + os.pathsep + os.environ["PATH"], "ADE_UI_TOUR_REF": "",
                   "GITHUB_TOKEN": ""}
            good = run(["bash", PINS], dict(env, ADE_TERMINAL_REF=""))
            self.assertEqual(good.stdout.strip().splitlines()[-1:], ["ok"], good.stdout + good.stderr)
            bad = run(["bash", PINS], dict(env, ADE_TERMINAL_REF="v9.9.9"))
            self.assertNotEqual(bad.returncode, 0)
            self.assertNotIn("ok", bad.stdout.splitlines())
            self.assertIn("ade-terminal v9.9.9, which is not a tag", bad.stderr)


class Checksum(unittest.TestCase):
    """d10_checksum"""

    def test_the_asset_is_the_appimage_for_the_machine(self):
        self.assertEqual(drill.asset_name("v1.2.3", "x86_64"), "Better.Terminal_1.2.3_amd64.AppImage")
        self.assertEqual(drill.asset_name("v1.2.3", "amd64"), "Better.Terminal_1.2.3_amd64.AppImage")
        self.assertEqual(drill.asset_name("v1.2.3", "aarch64"), "Better.Terminal_1.2.3_aarch64.AppImage")
        self.assertEqual(drill.asset_name("v1.2.3", "arm64"), "Better.Terminal_1.2.3_aarch64.AppImage")
        with self.assertRaises(drill.Refused): drill.asset_name("v1.2.3", "riscv64")

    def test_sums_are_read_as_sha256sum_writes_them(self):
        a, b = "a" * 64, "B" * 64
        self.assertEqual(drill.parse_sums(f"{a}  one.AppImage\n\n{b} *two.AppImage\nnot a line\n"),
                         {"one.AppImage": a, "two.AppImage": b.lower()})

    def test_a_matching_appimage_passes_and_any_other_is_refused(self):
        with tempfile.TemporaryDirectory() as t:
            f = os.path.join(t, "x.AppImage"); write(f, b"the app")
            good = drill.sha256(f)
            self.assertEqual(drill.check_sum(f, "x.AppImage", f"{good}  x.AppImage\n"), good)
            with self.assertRaisesRegex(drill.Refused, "sha256"):
                drill.check_sum(f, "x.AppImage", f"{'0' * 64}  x.AppImage\n")
            with self.assertRaisesRegex(drill.Refused, "not in the release's SHA256SUMS"):
                drill.check_sum(f, "x.AppImage", f"{good}  other.AppImage\n")
            with self.assertRaisesRegex(drill.Refused, "no SHA256SUMS"):
                drill.check_sum(f, "x.AppImage", None)

    def release(self, t, sums):
        """a stand-in release at file://<t>, as DRILL_ORG serves it: the app for this machine and maybe SHA256SUMS"""
        name = drill.asset_name(pin(), platform.machine())
        d = os.path.join(t, "ade-terminal", "releases", "download", pin()); os.makedirs(d)
        write(os.path.join(d, name), b"not the real app")
        if sums is not None: write(os.path.join(d, "SHA256SUMS"), sums(drill.sha256(os.path.join(d, name)), name))
        return {"DRILL_ORG": "file://" + t, "ADE_TERMINAL_REF": "", "TERMINAL_OUT": os.path.join(t, "out")}

    def test_the_drill_refuses_an_appimage_whose_sum_is_wrong(self):
        with tempfile.TemporaryDirectory() as t:
            got = run(["bash", SH], self.release(t, lambda s, n: f"{'0' * 64}  {n}\n"))
            self.assertNotEqual(got.returncode, 0)
            lines = got.stdout.strip().splitlines()
            self.assertTrue(any(re.match(r"FAIL release: .*sha256", l) for l in lines), got.stdout)
            for f in drill.FEATURES[1:]: self.assertIn(f"FAIL {f}: not run", got.stdout)
            self.assertNotEqual(lines[-1], "ok")
            self.assertTrue(os.path.isfile(os.path.join(t, "out", "terminal.log")))

    def test_the_drill_refuses_a_release_with_no_sums(self):
        with tempfile.TemporaryDirectory() as t:
            got = run(["bash", SH], self.release(t, None))
            self.assertNotEqual(got.returncode, 0)
            self.assertRegex(got.stdout, r"FAIL release: .*no SHA256SUMS")
            self.assertNotEqual(got.stdout.strip().splitlines()[-1], "ok")

    def test_the_drill_takes_an_appimage_whose_sum_matches(self):
        with tempfile.TemporaryDirectory() as t:
            got = run(["bash", SH], self.release(t, lambda s, n: f"{s}  {n}\n"))
            self.assertRegex(got.stdout, r"(?m)^ok release: ")
            self.assertNotEqual(got.stdout.strip().splitlines()[-1], "ok")   # a stand-in app goes no further


class StepReport(unittest.TestCase):
    """d10_logic: one line per feature, ok last only when every feature passed"""

    def test_every_feature_ok_ends_in_ok(self):
        r = drill.Report(["a", "b"])
        r.ok("a"); r.ok("b", "detail")
        self.assertEqual(r.finish(), ["ok a", "ok b: detail", "ok"])
        self.assertTrue(r.passed())

    def test_one_failure_and_there_is_no_ok(self):
        r = drill.Report(["a", "b"])
        r.ok("a"); r.fail("b", "the strip is on the left")
        self.assertEqual(r.finish(), ["ok a", "FAIL b: the strip is on the left"])
        self.assertFalse(r.passed())

    def test_a_feature_never_run_is_a_failure_not_a_skip(self):
        r = drill.Report(["a", "b"])
        r.ok("a")
        self.assertEqual(r.finish("the session ended"), ["ok a", "FAIL b: not run, the session ended"])

    def test_the_first_failure_stands(self):
        r = drill.Report(["a"])
        r.fail("a", "first"); r.ok("a")
        self.assertEqual(r.finish(), ["FAIL a: first"])

    def test_an_unknown_feature_is_a_bug_in_the_drill(self):
        with self.assertRaises(KeyError): drill.Report(["a"]).ok("b")

    def test_the_drill_reports_the_five_features_of_the_story(self):
        self.assertEqual(drill.FEATURES, ["release", "attach_pdf", "agent_strip", "hub_projects", "thoughts_popout", "reveal"])

    def test_a_reason_is_one_line(self):
        r = drill.Report(["a"]); r.fail("a", "two\nlines")
        self.assertEqual(r.finish(), ["FAIL a: two lines"])


class FileManagerRecord(unittest.TestCase):
    """d10_logic: what the stand-in file manager records, and what the drill reads from it"""

    def test_show_items_is_recorded_with_its_uris(self):
        line = filemanager.record("ShowItems", ["file:///tmp/a%20b/plan.md"], "")
        self.assertEqual(json.loads(line), {"method": "ShowItems", "uris": ["file:///tmp/a%20b/plan.md"], "startup_id": ""})

    def test_the_drill_reads_the_paths_it_was_asked_to_show(self):
        log = "\n".join([filemanager.record("ShowItems", ["file:///tmp/a%20b/plan.md", "https://example.invalid/x"], ""),
                         filemanager.record("ShowFolders", ["file:///tmp"], ""), "not json"])
        self.assertEqual(filemanager.shown(log), ["/tmp/a b/plan.md"])
        self.assertEqual(filemanager.opened(log), [])

    def test_a_uri_on_another_host_is_not_a_local_path(self):
        self.assertIsNone(filemanager.uri_path("file://other-host/tmp/x"))
        self.assertEqual(filemanager.uri_path("file://localhost/tmp/x"), "/tmp/x")

    def test_anything_opened_is_reported(self):
        log = filemanager.record("xdg-open", ["/tmp/plan.md"], "") + "\n" + filemanager.record("ShowItems", ["file:///tmp/plan.md"], "")
        self.assertEqual(filemanager.opened(log), ["xdg-open /tmp/plan.md"])

    def test_the_stand_in_owns_the_name_the_app_calls(self):
        self.assertEqual(filemanager.NAME, "org.freedesktop.FileManager1")
        self.assertEqual(filemanager.PATH, "/org/freedesktop/FileManager1")
        self.assertIn('<method name="ShowItems"><arg type="as" direction="in"/><arg type="s" direction="in"/>', filemanager.XML)

    def test_the_stand_in_registers_with_the_call_glib_has_not_deprecated(self):
        """PyGObject 3.56 (Ubuntu 26.04, GLib 2.88) warns on register_object, and the warning came before `ready`;
        GLib before 2.84 (Ubuntu 24.04) has only register_object"""
        class Old:
            def __init__(self): self.calls = []
            def register_object(self, *a): self.calls.append(("register_object",) + a); return 7
        class New(Old):
            def register_object(self, *a): raise AssertionError("deprecated call used")
            def register_object_with_closures2(self, *a): self.calls.append(("register_object_with_closures2",) + a); return 8
        call = lambda *a: None
        for conn, method, rid in ((New(), "register_object_with_closures2", 8), (Old(), "register_object", 7)):
            self.assertEqual(filemanager.register(conn, "iface", call), rid)
            self.assertEqual(conn.calls, [(method, filemanager.PATH, "iface", call, None, None)])

    def test_the_stand_in_xdg_open_records_and_opens_nothing(self):
        with tempfile.TemporaryDirectory() as t:
            log = os.path.join(t, "fm.log")
            got = run([os.path.join(BIN, "xdg-open"), "/tmp/plan.md"], {"TERMINAL_FM_LOG": log})
            self.assertEqual(got.returncode, 0)
            self.assertEqual(filemanager.opened(read(log)), ["xdg-open /tmp/plan.md"])


class StandIns(unittest.TestCase):
    """the stand-in claude and the stand-in hub"""

    def test_the_stand_in_claude_sends_the_hook_events_and_writes_an_edit(self):
        with tempfile.TemporaryDirectory() as t:
            t = os.path.realpath(t)   # the working folder as the process sees it (macOS's /var is /private/var)
            home, hub = os.path.join(t, "home"), os.path.join(t, "home", "hub")
            drill.make_hub(home)
            events = os.path.join(t, "events")
            rec = os.path.join(t, "hook"); write(rec, f"#!/bin/sh\ncat >> {events}; echo >> {events}\n"); os.chmod(rec, 0o755)
            os.makedirs(os.path.join(hub, ".claude"))
            hooks = {e: [{"matcher": "", "hooks": [{"type": "command", "command": '"${ADE_HOOK_BIN:-true}"', "timeout": 5}]}]
                     for e in ("SessionStart", "UserPromptSubmit", "Stop")}
            write(os.path.join(hub, ".claude", "settings.local.json"), json.dumps({"hooks": hooks}))
            got = run([os.path.join(BIN, "claude"), "--once"], {"HOME": home, "ADE_HOOK_BIN": rec, "CLAUDE_CONFIG_DIR": ""}, cwd=hub)
            self.assertEqual(got.returncode, 0, got.stderr)
            self.assertIn("stand-in claude", got.stdout)
            sent = [json.loads(l) for l in read(events).split("\n") if l.strip()]
            self.assertEqual([e["hook_event_name"] for e in sent], ["SessionStart", "UserPromptSubmit"])
            sid = sent[0]["session_id"]
            self.assertTrue(all(e["cwd"] == hub and e["session_id"] == sid for e in sent))
            tr = os.path.join(home, ".claude", "projects", hub.replace("/", "-").replace(".", "-"), sid + ".jsonl")
            self.assertEqual(sent[0]["transcript_path"], tr)
            rows = [json.loads(l) for l in read(tr).splitlines()]
            use = [c for r in rows if r.get("type") == "assistant" for c in r["message"]["content"] if c.get("type") == "tool_use"]
            res = [c for r in rows if r.get("type") == "user" and isinstance(r["message"]["content"], list)
                   for c in r["message"]["content"] if c.get("type") == "tool_result"]
            self.assertEqual(use[0]["name"], "Edit")
            self.assertEqual(use[0]["input"]["file_path"], os.path.join(home, "repos", "api", "README.md"))
            self.assertEqual(res[0]["tool_use_id"], use[0]["id"])
            self.assertIn("edited by the stand-in claude", read(os.path.join(home, "repos", "api", "README.md")))

    def test_the_stand_in_hub_names_its_projects_checkouts(self):
        with tempfile.TemporaryDirectory() as t:
            hub = drill.make_hub(t)
            self.assertTrue(os.path.isfile(os.path.join(hub, "ACCESS.md")))
            for p in drill.PROJECTS:
                access = read(os.path.join(hub, "projects", p, "ACCESS.md"))
                self.assertRegex(access, r"(?ms)^## Code\n\n\| Repo \| Checkout \|\n\|[-| ]+\|\n\| " + p + r" \| `~/repos/" + p + "` \\|")
                self.assertTrue(os.path.isdir(os.path.join(t, "repos", p, ".git")))
            self.assertTrue(os.path.isdir(os.path.join(hub, ".git")))
            self.assertTrue(os.path.isfile(os.path.join(hub, "notes", "plan.md")))

    def test_the_stand_in_default_app_is_registered_for_what_the_app_could_open(self):
        with tempfile.TemporaryDirectory() as t:
            recorder = os.path.join(ROOT, "drills", "terminal", "bin", "xdg-open")
            desktop = drill.default_app(t, recorder)
            entry = read(desktop)
            self.assertEqual(desktop, os.path.join(t, ".local", "share", "applications", drill.DEFAULT_APP))
            self.assertIn("[Desktop Entry]\n", entry)
            self.assertIn(f"Exec={recorder} %u\n", entry)
            self.assertIn("Type=Application\n", entry)
            listed = read(os.path.join(t, ".config", "mimeapps.list"))
            self.assertTrue(listed.startswith("[Default Applications]\n"))
            for mime in ("text/plain", "text/markdown", "inode/directory", "application/pdf", "x-scheme-handler/file"):
                self.assertIn(f"{mime}={drill.DEFAULT_APP}\n", listed)

    def test_the_xdg_open_stand_in_ignores_the_appimage_python_variables(self):
        with tempfile.TemporaryDirectory() as t:
            log = os.path.join(t, "fm.log")
            env = {"TERMINAL_FM_LOG": log, "PYTHONHOME": os.path.join(t, "nowhere"), "PYTHONPATH": t}
            r = run([os.path.join(ROOT, "drills", "terminal", "bin", "xdg-open"), "file:///tmp/x"], env=env)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(filemanager.opened(read(log)), ["xdg-open file:///tmp/x"])

    def test_the_stand_in_claude_ignores_the_appimage_python_variables(self):
        self.assertTrue(read(os.path.join(ROOT, "drills", "terminal", "bin", "claude")).startswith("#!/usr/bin/env -S python3 -I\n"))


# -- story D14: the terminal drill restarts once when tauri-driver loses the app ---------------------------------------

LOST = "no answer from tauri-driver: Remote end closed connection without response"
DROP = "[tauri-driver] Error serving connection: Connection reset by peer (os error 104)"


def stand_in_server(answer):
    """a local HTTP server in a thread, where tauri-driver would be: answer(handler) answers each request, or does not"""
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0)); answer(self)
        do_GET = do_DELETE = do_POST
        def log_message(self, *a): pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def closes(h):
    h.close_connection = True   # no status line, no headers: the connection just ends


def silent(h):
    time.sleep(3)   # longer than the request waits


def w3c_error(h):
    body = json.dumps({"value": {"error": "no such element", "message": "Welcome's Not now is not there", "stacktrace": ""}}).encode()
    h.send_response(404); h.send_header("Content-Type", "application/json; charset=utf-8")
    h.send_header("Content-Length", str(len(body))); h.end_headers(); h.wfile.write(body)


class FakeWD:
    def __init__(self): self.sent = []
    def keys(self, *chord): self.sent.append(chord)


class FakeTauriDriver(drive.Session):
    """a fake tauri-driver and the session it opens: no app, no WebDriver. What it logs on a lost connection is the
    drill's own (drive.Session.state): processes.log's last lines and which of the app and WebKitWebDriver run."""

    def __init__(self, t, log, n):
        super().__init__({}, {}, open(os.path.join(t, "processes.log"), "a"), os.path.join(t, "squashfs-root", "AppRun"), log, 99)
        self.n, self.opened, self.closed = n, False, False

    def open(self):
        self.opened = True; self.log(f"fake tauri-driver {self.n} started"); self.wd = FakeWD(); return self.wd

    def close(self):
        self.closed = True; self.log(f"fake tauri-driver {self.n} stopped"); self.logs.close()


class FakeDrive:
    """a fake Drive: start() raises the next of starts (None: it passes); a feature raises what fails gives it"""

    def __init__(self, starts, fails=None):
        self.starts, self.fails, self.calls, self.wd = list(starts), dict(fails or {}), [], None

    def start(self):
        self.calls.append("start"); e = self.starts.pop(0)
        if e: raise e

    def shot(self, what): self.calls.append("shot " + what)

    def __getattr__(self, name):
        if name not in drill.FEATURES[1:]: raise AttributeError(name)
        def feature():
            self.calls.append(name)
            if name in self.fails: raise self.fails[name]
            return "fine"
        return feature


class WaitingDrive(FakeDrive):
    """a fake Drive whose start waits, as Drive.start does, for a page read that raises the next of starts (None: the
    first terminal shows at once)"""

    def start(self):
        self.calls.append("start"); e = self.starts.pop(0)
        def read():
            self.calls.append("read")
            if e: raise e
            return "the first terminal"
        drive.wait(read, "the first terminal to show", 3, 0.1)


# a stand-in tauri-driver: an HTTP server on --port that answers POST /session as FAKE_TAURI_DRIVER says (drop: it
# closes the connection with no answer; w3c: a W3C error; ok: a session), and DELETE; no app, no WebDriver
FAKE_TAURI_DRIVER = r'''#!/usr/bin/env python3
import http.server, json, os, sys, threading
port, how = int(sys.argv[sys.argv.index("--port") + 1]), os.environ["FAKE_TAURI_DRIVER"]
threading.Timer(60, os._exit, (0,)).start()   # never outlives its test
class Handler(http.server.BaseHTTPRequestHandler):
    def answer(self, code, value):
        body = json.dumps({"value": value}).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if how == "drop": self.close_connection = True
        elif how == "w3c": self.answer(500, {"error": "session not created", "message": "the app did not start", "stacktrace": ""})
        else: self.answer(200, {"sessionId": "s1", "capabilities": {}})
    def do_DELETE(self): self.answer(200, None)
    def log_message(self, *a): print("[fake tauri-driver]", self.command, self.path, flush=True)
print("[fake tauri-driver] listening, " + how, flush=True)
http.server.HTTPServer(("127.0.0.1", port), Handler).serve_forever()
'''


class StandInTauriDriver(drive.Session):
    """the drill's own Session (open, state and close as they are) on the stand-in tauri-driver"""

    def __init__(self, t, log, how):
        script = os.path.join(t, "tauri-driver")
        if not os.path.exists(script): write(script, FAKE_TAURI_DRIVER); os.chmod(script, 0o755)
        super().__init__({"tauri-driver": script, "WebKitWebDriver": os.path.join(t, "WebKitWebDriver")},
                         dict(os.environ, FAKE_TAURI_DRIVER=how), open(os.path.join(t, "processes.log"), "a"),
                         os.path.join(t, "squashfs-root", "AppRun"), log, 99)

    def end(self):
        """for the test's cleanup: whatever of its own is still running, killed, and its log closed"""
        for _, p in self.procs.ps:
            if p.poll() is None: p.kill(); p.wait()
        self.logs.close()


def ended(pid):
    """the process is gone, or a zombie (it ended, and its new parent has not reaped it yet)"""
    st = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    return not st or st.startswith("Z")


# a member of a process group: on SIGTERM it notes it in argv[1].term and ends (runs), or ignores it (ignores-term);
# then it writes its pid to argv[1] and sleeps
MEMBER = r'''import os, signal, sys, time
def term(*_):
    open(sys.argv[1] + ".term", "w").close(); os._exit(0)
signal.signal(signal.SIGTERM, signal.SIG_IGN if sys.argv[2] == "ignores-term" else term)
with open(sys.argv[1] + ".tmp", "w") as f: f.write(str(os.getpid()))
os.rename(sys.argv[1] + ".tmp", sys.argv[1])
time.sleep(60)
'''


class LostConnection(unittest.TestCase):
    """story D14: no answer from tauri-driver is WDGone; only a drop during the start restarts, and only once.
    Story D15: a drop inside a wait, or while the session opens, restarts too, and a stop ends every group it started"""

    def setUp(self):
        self.t = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.t, True)
        write(os.path.join(self.t, "processes.log"), "[tauri-driver] listening\n" + DROP + "\n")

    def drill_run(self, starts, fails=None, d=None, session=FakeTauriDriver):
        """the drill after its setup (drive.run, then drive.finish), on fake tauri-drivers and a fake Drive"""
        out, sessions = [], []
        log = lambda msg, report=False: out.append(msg if report else "  " + msg)
        report, d = drill.Report(drill.FEATURES), FakeDrive(starts, fails) if d is None else d
        def new_session():
            sessions.append(session(self.t, log, len(sessions) + 1)); return sessions[-1]
        def prepare():
            report.ok("release", "a stand-in release"); return new_session, d
        why, said = drive.run(prepare, report, log)
        return types.SimpleNamespace(rc=drive.finish(log, report, why, said), out=out, drive=d, sessions=sessions)

    def report(self, got):
        return got.out[got.out.index("  report:") + 1:]

    def test_lost_connection_is_its_own_error(self):
        self.assertTrue(issubclass(drive.WDGone, drive.WDError))
        for answer, timeout in ((closes, 10), (silent, 0.5)):
            srv = stand_in_server(answer)
            try:
                with self.assertRaises(drive.WDGone, msg=answer.__name__) as got:
                    drive.WD(srv.server_port).req("POST", "/session/s1/element/e1/click", {}, timeout)
                self.assertTrue(str(got.exception).startswith("no answer from tauri-driver: "), got.exception)
                if answer is closes: self.assertEqual(str(got.exception), LOST)
            finally:
                srv.shutdown(); srv.server_close()
        with self.assertRaises(drive.WDGone):   # no server at all
            drive.WD(drive.free_port()).req("GET", "/status", timeout=5)
        srv = stand_in_server(w3c_error)
        try:
            with self.assertRaises(drive.WDError) as got:
                drive.WD(srv.server_port).req("POST", "/session/s1/element/e1/click", {})
            self.assertNotIsInstance(got.exception, drive.WDGone)
            self.assertEqual(str(got.exception), "no such element: Welcome's Not now is not there")
        finally:
            srv.shutdown(); srv.server_close()

    def test_start_restarts_once(self):
        got = self.drill_run([drive.WDGone(LOST), None])
        self.assertEqual([(s.opened, s.closed) for s in got.sessions], [(True, True), (True, True)], "tauri-driver started twice")
        self.assertLess(got.out.index("  fake tauri-driver 1 stopped"), got.out.index("  fake tauri-driver 2 started"))
        self.assertEqual(got.drive.calls[:2], ["start", "start"])
        self.assertEqual(sorted(got.drive.calls[2:]), sorted(drill.FEATURES[1:]), "every feature once")
        self.assertEqual(self.report(got), ["ok release: a stand-in release"] + [f"ok {f}: fine" for f in drill.FEATURES[1:]] + ["ok"])
        self.assertEqual(got.rc, 0)

    def test_restart_is_said(self):
        sleep, root = shutil.which("sleep"), os.path.join(self.t, "squashfs-root")
        app = subprocess.Popen([os.path.join(root, "usr", "bin", "better-terminal"), "30"], executable=sleep)
        wkd = subprocess.Popen(["/usr/bin/WebKitWebDriver", "30"], executable=sleep)
        for p in (app, wkd): self.addCleanup(p.wait); self.addCleanup(p.kill)
        got = self.drill_run([drive.WDGone(LOST), None])
        said = f"restarted once: tauri-driver lost the connection at the start ({LOST})"
        self.assertEqual([l for l in got.out if l.startswith("restarted once")], [said])
        self.assertEqual(got.out[got.out.index("  report:") - 1], said, "the line comes just before the report")
        self.assertEqual(got.out[-1], "ok")
        restart = got.out.index("  fake tauri-driver 2 started")
        before = got.out[:restart]
        self.assertIn(f"  tauri-driver lost the connection at the start: {LOST}", before)
        self.assertIn("  the last 2 lines of processes.log:", before)
        self.assertIn("    " + DROP, before)
        self.assertIn(f"  the app: running (pid {app.pid})", before)
        self.assertTrue(any(l.startswith("  WebKitWebDriver: running (pid ") and str(wkd.pid) in l for l in before), before)

    def test_second_drop_fails(self):
        again = "no answer from tauri-driver: [Errno 104] Connection reset by peer"
        got = self.drill_run([drive.WDGone(LOST), drive.WDGone(again), None])
        self.assertEqual(len(got.sessions), 2, "no third start")
        self.assertTrue(all(s.closed for s in got.sessions))
        self.assertEqual(got.drive.calls, ["start", "start"])
        self.assertEqual(self.report(got), ["ok release: a stand-in release"] + [
            f"FAIL {f}: not run, tauri-driver lost the connection at the start twice ({again})" for f in drill.FEATURES[1:]])
        self.assertNotIn("ok", got.out)
        self.assertEqual(got.rc, 1)
        self.assertEqual(got.out.count("  the app: not running"), 2, "each drop is in the log")

    def test_only_a_drop_at_the_start_restarts(self):
        answer = drive.WDError("no such element: Welcome's Not now is not there")
        ran_out = drive.Stop("the first terminal to show (waited 90s)")
        for starts, fails, why in (([answer], {}, f"the drill hit WDError: {answer}"), ([ran_out], {}, str(ran_out))):
            got = self.drill_run(starts, fails)
            self.assertEqual(len(got.sessions), 1, why)
            self.assertEqual(got.drive.calls, ["start"])
            self.assertEqual(self.report(got), ["ok release: a stand-in release"] + [f"FAIL {f}: not run, {why}" for f in drill.FEATURES[1:]])
            self.assertFalse([l for l in got.out if "restart" in l], why)
            self.assertEqual(got.rc, 1)
        got = self.drill_run([None], {"attach_pdf": drive.WDGone(LOST)})   # a drop during a feature
        self.assertEqual(len(got.sessions), 1)
        self.assertEqual(got.drive.calls.count("start"), 1)
        self.assertEqual(sorted(c for c in got.drive.calls[1:] if not c.startswith("shot")), sorted(drill.FEATURES[1:]))
        self.assertIn("shot FAIL-attach_pdf", got.drive.calls)
        self.assertEqual(got.sessions[0].wd.sent, [("",)], "Escape after the failed feature")
        self.assertEqual(self.report(got), ["ok release: a stand-in release"] + [
            f"FAIL {f}: {LOST}" if f == "attach_pdf" else f"ok {f}: fine" for f in drill.FEATURES[1:]])
        self.assertFalse([l for l in got.out if "restart" in l])
        self.assertEqual(got.rc, 1)

    # -- story D15: every drop at the start restarts --------------------------------------------------------------------

    def test_wait_lets_a_drop_through(self):
        calls = []
        def gone(): calls.append("read"); raise drive.WDGone(LOST)
        with self.assertRaises(drive.WDGone) as got:
            drive.wait(gone, "the first terminal to show", 2, 0.05)
        self.assertEqual(str(got.exception), LOST)
        self.assertEqual(calls, ["read"], "no polling after a drop")
        answers = [drive.WDError("no such element: not yet"), "the first terminal"]
        def later():
            v = answers.pop(0)
            if isinstance(v, Exception): raise v
            return v
        self.assertEqual(drive.wait(later, "the first terminal to show", 5, 0.05), "the first terminal", "a W3C error is retried")
        self.assertEqual(answers, [])

    def test_drop_in_a_wait_restarts(self):
        got = self.drill_run(None, d=WaitingDrive([drive.WDGone(LOST), None]))
        self.assertEqual([(s.opened, s.closed) for s in got.sessions], [(True, True), (True, True)], "tauri-driver started twice")
        self.assertLess(got.out.index("  fake tauri-driver 1 stopped"), got.out.index("  fake tauri-driver 2 started"))
        self.assertEqual(got.drive.calls[:4], ["start", "read", "start", "read"], "one read in each start: no polling after the drop")
        self.assertEqual(sorted(got.drive.calls[4:]), sorted(drill.FEATURES[1:]), "every feature once")
        self.assertIn(f"restarted once: tauri-driver lost the connection at the start ({LOST})", got.out)
        self.assertEqual(self.report(got), ["ok release: a stand-in release"] + [f"ok {f}: fine" for f in drill.FEATURES[1:]] + ["ok"])
        self.assertEqual(got.rc, 0)

    def stand_in_run(self, *hows):
        """drill_run on the stand-in tauri-driver, one session per how; whatever a session leaves running is killed"""
        made = []
        def session(t, log, n):
            made.append(StandInTauriDriver(t, log, hows[n - 1])); self.addCleanup(made[-1].end); return made[-1]
        return self.drill_run(None, d=FakeDrive([None]), session=session)

    def test_drop_while_opening_restarts(self):
        got = self.stand_in_run("drop", "ok")
        self.assertEqual(len(got.sessions), 2, "tauri-driver started twice")
        self.assertEqual(got.drive.calls[:1], ["start"], "the start ran once, in the second session")
        self.assertEqual(sorted(got.drive.calls[1:]), sorted(drill.FEATURES[1:]), "every feature once")
        self.assertTrue(any(l.startswith("  tauri-driver lost the connection at the start: no answer from tauri-driver: ") for l in got.out), got.out)
        said = [l for l in got.out if l.startswith("restarted once: ")]
        self.assertEqual(len(said), 1, got.out)
        self.assertTrue(said[0].startswith("restarted once: tauri-driver lost the connection at the start (no answer from tauri-driver: "), said)
        self.assertEqual(got.out[got.out.index("  report:") - 1], said[0], "the line comes just before the report")
        self.assertEqual(self.report(got), ["ok release: a stand-in release"] + [f"ok {f}: fine" for f in drill.FEATURES[1:]] + ["ok"])
        self.assertEqual(got.rc, 0)
        self.assertTrue(all(p.poll() is not None for s in got.sessions for _, p in s.procs.ps), "each stand-in tauri-driver stopped")
        got = self.stand_in_run("w3c", "ok")   # a W3C error answer: one session, and the report as today
        why = "WebDriver could not start the app: session not created: the app did not start"
        self.assertEqual(len(got.sessions), 1)
        self.assertEqual(got.drive.calls, [])
        self.assertEqual(self.report(got), ["ok release: a stand-in release"] + [f"FAIL {f}: not run, {why}" for f in drill.FEATURES[1:]])
        self.assertFalse([l for l in got.out if "restart" in l])
        self.assertEqual(got.rc, 1)

    def test_stop_ends_the_group(self):
        member = os.path.join(self.t, "member.py"); write(member, MEMBER)
        alone, stubborn = os.path.join(self.t, "alone.pid"), os.path.join(self.t, "stubborn.pid")
        procs, out = drive.Procs(), open(os.path.join(self.t, "groups.log"), "w"); self.addCleanup(out.close)
        # a leader that exits at once and leaves its child running; a leader that SIGTERM ends, whose child ignores it;
        # and a group already gone
        groups = [procs.start("leader gone", ["sh", "-c", '"$@" &', "sh", sys.executable, member, alone, "runs"], None, out),
                  procs.start("member ignores SIGTERM", ["sh", "-c", '"$@" & wait', "sh", sys.executable, member, stubborn, "ignores-term"], None, out),
                  procs.start("already gone", ["true"], None, out)]
        pids = {}
        def end():   # the test's own cleanup: only a process still in a group this test started
            for pid in pids.values():
                try:
                    if os.getpgid(pid) in [p.pid for p in groups]: os.kill(pid, signal.SIGKILL)
                except OSError: pass
            for p in groups:
                if p.poll() is None: p.kill()
                p.wait()
        self.addCleanup(end)
        until = time.time() + 10
        while time.time() < until and not (os.path.exists(alone) and os.path.exists(stubborn)): time.sleep(0.05)
        pids = {k: int(read(f)) for k, f in (("alone", alone), ("stubborn", stubborn))}
        groups[0].wait(5); groups[2].wait(5)
        self.assertTrue(not ended(pids["alone"]) and not ended(pids["stubborn"]), "both members run before the stop")
        procs.stop()
        until = time.time() + 5
        while time.time() < until and not all(ended(pid) for pid in pids.values()): time.sleep(0.05)
        self.assertEqual({k: ended(pid) for k, pid in pids.items()}, {"alone": True, "stubborn": True}, "no member survives the stop")
        self.assertTrue(os.path.exists(alone + ".term"), "SIGTERM first, to a group whose leader had gone too")
        self.assertTrue(all(p.poll() is not None for p in groups), "no leader survives the stop")


if __name__ == "__main__":
    unittest.main()
