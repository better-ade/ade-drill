"""Tests of the golden-path drill's own parts (story D3). No network, no account: the drill itself is the end-to-end run."""
import importlib.util, json, os, shutil, subprocess, sys, tempfile, time, unittest, urllib.error, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
G = os.path.join(ROOT, "drills", "golden")
FAKES = os.path.join(ROOT, "tests", "fakes")
sys.path.insert(0, G)
import screens  # noqa: E402

TOKEN = "123456789:test-stand-in-token"
CHROMIUM = "Install Chromium for the agents' browser (about 150 MB)? This runs: npx -y @playwright/mcp@0.0.84 install-browser --with-deps chromium [y/N]"


def golden_run():
    """drills/golden/run.py, loaded by its path (as the raw drill loads it)"""
    spec = importlib.util.spec_from_file_location("golden_run", os.path.join(G, "run.py"))
    run = importlib.util.module_from_spec(spec); spec.loader.exec_module(run); return run


PICK = ["› 1) account  your Claude account", "  2) key      an API key", "  ↑/↓ to move, Enter to pick; or type a number or a name"]


def picker(question, typed):
    """a picker as ade 0.2.22 draws it: the items, the hint and the question, again after each key typed"""
    return [l for i in range(len(typed) + 1) for l in PICK + [("%s: %s" % (question, typed[:i])).rstrip()]]


WIZ = "Ctrl-C: stop (ade setup comes back here)"   # the end of every screen of ade's set-up wizard (A60, story D11)


def page(bar, lines, rows=24, nl=b"\r\n"):
    """a screen of ade's set-up wizard as it comes (wiz_page): a new line per row of the window, ESC[H ESC[J, the title
    bar, then the lines"""
    head = nl * rows + b"\x1b[H\x1b[J\x1b[7m " + ("%-*s%s" % (78 - len(bar), "ADE set-up", bar)).encode() + b" \x1b[0m" + nl
    return head + b"".join(l.encode() + nl for l in lines)


def wizard_run(rows=24, nl=b"\r\n", redraws=False):
    """the wizard's welcome, two steps and its end, as one recording (redraws: each of the picker's frames was caught,
    not only its last)"""
    welcome = ["", " \x1b[36m  ███   ████   █████\x1b[0m", "", "ADE set-up guide (ade setup): 7 steps from nothing to a working hub",
               "  [ ] 1. Claude Code            not installed", "", "\x1b[2mEnter: start   %s\x1b[0m" % WIZ]
    one = [" \x1b[1m› Claude\x1b[0m  \x1b[2m· Sign in\x1b[0m", "", "\x1b[1mClaude Code\x1b[0m", "", "Claude Code is not installed. Install it now? [y/N] yes",
           "⠋ Installing Claude Code  0s", "⠙ Installing Claude Code  1s", "  ✓ checked: Claude Code is installed", "", "\x1b[2mEnter: next   %s\x1b[0m" % WIZ]
    frames = picker("How do you use Claude? [account]", "account")
    two = [" ✓ Claude  \x1b[1m› Sign in\x1b[0m", "", "\x1b[1mSign in to Claude\x1b[0m", ""] + (frames if redraws else frames[-len(PICK) - 1:])
    two += ["Login successful.", "", "\x1b[2mEnter: next   %s\x1b[0m" % WIZ]
    end = [" ✓ Claude  ✓ Sign in", "", "\x1b[1mYou are set up\x1b[0m", "", "All set: your hub drill-hub is ready (~/hubs/drill-hub)."]
    return page("Welcome", welcome, rows, nl) + page("Step 1 of 7", one, rows, nl) + page("Step 2 of 7", two, rows, nl) + page("Done", end, rows, nl)


def ended(t, timeout=15):
    """the program's exit code, without Term.wait's race (seen with story D8, not what these tests are about): on macOS
    the terminal closes when a session leader ends, a moment before its exit status is there, and Term.wait looks once"""
    end = time.time() + timeout
    while time.time() < end:
        if not t.read(0.2): time.sleep(0.05)
        p, st = os.waitpid(t.pid, os.WNOHANG)
        if p: return os.waitstatus_to_exitcode(st)
    raise AssertionError("the program did not end within %d s" % timeout)


class Screens(unittest.TestCase):
    def test_clean_replaces_what_differs_between_runs(self):
        raw = b"\x1b[1mok\x1b[0m  ade 0.2.7\r\nsynced: db20b70 sync 2026-11-23 14:06\r\nanthropic: ready (3s)\r\n/tmp/w/home/hubs/x pid 4711 \r\n"
        t = screens.clean(screens.plain(raw), [("/tmp/w/home", "/Users/you")])
        self.assertEqual(t, "ok  ade <version>\nsynced: <commit> sync <date> <time>\nanthropic: ready (Ns)\n/Users/you/hubs/x pid <pid>\n")

    def test_clean_drops_spinner_frames(self):
        # story D9: ade 0.2.22 shows a spinner while a step runs, and how many frames a run catches differs every run
        # a spinner starts on a line of its own, and a step done before its first frame shows none (CI run 48295530184)
        spun = "Name for your hub: drill-hub\n\n⠋ gh repo  0s\n⠙ gh repo  0s\n⠹ bin/init  12s\nhub drill-hub created\n"
        none = "Name for your hub: drill-hub\nhub drill-hub created\n"
        self.assertEqual(screens.clean(spun, []), none)
        self.assertEqual(screens.clean(none, []), none)
        # a blank line of the screen's own stays: before a spinner's line, and anywhere else
        own = "Owner: Drill Owner\n\n\n⠋ bin/sync  0s\nsynced\n\nnext\n"
        self.assertEqual(screens.clean(own, []), "Owner: Drill Owner\n\nsynced\n\nnext\n")

    def test_clean_keeps_a_pickers_last_frame(self):
        # story D9: a picker draws itself again on each key (8 frames for "account"); only the last is the screen
        text = "\n".join(["Step 2 of 7: Sign in to Claude"] + picker("How do you use Claude? [account]", "account") + ["checked"]) + "\n"
        self.assertEqual(screens.clean(text, []), "\n".join(["Step 2 of 7: Sign in to Claude"] + PICK + ["How do you use Claude? [account]: account", "checked"]) + "\n")
        # a first frame caught half drawn is the same question: it goes too
        half = [PICK[0], PICK[-1], "Kind of teammate (1-2):"] + picker("Kind of teammate (1-2)", "1")
        self.assertEqual(screens.clean("\n".join(half) + "\n", []), "\n".join(PICK + ["Kind of teammate (1-2): 1"]) + "\n")
        # two questions one after the other (the same items, even) are two pickers: both stay
        two = picker("How do you use Claude? [account]", "ac") + picker("Kind of teammate (1-2)", "1")
        self.assertEqual(screens.clean("\n".join(two) + "\n", []),
                         "\n".join(PICK + ["How do you use Claude? [account]: ac"] + PICK + ["Kind of teammate (1-2): 1"]) + "\n")

    def test_clean_keeps_a_plain_numbered_list(self):
        # story D9: a list with no picker's hint line under it is text, even when it is shown twice
        text = "Pick one:\n  1) account\n  2) key\nPick one: 1\n  1) account\n  2) key\nPick one: 2\nok\n"
        self.assertEqual(screens.clean(text, []), text)

    def test_split_guide_names_each_step_and_the_end(self):
        text = "header\n  [ ] 1. Claude Code\nStep 1 of 6: Claude Code\na\nStep 6 of 6: Telegram (optional)\nb\n\nAll set: your hub\nnext: type ade\n"
        self.assertEqual([n for n, _ in screens.split_guide(text)], ["guide-0-start", "guide-1-claude-code", "guide-6-telegram-optional", "guide-9-end"])
        self.assertIn("All set", screens.split_guide(text)[-1][1])

    def test_wizard_screens_stable(self):
        # story D11: ade 0.2.24's wizard (A60) starts each screen with a new line per row of the window, then ESC[H ESC[J.
        # Each page is a screen of its own, recorded as the person sees it: its title bar first, nothing of the clear.
        # Two runs that differ in the clear (another window height, its line ends) and in how many of a picker's
        # redraws they caught give the same golden text
        a, b = wizard_run(), wizard_run(rows=40, nl=b"\n", redraws=True)
        parts = [[(n, screens.clean(screens.plain(r[s:e]), [])) for n, s, e in screens.wizard_parts(r)] for r in (a, b)]
        self.assertEqual(parts[0], parts[1])
        self.assertEqual([n for n, _ in parts[0]], ["guide-0-start", "guide-1-claude-code", "guide-2-sign-in-to-claude", "guide-9-end"])
        for n, t in parts[0]:
            self.assertRegex(t.split("\n")[0], r"^ ADE set-up +(Welcome|Step \d of 7|Done)$", n)
            self.assertNotIn("\n\n\n", t, n)
        self.assertIn("Claude Code\n\nClaude Code is not installed. Install it now? [y/N] yes\n  ✓ checked", parts[0][1][1])
        # the whole guide as one text too: a clear between two screens is one blank line, however tall the window
        self.assertEqual(screens.clean(screens.plain(a), []), screens.clean(screens.plain(b), []))
        self.assertIn("comes back here)\n\n ADE set-up", screens.clean(screens.plain(a), []))

    def test_report_counts_a_wizard_screen_as_a_screen(self):
        # story D11: a wizard screen's last line (Enter: ...) ends a screen; it is not a question. The screen is listed with its time
        r = wizard_run(); n, s, e = screens.wizard_parts(r)[0]; welcome = screens.clean(screens.plain(r[s:e]), [])
        self.assertEqual(screens.questions_of(welcome), [])
        rep = screens.report("linux", "ade 0.2.24", [("ok", "install", "", 1.0)], [("02-" + n, welcome, 2.5)], [], [])
        for want in ("| Screens the person sees | 1 |", "| Questions asked | 0 |", "| 02-guide-0-start | 2.5 | "):
            self.assertIn(want, rep)

    def test_questions_with_their_defaults(self):
        q = screens.questions_of("Install it now? [y/N] y\nSet up now? [Y/n] \nKind of teammate (1-13): 1\nHow do you use Claude? [account]: \nBot token (hidden; Enter skips): \nPress Enter when done (or type later): \n")
        self.assertEqual([(d, k) for _, d, k in q], [("no", "yes/no"), ("yes", "yes/no"), ("", "pick one of 13"), ("account", "choice"), ("", "hidden text"), ("", "Enter")])

    def test_compare_fails_on_a_change_of_wording_until_updated(self):
        d = tempfile.mkdtemp(); out, gold = os.path.join(d, "out"), os.path.join(d, "gold"); os.makedirs(out)
        try:
            with open(os.path.join(out, "01-a.txt"), "w") as f: f.write("Your hub is ready\n")
            self.assertEqual(screens.compare(out, gold, True), [])            # written on purpose
            self.assertEqual(screens.compare(out, gold, False), [])           # the same wording
            with open(os.path.join(out, "01-a.txt"), "w") as f: f.write("Your hub is set\n")
            bad = screens.compare(out, gold, False)
            self.assertEqual(len(bad), 1); self.assertIn("01-a.txt", bad[0]); self.assertTrue(os.path.isfile(os.path.join(out, "01-a.diff")))
            with open(os.path.join(out, "02-b.txt"), "w") as f: f.write("new\n")
            self.assertEqual(len(screens.compare(out, gold, False)), 2)       # a screen the golden files do not have
        finally: shutil.rmtree(d)

    def test_report_lists_what_to_polish(self):
        scr = [("01-guide", "Welcome to your hub\nYour turn: open a second terminal window and type:\n  /telegram:access policy allowlist\n" + "x" * 81 + "\nTraceback (most recent call last)\nInstall it now? [y/N] y\n", 2.0),
               ("02-phone", "your bot: " + "y" * 200 + "\n", None)]
        r = screens.report("macos", "ade 0.0.0", [("ok", "install", "", 1.0), ("pending", "pairing", "G4: not built", None)], scr, ["hub", "allowlist"], [])
        for want in ("| Questions asked | 1 |", "open a second terminal", "type a slash command", "| hub | 01-guide |", "| allowlist | 01-guide |",
                     "| 01-guide | 81 |", "Traceback", "- **pairing**: G4: not built", "| Install it now? | no | yes/no |"):
            self.assertIn(want, r)
        self.assertNotIn("| 02-phone | 2", r)   # what the phone shows is not held to 80 columns


class StandIns(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def call(self, api, path, data=None, ctype="application/json"):
        req = urllib.request.Request(api + path, data=data, headers={"Content-Type": ctype} if data else {})
        try:
            with urllib.request.urlopen(req, timeout=10) as r: return r.status, json.load(r)
        except urllib.error.HTTPError as e: return e.code, json.load(e)

    def test_bot_api_and_phone(self):
        p = subprocess.Popen([sys.executable, os.path.join(G, "fakes", "botapi.py"), self.d, TOKEN, "42"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            end = time.time() + 10
            while not os.path.exists(os.path.join(self.d, "port")) and time.time() < end: time.sleep(0.05)
            api = "http://127.0.0.1:" + open(os.path.join(self.d, "port")).read().strip(); bot = "/bot" + TOKEN
            self.assertEqual(self.call(api, "/botwrong/getUpdates")[0], 401)   # another token is refused, as Telegram does
            self.call(api, "/phone/say", json.dumps({"text": "fix X"}).encode())
            up = self.call(api, bot + "/getUpdates?timeout=0")[1]["result"]
            self.assertEqual((up[0]["message"]["text"], up[0]["message"]["from"]["id"]), ("fix X", 42))
            self.assertEqual(self.call(api, bot + "/getUpdates?timeout=0&offset=%d" % (up[0]["update_id"] + 1))[1]["result"], [])   # confirmed
            self.call(api, bot + "/sendMessage", json.dumps({"chat_id": "42", "text": "Done"}).encode())
            png = b"\x89PNG\r\n\x1a\n" + b"0" * 600
            body = b'--B\r\nContent-Disposition: form-data; name="chat_id"\r\n\r\n42\r\n--B\r\nContent-Disposition: form-data; name="caption"\r\n\r\nproof\r\n' \
                   b'--B\r\nContent-Disposition: form-data; name="photo"; filename="a.png"\r\nContent-Type: image/png\r\n\r\n' + png + b"\r\n--B--\r\n"
            self.assertTrue(self.call(api, bot + "/sendPhoto", body, "multipart/form-data; boundary=B")[1]["ok"])
            sent = [json.loads(l) for l in open(os.path.join(self.d, "sent.jsonl"))]
            self.assertEqual((sent[0]["method"], sent[0]["text"]), ("sendMessage", "Done"))
            self.assertEqual((sent[1]["method"], sent[1]["png"], sent[1]["bytes"], sent[1]["caption"]), ("sendPhoto", True, len(png), "proof"))
            who = [json.loads(l)["who"] for l in open(os.path.join(self.d, "phone.jsonl"))]
            self.assertEqual(who, ["you", "your bot", "your bot"])
        finally: p.terminate(); p.wait()

    def test_guard_fails_and_records_a_call(self):
        log = os.path.join(self.d, "guard.log"); link = os.path.join(self.d, "security"); os.symlink(os.path.join(G, "fakes", "guard"), link)
        p = subprocess.run([link, "find-generic-password", "-s", "x"], env={"DRILL_GUARD": log, "PATH": "/usr/bin:/bin"}, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(p.returncode, 97); self.assertEqual(open(log).read().strip(), "security find-generic-password -s x")

    def test_gh_stand_in_refuses_a_call_it_does_not_know(self):
        env = {"DRILL_GH": os.path.join(self.d, "gh"), "PATH": "/usr/bin:/bin"}
        p = subprocess.run([os.path.join(G, "fakes", "gh"), "auth", "token"], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(p.returncode, 1); self.assertEqual(p.stdout, b"")
        self.assertNotEqual(subprocess.run([os.path.join(G, "fakes", "gh"), "auth", "status"], env=env).returncode, 0)   # not signed in yet

    def test_claude_stand_in_signs_in_only_after_auth_login(self):
        env = {"HOME": self.d, "PATH": os.environ["PATH"]}; c = [sys.executable, os.path.join(G, "fakes", "claude")]
        self.assertEqual(subprocess.run(c + ["auth", "status"], env=env).returncode, 1)
        self.assertEqual(subprocess.run(c + ["auth", "login"], env=env, stdout=subprocess.DEVNULL).returncode, 0)
        self.assertEqual(subprocess.run(c + ["auth", "status"], env=env).returncode, 0)
        out = subprocess.run(c + ["-p"], env=env, input=b"Reply with the word READY and nothing else.\n", stdout=subprocess.PIPE).stdout
        self.assertEqual(out.strip(), b"READY")


class Fixture(unittest.TestCase):
    def test_fails_before_the_fix_and_passes_after_it(self):
        d = tempfile.mkdtemp(); repo = os.path.join(d, "calc")
        try:
            shutil.copytree(os.path.join(G, "fixture"), repo, ignore=shutil.ignore_patterns("__pycache__")); cmd = [sys.executable, "-m", "unittest", "discover", "-s", "tests"]
            self.assertNotEqual(subprocess.run(cmd, cwd=repo, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode, 0)
            env = dict(os.environ, DRILL_STATE=d, DRILL_MODEL=os.path.join(G, "model"))
            p = subprocess.run(["bash", os.path.join(G, "model", "builder.sh")], cwd=repo, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            self.assertEqual(p.returncode, 0, p.stdout)
            self.assertEqual(open(os.path.join(d, "focus-done")).read().strip(), "pass: python3 -m unittest discover -s tests")
            self.assertIn("OK", open(os.path.join(d, "review.txt")).read())
        finally: shutil.rmtree(d)


class Golden(unittest.TestCase):
    def test_every_target_has_its_transcripts_and_they_are_clean(self):
        for target in ("macos", "linux", "computer"):
            d = os.path.join(G, "transcripts", target); names = sorted(os.listdir(d))
            self.assertTrue(any("guide-4-your-hub" in n for n in names) and any("phone" in n for n in names), target)
            for n in names:
                t = open(os.path.join(d, n)).read()
                self.assertNotIn("\x1b", t, n); self.assertNotIn("ade-golden.", t, n); self.assertNotIn("stand-in-token", t, n)

    def test_golden_files_current(self):
        # story D11: since ade 0.2.24 (A60) the guide is its set-up wizard, from the install's own terminal: the golden
        # screens are the wizard's pages (taken from a CI run of the golden job), each with its title bar first
        import re
        for target in ("linux", "macos"):
            d = os.path.join(G, "transcripts", target); names = sorted(os.listdir(d))
            def first(n): return open(os.path.join(d, n)).read().split("\n")[0]
            def has(suffix): return [n for n in names if n.endswith(suffix)]
            self.assertEqual(len(has("-install.txt")), 1, target); self.assertNotIn("ADE set-up", open(os.path.join(d, has("-install.txt")[0])).read())
            self.assertEqual(len(has("-guide-0-start.txt")), 1, target); start = has("-guide-0-start.txt")[0]
            self.assertRegex(first(start), r"^ ADE set-up +Welcome$", target)
            self.assertIn("Enter: start   " + WIZ, open(os.path.join(d, start)).read(), target)
            steps = [n for n in names if re.search(r"-guide-[1-7]-", n)]
            self.assertGreaterEqual(len(steps), 4, target)
            for n in steps: self.assertRegex(first(n), r"^ ADE set-up +Step [1-7] of 7$", "%s/%s" % (target, n))
            self.assertEqual(len(has("-guide-9-end.txt")), 1, target)
            self.assertRegex(first(has("-guide-9-end.txt")[0]), r"^ ADE set-up +(Done|Not finished)$", target)

    def test_pending_steps_name_a_story_the_drill_story_lists(self):
        story = open(os.path.join(ROOT, "docs", "stories", "D3-golden-path-drill.md")).read()
        src = open(os.path.join(G, "run.py")).read()
        import re
        refs = set(re.findall(r'"((?:G\d+|A\d+)) \(', src))
        self.assertTrue(refs)
        for r in refs: self.assertIn(r, story, "%s is pending in the drill and not in the story" % r)


class Answer(unittest.TestCase):
    """story D8: a yes/no is one key, and Enter only where a line prompt still waits for it (tests/fakes/ask.py asks)"""

    def setUp(self):
        self.d = tempfile.mkdtemp(); self.got = os.path.join(self.d, "got.json"); self.terms = []; self.drills = []

    def tearDown(self):
        for t in self.terms + [t for d in self.drills for t in d.terms]: t.close()
        shutil.rmtree(self.d, ignore_errors=True)

    def read_got(self):
        with open(self.got) as f: return json.load(f)

    def asker(self, asks):
        """the fake on a terminal of its own, as the drill's Term runs a program"""
        ask = os.path.join(self.d, "ask.json")
        with open(ask, "w") as f: json.dump(asks, f)
        env = {"PATH": os.environ["PATH"], "HOME": self.d, "TERM": "xterm-256color", "LANG": "C.UTF-8", "FAKE_ASK": ask, "FAKE_GOT": self.got}
        t = golden_run().Term([sys.executable, os.path.join(FAKES, "ask.py")], self.d, env); self.terms.append(t); return t

    def drill(self, asks, installer=None):
        """a Drill with stand-ins only: `curl` prints the installer when one is given, else `ade setup` is the fake"""
        run = golden_run(); run.ADE_REF = ""; run.Term.wait = ended   # this load of run.py only
        d = run.Drill.__new__(run.Drill); self.drills.append(d)
        d.work = tempfile.mkdtemp(dir=self.d); d.home = os.path.join(d.work, "home"); b = os.path.join(d.work, "bin")
        os.makedirs(d.home); os.makedirs(b); d.terms = []; d.shown = []
        ask = os.path.join(d.work, "ask.json"); inst = os.path.join(d.work, "install.sh")
        with open(ask, "w") as f: json.dump(asks, f)
        with open(inst, "w") as f: f.write(installer or "")
        name, body = ("curl", 'cat "$FAKE_INSTALLER"') if installer is not None else ("ade", 'exec "$FAKE_PY" "$FAKE_ASKER"')
        with open(os.path.join(b, name), "w") as f: f.write("#!/bin/sh\n" + body + "\n")
        os.chmod(os.path.join(b, name), 0o755)
        d.env = {"HOME": d.home, "PATH": ":".join((b, os.path.join(d.home, ".local", "bin"), "/usr/bin", "/bin")), "TERM": "xterm-256color",
                 "LANG": "C.UTF-8", "FAKE_PY": sys.executable, "FAKE_ASKER": os.path.join(FAKES, "ask.py"), "FAKE_ASK": ask,
                 "FAKE_GOT": self.got, "FAKE_INSTALLER": inst}
        return run, d

    def test_answer_sends_one_key(self):
        t = self.asker([["key", "Install it now? [y/N]"]])
        t.expect("[y/N]", 10); t0 = time.time(); t.answer("y")
        self.assertLess(time.time() - t0, 1.5)            # the program's "yes" and new line came at once: no Enter
        self.assertEqual(ended(t), 0)
        self.assertEqual(self.read_got(), ["y", ""])   # the key, and nothing left in the terminal

    def test_answer_falls_back_to_enter(self):
        t = self.asker([["line", "Install it now? [y/N]"]])
        t.expect("[y/N]", 10); t0 = time.time(); t.answer("y")
        self.assertGreaterEqual(time.time() - t0, 1.5)    # a line prompt only echoes the key: Enter after the wait
        self.assertEqual(ended(t), 0)
        self.assertEqual(self.read_got(), ["y\n", ""])

    def test_no_leftover_enter(self):
        # the 2026-12-08 run: Chromium (no rule: Enter), the viewer extras (n), then Claude Code (y), each on one key
        asks = [["key", CHROMIUM], ["key", "Install bat now? [y/N]"], ["key", "Claude Code is not installed. Install it now? [y/N]"]]
        t = self.asker(asks)
        for (_, q), a in zip(asks, ("", "n", "y")): t.expect(q, 10); t.answer(a)
        self.assertEqual(ended(t), 0)
        self.assertEqual(self.read_got(), ["\n", "n", "y", ""])   # the third its own y, not a leftover Enter ("no")

    def test_golden_install_answers_node(self):
        # the release's installer stops at node's question on Linux (ade-cli 0.2.22, A53); on macOS (Homebrew) it does not ask
        installer = ('"$FAKE_PY" "$FAKE_ASKER" < /dev/tty > /dev/tty || exit 1\n'
                     "mkdir -p ~/.local/bin && printf '#!/bin/sh\\necho ade 0.2.22\\n' > ~/.local/bin/ade && chmod +x ~/.local/bin/ade\n")
        for asks, want in (([["key", "Install node now? [y/N]"]], ["y", ""]), ([], [""])):
            run, d = self.drill(asks, installer)
            self.assertEqual(d.install(), "ade 0.2.22 (the release, as curl ... | bash installs it)")
            self.assertEqual(self.read_got(), want)

    def test_guide_txt_node_and_chromium(self):
        rows = [r.rstrip("\n").split("\t") for r in open(os.path.join(G, "answers", "guide.txt")) if r.strip() and not r.startswith("#")]
        maybe = {r[0][1:]: r[1:] for r in rows if r[0].startswith("?")}
        self.assertEqual(maybe.get("Install node now?"), ["y"])
        self.assertEqual(maybe.get("Install Chromium for the agents' browser"), ["n"])
        # guide() takes both: the fake `ade setup` asks them first (one key each, as ade 0.2.22 at a colour terminal),
        # then the guide's own questions in order
        asks = [["key", "Install node now? [y/N]"], ["key", CHROMIUM]]
        asks += [["key" if r[-1] in ("y", "n") else "line", r[0]] for r in rows if not r[0].startswith("?")]
        run, d = self.drill(asks); acted = []
        class Second:
            def wait(self, timeout): return 0
        def act(do):
            acted.append(do)
            if do == "@second-terminal": d.second = Second()
        d.act = act
        os.makedirs(os.path.join(d.home, "hubs", run.HUB)); open(os.path.join(d.home, "hubs", run.HUB, "hub.conf"), "w").close()
        d.guide()
        typed = {"@enter": "", "@hub": run.HUB, "@token": run.TOKEN}
        want = ["y", "n"] + [r[-1] if r[-1] in ("y", "n") else typed.get(r[-1], r[-1]) + "\n" for r in rows if not r[0].startswith("?")] + [""]
        self.assertEqual(self.read_got(), want)
        self.assertEqual(acted, ["@second-terminal", "@message-the-bot", "@lock"])

    def guide_asks(self, run, ends):
        """the guide's own questions (answers/guide.txt) as a fake asks them, a wizard screen after each in `ends`; and
        what each should get"""
        rows = [r.rstrip("\n").split("\t") for r in open(os.path.join(G, "answers", "guide.txt")) if r.strip() and not r.startswith("#")]
        typed = {"@enter": "", "@hub": run.HUB, "@token": run.TOKEN}; asks, want = [], []
        for r in (r for r in rows if not r[0].startswith("?")):
            asks.append(["key" if r[-1] in ("y", "n") else "line", r[0]]); want.append(r[-1] if r[-1] in ("y", "n") else typed.get(r[-1], r[-1]) + "\n")
            if r[0] in ends: asks.append(["wizard", "next"]); want.append("\n")
        return asks, want

    def stand_in_acts(self, run, d):
        """what the guide sends the person away to do, as no-ops; and the hub it makes"""
        class Second:
            def wait(self, timeout): return 0
        def act(do):
            if do == "@second-terminal": d.second = Second()
        d.act = act
        os.makedirs(os.path.join(d.home, "hubs", run.HUB)); open(os.path.join(d.home, "hubs", run.HUB, "hub.conf"), "w").close()

    def test_wizard_enter_answered(self):
        # story D11: ade 0.2.24's set-up wizard (A60) ends each screen with "Enter: <what>   Ctrl-C: stop (ade setup
        # comes back here)" and waits for Enter; keys typed before that line shows are dropped. The guide answers it
        # with Enter every time it comes (two in a row, too, and after the guide's last answer) and types nothing else
        # into it; the guide's own answers stay as they are
        run = golden_run()
        asks, want = self.guide_asks(run, ("How do you use Claude?", "Press Enter to open github.com", "Pick any"))
        asks = [["wizard", "start"], ["key", "Install node now? [y/N]"], ["wizard", "next"]] + asks + [["wizard", "next"], ["wizard", "next"]]
        want = ["\n", "y", "\n"] + want + ["\n", "\n", ""]
        run, d = self.drill(asks); self.stand_in_acts(run, d)
        d.guide()
        self.assertEqual(self.read_got(), want)

    def test_guide_says_no_to_usage_sharing(self):
        # ade 0.2.25 (A57) asks once after "All set", after the wizard's last screen: the drill answers n, never yes
        run = golden_run()
        asks, want = self.guide_asks(run, ())
        asks += [["wizard", "next"], ["key", "Share usage with the ADE team? [y/N]"]]
        run, d = self.drill(asks); self.stand_in_acts(run, d)
        d.guide()
        self.assertEqual(self.read_got(), want + ["\n", "n", ""])

    def test_guide_fails_when_usage_sharing_is_on(self):
        for saved, fails in (("consent=no\n", False), ("consent=yes\ninstall=x\n", True)):
            run = golden_run()
            asks, _ = self.guide_asks(run, ())
            run, d = self.drill(asks); self.stand_in_acts(run, d)
            os.makedirs(os.path.join(d.home, ".config", "ade"))
            with open(os.path.join(d.home, ".config", "ade", "metrics"), "w") as f: f.write(saved)
            if fails: self.assertRaisesRegex(run.Failed, "usage sharing", d.guide)
            else: d.guide()

    def test_install_goes_on_into_guide(self):
        # story D11: at a terminal, install.sh goes on into `ade setup --install`: the wizard's first screen, on the
        # install's own terminal. The guide drives that terminal (the person never types ade setup) and starts no
        # second one; the install's screen ends where the wizard's first page begins
        installer = ("mkdir -p ~/.local/bin && printf '#!/bin/sh\\necho ade 0.2.24\\n' > ~/.local/bin/ade && chmod +x ~/.local/bin/ade\n"
                     "echo installed ade 0.2.24 to ~/.local/bin/ade\n"
                     '"$FAKE_PY" "$FAKE_ASKER" < /dev/tty > /dev/tty || exit 1\n')
        asks, want = self.guide_asks(golden_run(), ("How do you use Claude?",))
        asks = [["wizard", "start"], ["key", "Install node now? [y/N]"], ["wizard", "next"]] + asks + [["wizard", "next"]]
        want = ["\n", "y", "\n"] + want + ["\n", ""]
        run, d = self.drill(asks, installer)
        self.assertEqual(d.install(), "ade 0.2.24 (the release, as curl ... | bash installs it)")
        self.stand_in_acts(run, d)
        d.guide()
        self.assertEqual(self.read_got(), want)
        self.assertEqual(len(d.terms), 1)   # one terminal: no second ade setup
        self.assertEqual([n for n, _ in d.shown], ["install", "guide"])
        install, guide = d.shown[0][1].raw, d.shown[1][1].raw
        self.assertIn(b"installed ade 0.2.24", install); self.assertNotIn(b"ADE set-up", install)
        self.assertTrue(guide.startswith(b"\x1b[H\x1b[J"), guide[:40]); self.assertEqual(install + guide, d.terms[0].raw)
        # recorded: the install, then a screen per wizard page, each with its time
        run.OUT = os.path.join(self.d, "out"); d.tg = d.tmux = d.work; d.env["ADE_TMUX_SOCKET"] = "ade-golden-test"
        shown = d.record()
        self.assertEqual([n for n, _, _ in shown], ["01-install", "02-guide-0-start", "03-guide-1", "04-guide-2", "05-guide-3"])   # the fake's pages have no title
        self.assertTrue(all(sec is not None for _, _, sec in shown))
        self.assertIn("Enter: start   " + WIZ, shown[1][1]); self.assertNotIn("ADE set-up", shown[0][1])

    def test_guide_txt_github_question(self):
        # story D9: ade main asks before it runs gh's sign-in; 0.2.22 does not (test_guide_txt_node_and_chromium runs that)
        rows = [r.rstrip("\n").split("\t") for r in open(os.path.join(G, "answers", "guide.txt")) if r.strip() and not r.startswith("#")]
        self.assertEqual({r[0][1:]: r[1:] for r in rows if r[0].startswith("?")}.get("Sign in to GitHub now?"), ["y"])
        asks, answers = [], []
        for r in (r for r in rows if not r[0].startswith("?")):
            if r[0] == "Press Enter to open github.com": asks.append(["key", "Sign in to GitHub now? [Y/n]"]); answers.append("y")
            asks.append(["key" if r[-1] in ("y", "n") else "line", r[0]]); answers.append(r[-1])
        self.assertIn(["key", "Sign in to GitHub now? [Y/n]"], asks)
        run, d = self.drill(asks)
        class Second:
            def wait(self, timeout): return 0
        def act(do):
            if do == "@second-terminal": d.second = Second()
        d.act = act
        os.makedirs(os.path.join(d.home, "hubs", run.HUB)); open(os.path.join(d.home, "hubs", run.HUB, "hub.conf"), "w").close()
        d.guide()
        typed = {"@enter": "", "@hub": run.HUB, "@token": run.TOKEN}
        self.assertEqual(self.read_got(), [a if a in ("y", "n") else typed.get(a, a) + "\n" for a in answers] + [""])


class Matrix(unittest.TestCase):
    def test_matrix_brain_macos_age(self):
        # story D8: ade-brain's key tests need age, and the macOS runner has none
        m = json.load(open(os.path.join(ROOT, "drills", "matrix.json")))
        rows = [s for s in m["suites"] if s["repo"] == "ade-brain" and s["os"] == "macos-latest"]
        self.assertEqual(len(rows), 1)
        self.assertRegex(rows[0].get("setup", ""), r"\bbrew install age\b")

    def test_matrix_brain_macos_gitleaks(self):
        # story D9: ade-brain's secret-scan tests (test_learn, test_precommit) need gitleaks, and the macOS runner has none
        m = json.load(open(os.path.join(ROOT, "drills", "matrix.json")))
        rows = [s for s in m["suites"] if s["repo"] == "ade-brain" and s["os"] == "macos-latest"]
        self.assertEqual(len(rows), 1)
        self.assertRegex(rows[0].get("setup", ""), r"command -v gitleaks >/dev/null \|\| brew install gitleaks\b")


if __name__ == "__main__":
    unittest.main()
